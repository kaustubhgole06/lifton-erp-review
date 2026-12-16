import json
from hashlib import sha256
from io import BytesIO
from zoneinfo import ZoneInfo

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from PIL import Image
from rest_framework import serializers as s
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.employees.api import record
from modules.employees.catalog import require, scope
from modules.employees.masters import LiftType, Site, allocate
from modules.employees.models import Employee

from .models import (
    STATES,
    Assignment,
    Enquiry,
    Evidence,
    Follow,
    Inspection,
    Line,
    Notice,
    Order,
    Payment,
    Quote,
    ResponseLog,
)

IST = ZoneInfo("Asia/Kolkata")


def today():
    return timezone.now().astimezone(IST).date()


def ensure(ok, msg):
    if not ok:
        raise ValidationError(msg)


def visible(u):
    require(u, "sales.view")
    return Enquiry.objects.filter(site__in=scope(u, Site))


def agents(u):
    return scope(u, Employee).filter(
        is_active=True,
        status="Employed",
        role__grants__contains=["sales.receive", "sales.view"],
    )


def agent(u, pk, site):
    return get_object_or_404(
        agents(u), pk=pk, branch=site.branch, department=site.department
    )


def image(file):
    ensure(file and file.size <= 5242880, "Attach a JPEG or PNG up to 5 MiB.")
    try:
        with Image.open(file, formats=["JPEG", "PNG"]) as raw:
            ensure(
                raw.width * raw.height <= 12000000
                and raw.get_format_mimetype() == file.content_type,
                "Invalid image format or dimensions.",
            )
            out = BytesIO()
            clean = raw.convert("RGB")
            clean.info.clear()
            clean.save(out, "JPEG", quality=90)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError("Invalid image.")


class Requirement(s.Serializer):
    lift_type = s.IntegerField(min_value=1)
    quantity = s.IntegerField(min_value=1, max_value=100000)
    specification = s.CharField(max_length=500)


class Command(s.Serializer):
    action = s.CharField()
    version = s.IntegerField(required=False)
    lines = Requirement(many=True, allow_empty=False, required=False, max_length=100)
    amount = s.DecimalField(15, 2, min_value=0, required=False)
    advance = s.DecimalField(15, 2, min_value=0, required=False)
    percent = s.IntegerField(min_value=0, max_value=100, required=False)
    email = s.EmailField(required=False)
    file = s.FileField(required=False)
    for field in "customer site project employee target".split():
        locals()[field] = s.IntegerField(min_value=1, max_value=10**18, required=False)
    for field in "date validity expected due".split():
        locals()[field] = s.DateField(required=False)
    for field in ["scheduled", "next_date"]:
        locals()[field] = s.DateTimeField(
            default_timezone=IST, required=False, allow_null=True
        )
    for field in "contact phone alternate address reason remarks status method response findings requirements terms mode reference category kind".split():
        locals()[field] = s.CharField(
            max_length=2000 if field in ["terms", "findings", "requirements"] else 1000,
            allow_blank=True,
            required=False,
        )


PERMS = {
    "create": "create",
    "edit": "edit",
    "assign": "assign",
    "respond": "respond",
    "schedule": "follow",
    "complete": "follow",
    "inspect": "inspect",
    "findings": "inspect",
    "quote": "quote",
    "submit": "quote",
    "accept": "confirm",
    "reject": "confirm",
    "order": "order",
    "payment": "payment",
    "attach": "files",
}


def schedule(e, u, who, when, method, remarks):
    f = Follow.objects.create(
        enquiry=e, actor=u, employee=who, scheduled=when, method=method, remarks=remarks
    )
    Notice.objects.create(
        enquiry=e, actor=u, recipient=who, follow=f, message=f"Follow up · {method}"
    )


def assign(e, u, who, reason, previous=None):
    Assignment.objects.create(
        enquiry=e, actor=u, previous=previous, owner=who, reason=reason
    )
    e.owner = who
    Notice.objects.create(enquiry=e, actor=u, recipient=who, message="Enquiry assigned")


def update(e, u, d, new):
    if new:
        site = get_object_or_404(
            scope(u, Site),
            pk=d["site"],
            active=True,
            project_id=d["project"],
            project__customer_id=d["customer"],
            project__customer__active=True,
            project__active=True,
            branch__active=True,
        )
        ensure(
            site.branch_id == site.project.branch_id == site.project.customer.branch_id
            and site.department_id
            == site.project.department_id
            == site.project.customer.department_id,
            "Inconsistent ownership.",
        )
        e.site = site
        e.code = allocate("enquiries")
        e.owner = agent(u, d["employee"], site)
        if e.owner != u:
            require(u, "sales.assign")
    else:
        ensure(
            not e.quote_set.exists() and not e.inspection_set.exists(),
            "Requirements frozen after inspection scheduling. Record findings on the inspection.",
        )
    for key in ["contact", "phone", "alternate", "email", "address", "date", "remarks"]:
        setattr(e, key, d.get(key, ""))
    lines = []
    for line in d["lines"]:
        lift = get_object_or_404(
            LiftType,
            pk=line["lift_type"],
            active=True,
            branch=e.site.branch,
            department=e.site.department,
        )
        lines.append(
            Line(
                enquiry=e,
                lift_type=lift,
                quantity=line["quantity"],
                specification=line["specification"],
            )
        )
    keys = sorted(
        (x.lift_type_id, x.quantity, x.specification.casefold()) for x in lines
    )
    ensure(len(keys) == len(set(keys)), "Duplicate requirement.")
    e.fingerprint = sha256(str((e.site_id, e.date, e.phone, keys)).encode()).hexdigest()
    e.full_clean()
    e.save()
    if new:
        assign(e, u, e.owner, "Initial assignment")
    else:
        e.lines.all().delete()
    Line.objects.bulk_create(lines)


@transaction.atomic
def execute(u, pk, data):
    require(u, "sales.view")
    form = Command(data=data)
    form.is_valid(raise_exception=True)
    d = form.validated_data
    a = d["action"]
    if a not in PERMS:
        raise PermissionDenied()
    require(u, "sales." + PERMS[a])

    def need(fields):
        for k in fields.split():
            ensure(
                d.get(k) not in [None, ""],
                k.replace("_", " ").title() + " is required.",
            )

    if a == "create":
        ensure(not pk, "Invalid target.")
        e = Enquiry()
    else:
        e = get_object_or_404(visible(u).select_for_update(), pk=pk)
        ensure(
            d.get("version") == e.version, "Record changed. Reopen it before saving."
        )
        if a not in ["payment", "attach"]:
            ensure(
                e.status in ["", STATES[1]] and not hasattr(e, "sale"),
                "Enquiry is closed or awaiting Accounts.",
            )
    reason = d.get("reason", "")
    notes = d.get("remarks", "")
    if a in ["create", "edit"]:
        need("site project customer employee" if a == "create" else "version")
        need("date contact phone email address lines")
        update(e, u, d, a == "create")
    elif a == "assign":
        need("reason employee")
        who = agent(u, d["employee"], e.site)
        ensure(who != e.owner, "Choose a different owner.")
        assign(e, u, who, reason, e.owner)
    elif a == "respond":
        need("status percent")
        state = d["status"]
        ensure(state in STATES[1:], "Order Done requires a confirmed order.")
        if state != STATES[1]:
            need("reason")
            ensure(
                not e.quote_set.filter(status="Accepted").exists(),
                "Customer already accepted.",
            )
            ensure(not d.get("next_date"), "Closed enquiries cannot have follow-ups.")
        e.status = state
        e.percent = d["percent"]
        ResponseLog.objects.create(
            enquiry=e,
            actor=u,
            status=state,
            percent=e.percent,
            reason=reason,
            remarks=notes,
            follow_up=d.get("next_date"),
        )
        if d.get("next_date"):
            schedule(e, u, e.owner, d["next_date"], "Follow-up", notes)
    elif a == "schedule":
        need("employee scheduled method")
        schedule(
            e, u, agent(u, d["employee"], e.site), d["scheduled"], d["method"], notes
        )
    elif a == "complete":
        need("target response")
        f = get_object_or_404(e.follow_set, pk=d["target"], completed=None)
        f.response = d["response"]
        f.completed = timezone.now()
        f.next_date = d.get("next_date")
        f.save()
        if f.next_date:
            ensure(
                f.next_date > f.scheduled, "Next contact must follow this appointment."
            )
            schedule(e, u, f.employee, f.next_date, f.method, notes)
    elif a == "inspect":
        need("employee date")
        ensure(
            d["date"] >= e.date and not e.quote_set.filter(status="Accepted").exists(),
            "Check the inspection date and quotation status.",
        )
        Inspection.objects.create(
            enquiry=e,
            actor=u,
            employee=agent(u, d["employee"], e.site),
            scheduled=d["date"],
            remarks=notes,
        )
    elif a == "findings":
        need("target date findings requirements")
        i = get_object_or_404(e.inspection_set, pk=d["target"], actual=None)
        ensure(e.date <= d["date"] <= today(), "Check inspection date.")
        i.actual = d["date"]
        i.findings = d["findings"]
        i.requirements = d["requirements"]
        i.save()
    elif a == "quote":
        need("date amount validity terms")
        inspection = e.inspection_set.exclude(actual=None).order_by("-actual").first()
        ensure(
            inspection and not e.inspection_set.filter(actual=None).exists(),
            "Complete site inspection first.",
        )
        ensure(
            d["date"] >= inspection.actual
            and d["validity"] >= d["date"]
            and d["amount"] > 0,
            "Check quotation dates and amount.",
        )
        previous = e.quote_set.last()
        if previous:
            ensure(previous.status != "Accepted", "Accepted quotation is locked.")
            if previous.status != "Rejected":
                previous.status = "Superseded"
                previous.save()
        snapshot = {
            "customer": e.site.project.customer.name,
            "project": e.site.project.name,
            "site": e.site.name,
            "requirements": inspection.requirements,
            "lines": list(
                e.lines.values("lift_type__name", "quantity", "specification")
            ),
        }
        Quote.objects.create(
            actor=u,
            enquiry=e,
            revision=previous.revision + 1 if previous else 1,
            code=allocate("quotations"),
            status="Draft",
            amount=d["amount"],
            terms=d["terms"],
            remarks=notes,
            date=d["date"],
            validity=d["validity"],
            snapshot=snapshot,
        )
    elif a in ["submit", "accept", "reject", "order"]:
        need("target")
        q = get_object_or_404(e.quote_set, pk=d["target"])
        ensure(q == e.quote_set.last(), "Select the current revision.")
        ensure(
            not e.inspection_set.filter(actual=None).exists(),
            "Complete open inspections first.",
        )
        if a == "submit":
            ensure(q.status == "Draft", "Only drafts can be submitted.")
            q.status = "Submitted"
            q.save()
        elif a == "order":
            need("date due expected employee")
            ensure(
                d.get("advance", 0) <= q.amount,
                "Advance cannot exceed the order amount.",
            )
            ensure(
                q.status == "Accepted"
                and q.decision <= d["date"] <= today()
                and min(d["due"], d["expected"]) >= d["date"],
                "Accepted quotation and valid order dates required.",
            )
            Order.objects.create(
                actor=u,
                enquiry=e,
                quote=q,
                employee=agent(u, d["employee"], e.site),
                date=d["date"],
                due=d["due"],
                expected=d["expected"],
                amount=q.amount,
                advance=d.get("advance", 0),
                code=allocate("orders"),
                job=allocate("jobs"),
            )
        else:
            need("date")
            ensure(
                q.status == "Submitted" and q.date <= d["date"] <= today(),
                "Only submitted quotes can receive a dated decision.",
            )
            if a == "reject":
                need("reason")
            else:
                ensure(d["date"] <= q.validity, "Quote expired. Prepare a revision.")
            q.status = "Accepted" if a == "accept" else "Rejected"
            q.decision = d["date"]
            q.reason = reason
            q.save()
    elif a == "payment":
        need("file amount date mode category reference")
        o = get_object_or_404(Order, enquiry=e)
        ensure(
            o.date <= d["date"] <= today() and 0 < d["amount"] <= o.amount - o.verified,
            "Invalid payment amount or date.",
        )
        Payment.objects.create(
            order=o,
            actor=u,
            code=allocate("payments"),
            proof=image(d["file"]),
            date=d["date"],
            mode=d["mode"],
            category=d["category"],
            amount=d["amount"],
            reference=d["reference"].upper(),
            remarks=notes,
        )
    elif a == "attach":
        need("file kind")
        links = {}
        if d["kind"] != "enquiry":
            model = {"inspection": Inspection, "quote": Quote, "order": Order}.get(
                d["kind"]
            )
            ensure(model, "Invalid attachment type.")
            need("target")
            links[d["kind"]] = get_object_or_404(model, enquiry=e, pk=d["target"])
        Evidence.objects.create(enquiry=e, actor=u, content=image(d["file"]), **links)
    e.version += 1
    e.save()
    record(
        u,
        "sales." + a,
        e.pk,
        version=e.version,
        inputs=json.loads(
            json.dumps({k: v for k, v in d.items() if k != "file"}, default=str)
        ),
    )
    return e
