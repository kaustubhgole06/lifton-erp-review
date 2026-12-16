from hashlib import sha256
from io import BytesIO

from django.core.exceptions import ValidationError as Invalid
from django.db import transaction
from django.shortcuts import get_object_or_404
from pypdf import PdfReader
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.employees.api import record
from modules.employees.catalog import label, require
from modules.employees.masters import Contractor, allocate
from modules.employees.models import Employee
from modules.employees.references import references
from modules.modernization.services import lifts, materials
from modules.sales.models import Order
from modules.sales.services import image, today

from . import models as m

FORMS = {
    "plan": (m.Job, "order lift engineer manager start expected remarks"),
    "assign": (m.Assignment, "contractor assigned work agreed expected reason remarks"),
    "gad": (m.Drawing, "prepared description remarks"),
    "activity": (
        m.Progress,
        "activity employee assignment planned expected actual finished percent status completed_work pending_work blocking_reason remarks",
    ),
    "bill": (m.Bill, "assignment activity invoice date amount work remarks"),
    "material": (m.Request, "material quantity required remarks"),
    "discrepancy": (m.Discrepancy, "request details remarks"),
    "inspect": (
        m.Inspection,
        "date inspector testing findings defects corrections result retest_of remarks",
    ),
    "handover": (
        m.Handover,
        "proposed pending_defects acknowledgement demonstration remarks",
    ),
    "submit": (m.Drawing, "submitted"),
    "reject": (m.Drawing, "rejection"),
    "approve": (m.Drawing, "approved confirmation"),
    "configure": (m.Definition, "sequence name"),
}
RIGHTS = {"discrepancy": "material", "reject": "review"}
FILES = {"gad", "bill"}
NAMES = {
    "plan": "Prepare installation",
    "assign": "Assign contractor",
    "gad": "New drawing revision",
    "submit": "Submit drawing",
    "reject": "Return drawing",
    "approve": "Approve drawing",
    "activity": "Update activity",
    "bill": "Submit contractor bill",
    "material": "Request material",
    "discrepancy": "Report discrepancy",
    "inspect": "Record inspection",
    "handover": "Prepare handover",
    "configure": "Configure activity",
}


def allowed(u, a):
    return (
        "install." + RIGHTS.get(a, a) in u.role.grants
        and (a != "configure" or u.role.locked)
        and (a not in FILES or "install.files" in u.role.grants)
    )


def visible(u):
    require(u, "install.view")
    qs = m.Job.objects.select_related(
        "engineer", "manager", "order", "lift__site__project__customer", "lift__branch"
    )
    if not u.role.global_scope:
        qs = qs.filter(department=u.department)
    if u.role.own_branch or not u.role.global_scope:
        qs = qs.filter(branch_id=u.branch_id)
    return qs


def personnel(u):
    qs = Employee.objects.filter(
        is_active=True,
        status="Employed",
        branch__active=True,
        role__grants__contains=["install.view"],
        role__locked=False,
    )
    if not u.role.global_scope:
        qs = qs.filter(department=u.department)
    if not u.role.global_scope or u.role.own_branch:
        qs = qs.filter(branch_id=u.branch_id)
    return qs


def pairs(u):
    if not allowed(u, "plan"):
        return []
    used = set(m.Job.objects.values_list("order_id", "lift_id"))
    result = []
    for lift in lifts(u).select_related("lift_type"):
        site = lift.site
        if not (
            lift.branch_id
            == site.branch_id
            == site.project.branch_id
            == site.project.customer.branch_id
            == lift.lift_type.branch_id
            and lift.lift_type.active
        ):
            continue
        for order in Order.objects.filter(
            enquiry__site=site,
            enquiry__lines__lift_type=lift.lift_type,
            quote__status="Accepted",
        ).distinct():
            if (order.pk, lift.pk) not in used:
                result.append(
                    {
                        "id": order.pk,
                        "name": f"{order.code} · {order.job} · {site.project.customer.name} / {site.project.name} / {site.name}",
                        "branch": lift.branch_id,
                        "lift": lift.pk,
                        "lift_name": label(lift),
                    }
                )
    return result


def contractors(u):
    return references(u, Contractor).filter(active=True, branch__active=True)


def check(condition, key, message):
    if not condition:
        raise ValidationError({key: message})


def upload(f):
    check(
        hasattr(f, "size") and 0 < f.size <= 5242880,
        "file",
        "Use a JPEG, PNG or PDF up to 5 MiB.",
    )
    if f.content_type != "application/pdf":
        return "jpg", image(f)
    raw = f.read()
    try:
        if not raw.startswith(b"%PDF-") or not raw.rstrip().endswith(b"%%EOF"):
            raise ValueError
        reader = PdfReader(BytesIO(raw), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 150:
            raise ValueError
        seen = set()

        def scan(node):
            if hasattr(node, "get_object"):
                node = node.get_object()
            if id(node) in seen:
                return
            seen.add(id(node))
            if isinstance(node, dict):
                if set(node).intersection(
                    "/OpenAction /AA /JS /JavaScript /EmbeddedFiles /AcroForm /Annots /Launch /RichMedia /XFA /EF".split()
                ):
                    raise ValueError
                for child in node.values():
                    scan(child)
            elif isinstance(node, list):
                for child in node:
                    scan(child)

        scan(reader.root_object)
    except Exception as exc:
        raise ValidationError(
            {
                "file": "Use a static, unencrypted PDF without annotations, scripts or embedded files."
            }
        ) from exc
    return "pdf", raw


def inputs(u, a, data, j):
    model, fields = FORMS[a]
    values = {}
    for k in fields.split():
        field = model._meta.get_field(k)
        form = field.formfield()
        if field.is_relation:
            if field.related_model == Employee:
                qs = personnel(u)
            elif k == "order":
                qs = Order.objects.filter(pk__in=[x["id"] for x in pairs(u)])
            elif k == "lift":
                qs = lifts(u)
            elif k == "material":
                qs = materials(u)
            elif k == "contractor":
                qs = contractors(u)
            else:
                qs = field.related_model.objects.filter(job=j)
            form.queryset = qs
        try:
            values[k] = form.clean(data.get(k))
        except Invalid as exc:
            raise ValidationError({k: exc.messages}) from exc
    return values


def save(obj):
    obj.full_clean()
    obj.save()
    return obj


@transaction.atomic
def perform(u, pk, data):
    a = data.get("action")
    require(u, "install.view")
    if not isinstance(a, str) or a not in FORMS or not allowed(u, a):
        raise PermissionDenied()
    check((pk is None) == (a in ("configure", "plan")), "action", "Wrong job target.")
    j = (
        get_object_or_404(visible(u).select_for_update(of=("self",)), pk=pk)
        if pk
        else None
    )
    if j:
        check(
            str(j.version) == str(data.get("version")),
            "version",
            "Reopen this changed job.",
        )
    d = inputs(u, a, data, j)
    if a == "configure":
        obj = get_object_or_404(
            m.Definition.objects.select_for_update(), pk=d["sequence"]
        )
        record(u, "install.configure", obj.pk, previous=obj.name, name=d["name"])
        obj.name = d["name"]
        save(obj)
        return None
    if a == "plan":
        order = Order.objects.select_for_update().get(pk=d["order"].pk)
        lift = d["lift"]
        check(
            any(x["id"] == order.pk and x["lift"] == lift.pk for x in pairs(u)),
            "lift",
            "Choose an unused lift on this order and site.",
        )
        check(
            d["engineer"].branch_id == d["manager"].branch_id == lift.branch_id
            and d["manager"].department_id == d["engineer"].department_id,
            "manager",
            "Select staff in the same department and branch.",
        )
        check(
            d["expected"] >= d["start"] >= order.date,
            "start",
            "Check order, start and expected dates.",
        )
        obj = j = save(
            m.Job(
                actor=u,
                branch=lift.branch,
                department=d["engineer"].department,
                code=allocate("installation"),
                **d,
            )
        )
        definitions = list(
            m.Definition.objects.select_for_update().order_by("sequence")
        )
        check(len(definitions) == 5, "activities", "Five definitions required.")
        m.Activity.objects.bulk_create(
            [m.Activity(job=j, sequence=x.pk, name=x.name) for x in definitions]
        )
    else:
        branch = j.branch_id
        for k, v in d.items():
            if isinstance(v, Employee):
                check(
                    v.branch_id == branch and v.department_id == j.department_id,
                    k,
                    "Select job department and branch.",
                )
        drawing = j.drawing_set.last()
        current = j.assignment_set.last()
        if a in ("submit", "approve", "reject"):
            obj = drawing
            check(
                obj
                and str(obj.pk) == str(data.get("drawing"))
                and obj.status == ("Draft" if a == "submit" else "Submitted"),
                "drawing",
                "Use the latest eligible revision.",
            )
            if a == "submit":
                check(
                    obj.prepared <= d["submitted"] <= today(),
                    "submitted",
                    "Check submission date.",
                )
                obj.submitted = d["submitted"]
                obj.status = "Submitted"
            else:
                obj.reviewer = u
                if a == "approve":
                    check(
                        u != obj.actor and obj.submitted <= d["approved"] <= today(),
                        "approved",
                        "An independent approver and valid date are required.",
                    )
                    obj.approved_by = u
                    obj.approved = d["approved"]
                    obj.confirmation = d["confirmation"]
                    obj.status = "Approved"
                else:
                    check(d["rejection"], "rejection", "Give the reason.")
                    obj.rejection = d["rejection"]
                    obj.status = "Returned"
            save(obj)
        else:
            if a == "gad":
                check(d["prepared"] <= today(), "prepared", "Cannot be in the future.")
                check(
                    not drawing or drawing.status != "Approved",
                    "drawing",
                    "Approved revision is frozen.",
                )
                d.update(
                    code=allocate("drawings"),
                    revision=1 if not drawing else drawing.revision + 1,
                )
            elif a == "assign":
                check(
                    d["contractor"].branch_id == branch,
                    "contractor",
                    "Branch mismatch.",
                )
                check(
                    d["assigned"] <= min(today(), d["expected"])
                    and (d["agreed"] or 0) >= 0,
                    "assigned",
                    "Check assignment dates and amount.",
                )
                if current:
                    check(
                        d["reason"]
                        and current.contractor != d["contractor"]
                        and d["assigned"] >= current.assigned,
                        "reason",
                        "Select a different contractor and explain reassignment.",
                    )
                    current.status = "Reassigned"
                    current.save()
            elif a == "activity":
                check(
                    bool(d["employee"]) != bool(d["assignment"])
                    and (not d["assignment"] or d["assignment"] == current),
                    "employee",
                    "Choose one employee or current contractor.",
                )
                check(
                    d["planned"] <= d["expected"] and d["percent"] <= 100,
                    "percent",
                    "Check planned dates and use 0–100%.",
                )
                check(
                    (not d["actual"] or d["actual"] <= today())
                    and (
                        not d["finished"]
                        or d["actual"]
                        and d["actual"] <= d["finished"] <= today()
                    ),
                    "actual",
                    "Check reported activity dates.",
                )
                check(
                    d["status"] != "Blocked" or d["blocking_reason"],
                    "blocking_reason",
                    "Explain the blocker.",
                )
            elif a == "bill":
                check(
                    d["assignment"].assigned <= d["date"] <= today()
                    and d["amount"] > 0,
                    "amount",
                    "Check bill date and positive amount.",
                )
                Contractor.objects.select_for_update().get(
                    pk=d["assignment"].contractor_id
                )
                d["invoice"] = d["invoice"].upper()
                check(
                    not m.Bill.objects.filter(
                        assignment__contractor=d["assignment"].contractor,
                        invoice=d["invoice"],
                    ).exists(),
                    "invoice",
                    "Duplicate contractor invoice.",
                )
                d["code"] = allocate("contractor-bills")
            elif a == "material":
                mat = d["material"]
                check(
                    mat.branch_id == mat.unit.branch_id == mat.store.branch_id == branch
                    and d["quantity"] > 0,
                    "material",
                    "Select an eligible material and positive quantity.",
                )
                d.update(unit=mat.unit, code=allocate("install-material"))
            elif a == "inspect":
                check(
                    d["date"] <= today()
                    and (not d["retest_of"] or d["date"] >= d["retest_of"].date),
                    "date",
                    "Check inspection date.",
                )
            elif a == "handover":
                test = j.inspection_set.last()
                stages = [
                    j.progress_set.filter(activity=x).last()
                    for x in j.activity_set.order_by("sequence")
                ]
                check(
                    drawing and test and len(stages) == 5 and all(stages),
                    "handover",
                    "Record a drawing, all five activity updates and inspection for a draft.",
                )
                check(d["proposed"] >= test.date, "proposed", "Cannot precede testing.")
                d.update(
                    drawing=drawing,
                    inspection=test,
                    checklist={
                        "activity_updates": [x.pk for x in stages],
                        "approval": drawing.status,
                        "receipts": list(
                            j.request_set.values_list("receipt", flat=True)
                        ),
                    },
                )
            obj = save(FORMS[a][0](job=j, actor=u, **d))
            if a == "bill":
                save(
                    m.Decision(
                        actor=u, bill=obj, level="Submission", decision="Submitted"
                    )
                )
        j.version += 1
        j.save(update_fields=["version"])
    if a in FILES or data.get("file"):
        require(u, "install.files")
        kind, content = upload(data.get("file"))
        m.Document.objects.create(
            actor=u,
            job=j,
            section=a,
            target=obj.pk,
            kind=kind,
            content=content,
            digest=sha256(content).hexdigest(),
        )
    if a == "bill" and data.get("proof"):
        kind, content = upload(data["proof"])
        m.Document.objects.create(
            actor=u,
            job=j,
            section="proof",
            target=obj.pk,
            kind=kind,
            content=content,
            digest=sha256(content).hexdigest(),
        )
    record(
        u,
        "install." + a,
        j.pk,
        entry=obj.pk,
        version=j.version,
        remarks=d.get("remarks", ""),
        reason=d.get("rejection", d.get("reason", "")),
    )
    return j.pk
