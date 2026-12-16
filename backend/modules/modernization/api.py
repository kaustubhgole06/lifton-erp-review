"""R&M scoped register, dashboard and private downloads."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError as Invalid
from django.db import DataError, IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.employees.api import record
from modules.employees.catalog import label, require
from modules.employees.models import Employee, Event
from modules.sales.exports import download, export
from modules.sales.services import IST, ensure

from .models import CATEGORIES, MILESTONES, PROGRESS_STATES
from .services import (
    ACCESS,
    FORMS,
    lift_name,
    lifts,
    materials,
    perform,
    staff,
    visible,
)

KPIS = [
    "Enquiries",
    "New enquiries",
    "Pending enquiries",
    "Quotations pending",
    "In Process",
    "Lost",
    "Orders completed",
    "Evaluations pending",
    "Active jobs",
    "Under production",
    "Materials pending",
    "Handover pending",
    "Payments pending",
    "Completed jobs",
]
REPORTS = [
    "Enquiries",
    "Technical evaluations",
    "Quotations",
    "Active jobs",
    "Engineer assignments",
    "Material requirements",
    "Payment milestones",
    "Payments pending",
    "Testing and safety",
    "Handover pending",
    "Completed jobs",
]
VIEWS = set(KPIS + REPORTS + ["Site inspections", "Jobs", "Handover", "Work progress"])


def options(u):
    choices = []
    for lift_record in lifts(u):
        s = lift_record.site
        p = s.project
        c = p.customer
        if lift_record.branch_id == s.branch_id == p.branch_id == c.branch_id:
            choices.append(
                {
                    "id": lift_record.pk,
                    "name": lift_name(lift_record),
                    "branch": lift_record.branch_id,
                    "branch_name": lift_record.branch.name,
                    "customer": c.pk,
                    "customer_name": c.name,
                    "project": p.pk,
                    "project_name": p.name,
                    "site": s.pk,
                    "site_name": s.name,
                    "contact": f"{s.contact} {s.phone}",
                    "number": lift_record.code,
                }
            )
    return {
        "lifts": choices,
        "materials": [
            {"id": x.pk, "name": f"{label(x)} ({x.unit.symbol})", "branch": x.branch_id}
            for x in materials(u).select_related("unit")
            if x.branch_id == x.unit.branch_id == x.store.branch_id
        ],
        **{
            name: [
                {
                    "id": x.pk,
                    "name": label(x),
                    "branch": x.branch_id,
                    "department": x.department_id,
                }
                for x in staff(u, name)
            ]
            for name in ["engineer", "manager", "inspector"]
        },
    }


def presentation(obj):
    result = {}
    for field in obj._meta.fields:
        name = field.name
        if name in [
            "proof",
            "content",
            "snapshot",
            "fingerprint",
            "enquiry",
            "job",
            "version",
            "department",
        ]:
            continue
        v = getattr(obj, name)
        if field.is_relation and v:
            if isinstance(v, Employee):
                v = label(v)
            elif hasattr(v, "name"):
                v = label(v)
            else:
                v = getattr(v, "code", f"#{v.pk}")
        if v is not None and v != "":
            result[name] = str(v) if isinstance(v, Decimal) else v
    return result


def detail(u, e):
    job = getattr(e, "job", None)
    q = e.quote_set.last()
    i = e.inspection_set.last()
    ev = e.evaluation_set.last()
    groups = {
        "assignment": e.assignment_set.all(),
        "inspection": e.inspection_set.all(),
        "evaluation": e.evaluation_set.all(),
        "quotation": e.quote_set.all(),
    }
    actions = []
    if job:
        groups.update(
            job=[job],
            material=job.requirement_set.all(),
            progress=job.progress_set.select_related("owner", "actor").order_by("pk"),
            test=job.safety_set.all(),
            handover=job.handover_set.all(),
            notifications=job.outbox_set.all(),
        )
        if "rm.payment" in u.role.grants:
            groups["payment"] = job.payment_set.all()
        actions = ["material", "payment", "progress", "safety"]
        if job.work_type not in settings.RM_WORK_TYPES:
            actions.append("correct_type")
        if job.safety_set.exists():
            actions.append("prepare")
    elif e.status != "Lost":
        if q and q.status == "Accepted":
            actions = ["job"]
        else:
            actions = ["assign", "respond", "inspect"]
            if i:
                actions.append("evaluate")
            if ev and ev.inspection_id == i.pk:
                actions.append("quote")
            if q and q.status == "Draft":
                actions.append("submit")
            if q and q.status == "Submitted":
                actions.extend(["accept", "reject"])
    if "rm.files" in u.role.grants:
        groups["documents"] = e.evidence_set.all()
    data = {
        name: [presentation(x) for x in reversed(list(rows))]
        for name, rows in groups.items()
    }
    stages = []
    if job:
        data["job"][0]["outstanding"] = str(job.amount - job.verified)
        latest = {}
        for update in data["progress"]:
            latest.setdefault(update["milestone"], update)
        for milestone in MILESTONES:
            gates = ["Production release is disabled pending Operations rules."]
            if milestone == "Handover":
                gates = ["Final handover awaits authorized approval rules."]
                if not data["test"]:
                    gates.append("No testing and safety inspection recorded.")
                elif data["test"][0].get("pending"):
                    gates.append(data["test"][0]["pending"])
            stages.append(
                {
                    "name": milestone,
                    "update": latest.get(milestone),
                    "restrictions": gates,
                }
            )
    data["history"] = [
        {
            "at": x.at,
            "action": x.action,
            "actor": x.actor.username,
            "work_type": x.changes.get(
                "work_type", x.changes.get("inputs", {}).get("work_type", "")
            ),
            "reason": x.changes.get("inputs", {}).get("reason", ""),
            "status": x.changes.get("inputs", {}).get("status", ""),
            "remarks": x.changes.get("inputs", {}).get("remarks", ""),
        }
        for x in Event.objects.filter(target=str(e.pk), action__startswith="rm.")
        .select_related("actor")
        .order_by("-pk")
    ]
    site = e.lift.site
    info = presentation(e)
    info.update(
        customer=site.project.customer.name,
        project=site.project.name,
        site=site.name,
        existing_lift=lift_name(e.lift),
        branch=e.lift.branch.name,
        department=e.department.name,
    )
    return {
        "id": e.pk,
        "version": e.version,
        "info": info,
        "branch": e.lift.branch_id,
        "department": e.department_id,
        "groups": data,
        "stages": stages,
        "actions": [x for x in actions if "rm." + ACCESS.get(x, x) in u.role.grants],
    }


def register(u, p):
    qs = (
        visible(u)
        .select_related("engineer", "lift__site__project__customer", "job__engineer")
        .order_by("-pk")
    )
    for key, lookup in [
        ("branch", "lift__branch_id"),
        ("customer", "lift__site__project__customer_id"),
        ("project", "lift__site__project_id"),
    ]:
        if p.get(key):
            qs = qs.filter(**{lookup: int(p[key])})
    start = date.fromisoformat(p["start"]) if p.get("start") else date.min
    end = date.fromisoformat(p["end"]) if p.get("end") else date.max
    ensure(start <= end, "Invalid date range.")
    rows = defaultdict(list)
    states = set()
    for e in qs:
        job = getattr(e, "job", None)
        site = e.lift.site
        latest = e.quote_set.last()
        inspection = e.inspection_set.last()
        ev = e.evaluation_set.last()
        ready = bool(ev and ev.inspection_id == inspection.pk)

        def add(key, state=None, day=None, person=None, e=e, site=site, **values):
            day = day or e.date
            person = person or e.engineer
            state = state or e.status
            states.add(state)
            if (
                not start <= day <= end
                or p.get("employee")
                and str(person.pk) != p["employee"]
                or p.get("status")
                and p["status"] != state
            ):
                return
            row = {
                "Enquiry": e.code,
                "Customer": site.project.customer.name,
                "Project": site.project.name,
                "Site": site.name,
                "Date": str(day),
                "Employee": label(person),
                "Status": state,
                **values,
            }
            if (
                p.get("q", "").casefold()
                not in " ".join(
                    map(
                        str,
                        [*row.values(), e.problem, lift_name(e.lift), e.lift_number],
                    )
                ).casefold()
            ):
                return
            rows[key].append({"id": e.pk, "values": row})

        add("Enquiries", Lift=e.lift_number)
        if e.status == "New":
            add("New enquiries")
        if e.status in ["In Process", "Lost"]:
            add(e.status)
        if not job and e.status != "Lost":
            add("Pending enquiries")
            if not ready:
                add("Evaluations pending")
            if not latest or latest.status in ["Draft", "Rejected", "Superseded"]:
                add("Quotations pending")
            if not inspection:
                add("Site inspections", "Scheduled", e.visit)
        add(
            "Technical evaluations",
            "Recorded" if ready else "Pending",
            Revision=ev.revision if ev else 0,
        )
        for x in e.assignment_set.select_related("engineer"):
            add(
                "Engineer assignments",
                "Assigned",
                x.created.astimezone(IST).date(),
                x.engineer,
                Reason=x.reason,
            )
        for x in e.inspection_set.select_related("engineer"):
            add("Site inspections", "Inspected", x.actual, x.engineer)
        for x in e.quote_set.all():
            add(
                "Quotations",
                x.status,
                x.date,
                Quotation=x.code,
                Revision=x.revision,
                Amount=x.amount,
            )
        if not job:
            continue
        add(
            "Orders completed",
            "Order Done",
            job.quote.decision,
            job.engineer,
            Job=job.code,
        )
        for group in [
            "Jobs",
            "Completed jobs" if job.status == "Completed" else "Active jobs",
        ]:
            add(
                group,
                job.status,
                job.start,
                job.engineer,
                Job=job.code,
                Amount=job.amount,
                Outstanding=job.amount - job.verified,
            )
        if job.status == "Under production":
            add("Under production", job.status, job.start, job.engineer, Job=job.code)
        for x in job.requirement_set.select_related("material", "unit"):
            for key in ["Material requirements", "Materials pending"]:
                add(
                    key,
                    x.status,
                    x.required_date,
                    job.engineer,
                    Job=job.code,
                    Material=x.material.name,
                    Quantity=x.quantity,
                    Unit=x.unit.symbol,
                )
        for x in job.payment_set.defer("proof"):
            for key in ["Payment milestones", "Payments pending"]:
                add(
                    key,
                    x.status,
                    x.date,
                    job.engineer,
                    Job=job.code,
                    Category=x.category,
                    Amount=x.amount,
                    Reference=x.code,
                )
        for x in job.safety_set.select_related("inspector"):
            add("Testing and safety", x.result, x.date, x.inspector, Job=job.code)
        for x in job.progress_set.select_related("owner"):
            add(
                "Work progress",
                x.status,
                x.planned,
                x.owner,
                Job=job.code,
                Milestone=x.milestone,
                Progress=x.percent,
            )
        h = job.handover_set.last()
        add(
            "Handover",
            h.approval if h else "Not prepared",
            h.proposed if h else job.expected,
            job.engineer,
            Job=job.code,
        )
        if h:
            add("Handover pending", h.approval, h.proposed, job.engineer, Job=job.code)
    return rows, sorted(states)


def pdf(q):
    x = q.snapshot
    return export(
        "R&M development quotation · " + q.code,
        [{"Work": q.work, "Quantity": q.quantity, "Unit": q.unit, "Amount": q.amount}],
        {"Customer": x["customer"], "Project": x["project"], "Site": x["site"]},
        notes=[
            x["lift"],
            f"Revision {q.revision} | {q.status} | {q.date} | Valid through {q.validity}",
            f"Repairs: {x['repairs']}",
            f"Modernization: {x['modernization']}",
            f"Materials: {x['materials']}",
            q.terms,
            q.remarks,
            "Development template · Internal review only",
        ],
    )


class RM(APIView):
    def get(self, r, pk=None):
        u = r.user
        if pk:
            return Response(detail(u, get_object_or_404(visible(u), pk=pk)))
        p = r.GET
        view = p.get("view", "Enquiries")
        ensure(view in VIEWS, "Unknown report.")
        if p.get("report") or p.get("download"):
            require(u, "rm.report")
        if p.get("download"):
            require(u, "rm.export")
        try:
            rows, states = register(u, p)
            offset = max(0, int(p.get("page", 1)) - 1) * 10
        except (ValueError, OverflowError):
            raise ValidationError("Invalid filter.")
        if p.get("download"):
            kind = p["download"]
            ensure(kind in ("pdf", "xlsx") and view in REPORTS, "Unknown export.")
            response = export(
                "R&M " + view, [x["values"] for x in rows[view]], p.dict(), kind
            )
            response["Content-Disposition"] = f'attachment; filename="Lifton-RM.{kind}"'
            record(u, "rm.export", view, filters=p.dict())
            return response
        items = rows[view][offset : offset + 10]
        for item in items:
            item["values"] = {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in item["values"].items()
            }
        return Response(
            {
                "rows": items,
                "count": len(rows[view]),
                "states": states,
                "metrics": {k: len(rows[k]) for k in KPIS},
                "options": options(u),
                "forms": FORMS,
                "categories": CATEGORIES,
                "milestones": MILESTONES,
                "progress_states": PROGRESS_STATES,
                "work_types": settings.RM_WORK_TYPES,
                "reports": REPORTS,
                "notice": settings.RM_SAFETY_NOTICE,
            }
        )

    def post(self, r, pk=None):
        try:
            return Response({"id": perform(r.user, pk, r.data).pk})
        except Invalid as exc:
            raise ValidationError(exc.messages)
        except (IntegrityError, DataError):
            raise ValidationError(
                "Duplicate or invalid record. Check dates, quantities and references."
            )


class Document(APIView):
    def get(self, r, pk, section, target):
        require(r.user, "rm.files")
        e = get_object_or_404(visible(r.user), pk=pk)
        if section == "quotation":
            result = pdf(get_object_or_404(e.quote_set, pk=target))
            result["Content-Disposition"] = 'attachment; filename="RM-quotation.pdf"'
        elif section == "documents":
            result = download(
                bytes(get_object_or_404(e.evidence_set, pk=target).content),
                "jpg",
                "RM-evidence",
            )
        elif section == "payment" and hasattr(e, "job"):
            require(r.user, "rm.payment")
            result = download(
                bytes(get_object_or_404(e.job.payment_set, pk=target).proof),
                "jpg",
                "RM-proof",
            )
        else:
            raise PermissionDenied()
        record(r.user, "rm.download", pk, section=section, target_id=target)
        return result
