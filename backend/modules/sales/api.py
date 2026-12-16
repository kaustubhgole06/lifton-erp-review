from collections import defaultdict
from datetime import date, timedelta

from django.core.exceptions import ValidationError as Invalid
from django.db import DataError, IntegrityError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.employees.api import record
from modules.employees.catalog import require, scope
from modules.employees.masters import Customer, LiftType, Project, Site
from modules.employees.models import Event

from .exports import download, export, quotation
from .models import STATES, Evidence, Notice, Payment, Quote
from .services import IST, agents, ensure, execute, today, visible

VIEWS = [
    "Enquiries",
    "New enquiries",
    "Pending enquiries",
    "Quotations pending",
    "Active pipeline",
    "Orders completed",
    "In Process",
    "Lost",
    STATES[3],
    "Upcoming follow-ups",
    "Overdue follow-ups",
    "Pending payments",
    "Conversion",
    "Performance",
    "Follow-ups",
    "Inspections",
    "Quotations",
    "Orders",
    "Statements",
    "Conversion register",
]


def options(u):
    def items(m, *extra):
        return list(
            scope(u, m)
            .filter(active=True)
            .values("id", "name", "branch_id", "department_id", *extra)
        )

    return {
        "customers": items(
            Customer,
            "primary_contact",
            "alternate_contact",
            "phone",
            "alternate_phone",
            "email",
        ),
        "projects": items(Project, "customer_id"),
        "sites": items(Site, "project_id", "address", "branch__name"),
        "types": items(LiftType),
        "people": [
            {
                "id": x.pk,
                "name": x.get_full_name() or x.username,
                "branch_id": x.branch_id,
                "department_id": x.department_id,
            }
            for x in agents(u)
        ],
    }


def snapshot(e):
    site = e.site
    return {
        "id": e.pk,
        "code": e.code,
        "version": e.version,
        "customer": site.project.customer.name,
        "project": site.project.name,
        "site": site.name,
        "branch": site.branch.name,
        "department": site.department.name,
        "branch_id": site.branch_id,
        "department_id": site.department_id,
        "employee": e.owner_id,
        "owner": e.owner.get_full_name(),
        "date": e.date,
        "contact": e.contact,
        "phone": e.phone,
        "alternate": e.alternate,
        "email": e.email,
        "address": e.address,
        "remarks": e.remarks,
        "status": e.status or "New",
        "percent": e.percent,
        "created": e.created,
        "updated": e.updated,
        "lines": list(
            e.lines.values("lift_type", "lift_type__name", "quantity", "specification")
        ),
    }


def detail(e, u):
    result = snapshot(e)
    result["groups"] = {
        "Assignments": list(
            e.assignment_set.values(
                "created",
                "actor__username",
                "previous__username",
                "owner__username",
                "reason",
            )
        ),
        "Responses": list(
            e.responselog_set.values(
                "created",
                "actor__username",
                "status",
                "percent",
                "remarks",
                "reason",
                "follow_up",
            )
        ),
        "Follow-ups": list(e.follow_set.order_by("scheduled").values()),
        "Inspections": list(e.inspection_set.values()),
        "Quotations": list(
            e.quote_set.order_by("-revision").values(
                "id",
                "code",
                "revision",
                "status",
                "amount",
                "terms",
                "date",
                "validity",
                "decision",
                "reason",
                "remarks",
            )
        ),
        "Activity": list(
            Event.objects.filter(target=str(e.pk), action__startswith="sales.")
            .order_by("-pk")
            .values("at", "actor__username", "action", "changes__version")
        ),
    }
    if hasattr(e, "sale"):
        o = e.sale
        result["groups"]["Order"] = [
            {
                "id": o.pk,
                "order": o.code,
                "job": o.job,
                "status": o.status,
                "responsible": o.employee.username,
                "date": o.date,
                "expected": o.expected,
                "amount": str(o.amount),
                "advance_declared": str(o.advance),
                "verified": str(o.verified),
                "pending": str(o.amount - o.verified),
                "due": o.due,
                "milestones": "MIP · Material In Process / WIP · Work In Progress / MD · Material Dispatch / Handover (blocked)",
            }
        ]
        if "sales.payment" in u.role.grants:
            result["groups"]["Payments"] = list(
                Payment.objects.filter(order=o).values(
                    "id",
                    "code",
                    "date",
                    "mode",
                    "amount",
                    "category",
                    "reference",
                    "status",
                    "remarks",
                )
            )
    if "sales.files" in u.role.grants:
        result["groups"]["Attachments"] = list(
            e.evidence_set.values(
                "id", "created", "inspection_id", "quote_id", "order_id"
            )
        )
    return result


def report(u, params):
    qs = (
        visible(u)
        .select_related(
            "site__project__customer", "site__branch", "owner", "sale", "sale__employee"
        )
        .prefetch_related(
            "follow_set__employee", "inspection_set__employee", "quote_set"
        )
    )
    for field, key in [
        ("branch", "site__branch_id"),
        ("customer", "site__project__customer_id"),
        ("project", "site__project_id"),
    ]:
        if params.get(field):
            qs = qs.filter(**{key: int(params[field])})
    start = date.fromisoformat(params["start"]) if params.get("start") else date.min
    end = date.fromisoformat(params["end"]) if params.get("end") else date.max
    ensure(start <= end, "Invalid date range.")
    now = timezone.now()
    day = today()
    period = params.get("period")
    selected = params.get("view", "Enquiries")
    ensure(selected in VIEWS, "Unknown report.")
    sets = defaultdict(list)
    perf = {}
    stats = set()
    for e in qs.order_by("-pk"):
        site = e.site
        o = getattr(e, "sale", None)
        closed = e.status in [STATES[0], *STATES[2:]] or o
        quotes = sorted(e.quote_set.all(), key=lambda x: x.revision)

        def add(key, when, who, status, e=e, site=site, **extra):
            stats.add(status)
            if (
                params.get("employee")
                and str(who.pk) != params["employee"]
                or params.get("status")
                and status != params["status"]
                or not start <= when <= end
            ):
                return False
            row = {
                "Enquiry": e.code,
                "Customer": site.project.customer.name,
                "Project": site.project.name,
                "Date": str(when),
                "Employee": who.get_full_name() or who.username,
                "Status": status,
                **extra,
            }
            if (
                params.get("q", "").casefold()
                not in " ".join(
                    map(str, [*row.values(), site.name, e.phone, e.contact])
                ).casefold()
            ):
                return False
            sets[key].append({"id": e.pk, "values": row})
            return True

        def base(key, e=e, add=add):
            return add(
                key, e.date, e.owner, e.status or "New", Progress=f"{e.percent}%"
            )

        if base("Enquiries"):
            add(
                "Conversion register",
                e.date,
                e.owner,
                e.status or "New",
                Order=o.code if o else "—",
                Converted="Yes" if e.status == "Order Done" else "No",
            )
            p = perf.setdefault(
                e.owner_id,
                {
                    "Employee": e.owner.get_full_name(),
                    "Employee ID": e.owner.username,
                    "Enquiries": 0,
                    "Converted": 0,
                    "Lost": 0,
                },
            )
            p["Enquiries"] += 1
            p["Converted"] += int(e.status == "Order Done")
            p["Lost"] += int(e.status == "Lost")
        if not closed:
            base("Pending enquiries")
            if e.status or quotes:
                base("Active pipeline")
            if not e.status:
                base("New enquiries")
            if not quotes or quotes[-1].status in ["Draft", "Rejected"]:
                base("Quotations pending")
        if e.status in STATES[1:]:
            base(e.status)
        if e.status == "Order Done":
            base("Conversion")
        for f in e.follow_set.all():
            local = f.scheduled.astimezone(IST)
            d = local.date()
            if (
                period == "Day"
                and d != day
                or period == "Week"
                and not day - timedelta(days=day.weekday())
                <= d
                <= day + timedelta(days=6 - day.weekday())
                or period == "Month"
                and (day.year, day.month) != (d.year, d.month)
            ):
                continue
            state = (
                "Completed"
                if f.completed
                else "Closed"
                if closed
                else "Overdue"
                if f.scheduled < now
                else "Upcoming"
            )
            for key in ["Follow-ups", state + " follow-ups"]:
                add(
                    key,
                    d,
                    f.employee,
                    state,
                    Time=local.strftime("%H:%M"),
                    Method=f.method,
                )
        for i in e.inspection_set.all():
            add(
                "Inspections",
                i.scheduled,
                i.employee,
                "Completed" if i.actual else "Scheduled",
                Site=site.name,
            )
        for q in quotes:
            add(
                "Quotations",
                q.date,
                e.owner,
                q.status,
                Quotation=q.code,
                Revision=q.revision,
                Amount=q.amount,
                Validity=str(q.validity),
            )
        if o:
            add(
                "Orders",
                o.date,
                o.employee,
                o.status,
                Order=o.code,
                Job=o.job,
                Amount=o.amount,
            )
            if o.status == "Completed":
                add("Orders completed", o.date, o.employee, o.status, Order=o.code)
            add(
                "Statements",
                o.date,
                o.employee,
                o.status,
                Order=o.code,
                Amount=o.amount,
                Verified=o.verified,
                Pending=o.amount - o.verified,
                Due=str(o.due),
            )
            for pay in Payment.objects.filter(order=o, status="Pending"):
                add(
                    "Pending payments",
                    pay.date,
                    o.employee,
                    pay.status,
                    Order=o.code,
                    Request=pay.code,
                    Amount=pay.amount,
                )
    for p in perf.values():
        p["Conversion"] = f"{p['Converted'] * 100 / p['Enquiries']:.1f}%"
        sets["Performance"].append({"id": 0, "values": p})
    return sets, sorted(stats)


class Sales(APIView):
    def get(self, r, pk=None):
        u = r.user
        qs = visible(u)
        if pk:
            return Response(detail(get_object_or_404(qs, pk=pk), u))
        params = r.GET
        view = params.get("view", "Enquiries")
        if params.get("reports") or view in ("Performance", "Conversion register"):
            require(u, "sales.report")
        if params.get("download"):
            require(u, "sales.report")
            require(u, "sales.export")
        try:
            rows, states = report(u, params)
            start = (max(1, int(params.get("page", 1))) - 1) * 10
        except (ValueError, OverflowError):
            raise ValidationError("Invalid date or filter.")
        if params.get("download"):
            kind = params["download"]
            ensure(kind in ["pdf", "xlsx"], "Invalid format.")
            record(u, "sales.export", view, filters=params.dict())
            return export(view, [x["values"] for x in rows[view]], params.dict(), kind)
        notices = Notice.objects.filter(
            recipient=u, enquiry__in=qs, seen=False
        ).select_related("follow", "enquiry")
        alerts = [
            {
                "id": n.pk,
                "enquiry": n.enquiry_id,
                "message": n.enquiry.code
                + " · "
                + n.message
                + (
                    " · " + n.follow.scheduled.astimezone(IST).strftime("%d %b %H:%M")
                    if n.follow
                    else ""
                ),
            }
            for n in notices
            if not n.follow
            or not n.follow.completed
            and n.follow.scheduled <= timezone.now() + timedelta(days=1)
            and n.enquiry.status in ["", "In Process"]
            and not hasattr(n.enquiry, "sale")
        ]
        if not params.get("download"):
            from decimal import Decimal

            for entry in rows[view][start : start + 10]:
                entry["values"] = {
                    k: str(v) if isinstance(v, Decimal) else v
                    for k, v in entry["values"].items()
                }
        return Response(
            {
                "options": options(u),
                "alerts": alerts,
                "states": states,
                "rows": rows[view][start : start + 10],
                "count": len(rows[view]),
                "metrics": {k: len(rows[k]) for k in VIEWS[:13]},
                "performance": rows["Performance"],
            }
        )

    def post(self, r, pk=None):
        if r.data.get("action") == "read":
            require(r.user, "sales.view")
            Notice.objects.filter(
                pk=pk, recipient=r.user, enquiry__in=visible(r.user)
            ).update(seen=True)
            return Response({})
        try:
            return Response({"id": execute(r.user, pk, r.data).pk})
        except Invalid as err:
            raise ValidationError(err.messages)
        except (IntegrityError, DataError):
            raise ValidationError("Duplicate, invalid reference or input too long.")


class File(APIView):
    def get(self, r, pk, kind, item):
        e = get_object_or_404(visible(r.user), pk=pk)
        require(r.user, "sales.files")
        if kind == "quotation":
            result = quotation(get_object_or_404(Quote, enquiry=e, pk=item))
        elif kind == "proof":
            require(r.user, "sales.payment")
            result = download(
                bytes(get_object_or_404(Payment, order__enquiry=e, pk=item).proof),
                "jpg",
                "proof",
            )
        elif kind == "attachment":
            result = download(
                bytes(get_object_or_404(Evidence, enquiry=e, pk=item).content),
                "jpg",
                "attachment",
            )
        else:
            raise PermissionDenied()
        record(r.user, "sales.download", pk, kind=kind, item=item)
        return result
