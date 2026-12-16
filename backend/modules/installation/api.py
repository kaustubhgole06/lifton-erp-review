from collections import defaultdict

from django.conf import settings
from django.core.exceptions import ValidationError as Invalid
from django.db import DataError, IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.employees.api import record
from modules.employees.catalog import label, require
from modules.employees.models import Employee, Event
from modules.employees.references import directory
from modules.modernization.models import MILESTONES
from modules.sales.exports import download, export
from modules.sales.services import today

from . import models as m
from .services import (
    FILES,
    FORMS,
    NAMES,
    allowed,
    check,
    contractors,
    materials,
    pairs,
    perform,
    personnel,
    visible,
)

REPORTS = [
    "Jobs",
    "GAD status",
    "Drawing revisions",
    "Activities",
    "Assignments",
    "Bills",
    "Materials",
    "Overdue",
    "Testing",
    "Handover",
    "Completed",
]
KPIS = [
    "Jobs",
    "Pending",
    "Active",
    "Completed",
    "GAD preparation",
    "GAD approval",
    "Activities",
    "Assignments",
    "Pending bills",
    "Dispatch pending",
    "Testing pending",
    "Handover",
    "Overdue",
]


def title(x):
    if isinstance(x, (m.Activity, m.Definition)):
        return f"{x.sequence} · {x.name}"
    if isinstance(x, m.Assignment):
        return label(x.contractor) + " · " + str(x.assigned)
    if isinstance(x, m.Inspection):
        return f"{x.date} · {x.result} · {label(x.inspector)}"
    if isinstance(x, m.Order):
        return f"{x.code} · {x.job}"
    if hasattr(x, "name") or isinstance(x, Employee):
        return label(x)
    return x.code


def show(obj):
    row = {}
    for f in obj._meta.fields:
        if f.name in (
            "job",
            "version",
            "content",
            "digest",
            "id",
            "checklist",
            "target",
        ):
            continue
        v = getattr(obj, f.name)
        if v is not None and v != "":
            row[f.name] = title(v) if f.is_relation else str(v)
    if isinstance(obj, m.Handover):
        row["Draft reference"] = f"{obj.job.code}-HO-{obj.pk:05d}"
        row["recorded checks"] = (
            str(obj.checklist["approval"])
            + " · "
            + ", ".join(obj.checklist["receipts"] or ["No receipt confirmation"])
        )
        row["activity snapshot"] = " / ".join(
            f"{x.activity.name} {x.percent}% ({x.approval})"
            for x in m.Progress.objects.filter(
                job=obj.job, pk__in=obj.checklist["activity_updates"]
            ).order_by("activity__sequence")
        )
    return row


def steps(j):
    latest = {
        x.activity_id: x
        for x in j.progress_set.select_related(
            "employee", "assignment__contractor"
        ).order_by("pk")
    }
    for x in j.activity_set.order_by("sequence"):
        yield x, latest.get(x.pk)


def options(qs):
    return [
        {
            "id": x.pk,
            "name": title(x),
            "branch": getattr(x, "branch_id", None),
            "department": getattr(x, "department_id", None),
        }
        for x in qs
    ]


def detail(u, j):
    site = j.lift.site
    q = j.drawing_set.last()
    test = j.inspection_set.last()
    groups = {
        "Installation": [
            {
                **show(j),
                "customer": label(site.project.customer),
                "project": label(site.project),
                "site": label(site),
            }
        ]
    }
    for k, rows in [
        ("Drawing revisions", j.drawing_set),
        ("Contractor assignments", j.assignment_set),
        ("Activity history", j.progress_set),
        ("Contractor bills", j.bill_set),
        ("Bill decisions", m.Decision.objects.filter(bill__job=j)),
        ("Materials", j.request_set),
        ("Discrepancies", j.discrepancy_set),
        ("Inspections", j.inspection_set),
        ("Handover drafts", j.handover_set),
    ]:
        groups[k] = [show(x) for x in rows.order_by("-pk")]
    groups["History"] = [
        {
            "action": NAMES.get(x.action.split(".")[-1], "Download document"),
            "by": label(x.actor),
            "at": x.at,
            "reason": x.changes.get("reason", ""),
        }
        for x in Event.objects.filter(action__startswith="install.", target=str(j.pk))
        .exclude(action="install.configure")
        .order_by("-pk")
    ]
    stages = []

    def stage(name, gate, update=None):
        stages.append({"name": name, "restrictions": [gate], "update": update})

    for name in MILESTONES[:3]:
        stage(name, "Awaiting Accounts and production release. Dispatch is disabled.")
    for activity, x in steps(j):
        update = None
        if x:
            update = {
                "owner": title(x.employee or x.assignment),
                "planned": x.planned,
                "actual": x.actual,
                "created": x.created,
                "percent": x.percent,
                "status": x.status,
                "blocking_reason": x.blocking_reason,
                "expected": x.expected,
                "finished": x.finished,
            }
        stage(
            activity.name,
            f"Stage {activity.sequence} · OD-01 development definition · Approval pending",
            update,
        )
    stage(
        "Testing and inspection",
        f"{test.date} · {test.result} · Unverified" if test else "Inspection pending",
    )
    stage(
        "Handover",
        "Draft recorded · final approval blocked"
        if groups["Handover drafts"]
        else "Pending five stage approvals, drawing, receipts, tests and final authorization.",
    )
    blockers = {
        "submit": "Prepare a draft drawing first.",
        "approve": "Submitted revision and designated approval rights required.",
        "reject": "Submit a revision for review first.",
        "bill": "Assign a contractor first.",
        "discrepancy": "Create a material request first.",
        "handover": "A draft requires a drawing, five updates and a test.",
    }
    if q:
        if q.status == "Draft":
            blockers.pop("submit")
        elif q.status == "Submitted":
            blockers.pop("reject")
            if q.actor != u:
                blockers.pop("approve")
        elif q.status == "Approved":
            blockers["gad"] = "Approved drawing is frozen."
    if groups["Contractor assignments"]:
        blockers.pop("bill")
    if groups["Materials"]:
        blockers.pop("discrepancy")
    if q and test and all(x["update"] for x in stages[3:8]):
        blockers.pop("handover")
    files = []
    if "install.files" in u.role.grants:
        for f in j.document_set.defer("content").order_by("-pk"):
            obj = (m.Bill if f.section == "proof" else FORMS[f.section][0]).objects.get(
                pk=f.target
            )
            files.append(
                {
                    "id": f.pk,
                    "name": NAMES.get(f.section, "Completion proof")
                    + " · "
                    + getattr(obj, "code", str(f.created.date()))
                    + " · "
                    + f.kind.upper(),
                }
            )
    return {
        "id": j.pk,
        "version": j.version,
        "code": j.code,
        "branch": j.branch_id,
        "department": j.department_id,
        "drawing": q.pk if q else None,
        "groups": groups,
        "stages": stages,
        "blocked": blockers,
        "files": files,
        "options": {
            "activity": options(j.activity_set.order_by("sequence")),
            "assignment": options(j.assignment_set.order_by("-pk")),
            "request": options(j.request_set.all()),
            "retest_of": options(j.inspection_set.all()),
        },
    }


def register(u, p):
    rows = defaultdict(list)
    filters = defaultdict(set)
    check(
        not p.get("start") or not p.get("end") or p["start"] <= p["end"],
        "start",
        "Invalid date range.",
    )
    for j in visible(u).order_by("-pk"):
        site = j.lift.site
        current = j.assignment_set.last()
        keys = {
            "employee": label(j.engineer),
            "branch": label(j.branch),
            "project": label(site.project),
        }
        for k, v in keys.items():
            filters[k].add(v)
        if any(p.get(k) and p[k] != v for k, v in keys.items()):
            continue
        if (
            p.get("start")
            and str(j.start) < p["start"]
            or p.get("end")
            and str(j.start) > p["end"]
        ):
            continue

        def add(view, state, job=j, site=site, current=current, **extra):
            contractor = extra.get(
                "Contractor", title(current.contractor) if current else "Unassigned"
            )
            filters["contractor"].add(contractor)
            filters["status"].add(state)
            if (p.get("status") and p["status"] != state) or (
                p.get("contractor") and p["contractor"] != contractor
            ):
                return
            row = {
                "Installation": job.code,
                "Job": job.order.job,
                "Project": site.project.name,
                "Site": site.name,
                "Engineer": label(job.engineer),
                "Status": state,
                **extra,
            }
            if p.get("q", "").casefold() in " ".join(map(str, row.values())).casefold():
                rows[view].append({"id": job.pk, "values": row})

        for name in [
            "Jobs",
            "Completed"
            if j.status == "Completed"
            else "Active"
            if j.status == "Active"
            else "Pending",
        ]:
            add(name, j.status, Start=j.start, Expected=j.expected)
        if j.status != "Completed":
            if j.expected < today():
                add("Overdue", j.status, Expected=j.expected)
            draft = j.handover_set.last()
            add(
                "Handover",
                draft.approval if draft else "Pending",
                Reference=f"{j.code}-HO-{draft.pk:05d}" if draft else "—",
            )
        q = j.drawing_set.last()
        state = q.status if q else "Preparation pending"
        add("GAD status", state, Drawing=q.code if q else "—")
        if state != "Approved":
            add("GAD approval" if state == "Submitted" else "GAD preparation", state)
        for x in j.drawing_set.all():
            add(
                "Drawing revisions",
                x.status,
                Drawing=x.code,
                Revision=x.revision,
                Prepared=x.prepared,
            )
        for act, x in steps(j):
            add(
                "Activities",
                x.status if x else "Pending",
                Activity=act.name,
                Owner=title(x.employee or x.assignment) if x else "Unassigned",
                Progress=f"{x.percent}%" if x else "—",
            )
        for x in j.assignment_set.all():
            add(
                "Assignments",
                x.status,
                Contractor=label(x.contractor),
                Assigned=x.assigned,
            )
        for x in j.bill_set.all():
            for key in ["Bills", "Pending bills"]:
                add(
                    key,
                    x.status,
                    Bill=x.code,
                    Contractor=label(x.assignment.contractor),
                    Activity=x.activity.name,
                    Amount=str(x.amount),
                )
        for x in j.request_set.all():
            for key in ["Materials", "Dispatch pending"]:
                add(
                    key,
                    x.status,
                    Material=x.material.name,
                    Quantity=str(x.quantity),
                    Unit=x.unit.symbol,
                )
        test = j.inspection_set.last()
        add("Testing", test.result if test else "Pending", Approval="Unverified")
        if not test:
            add("Testing pending", "Pending")
    return rows, {k: sorted(v) for k, v in filters.items()}


class References(APIView):
    def get(self, r):
        return Response(directory(r.user))


class Install(APIView):
    def get(self, r, pk=None, file=None):
        u = r.user
        require(u, "install.view")
        if pk:
            j = get_object_or_404(visible(u), pk=pk)
            if file:
                require(u, "install.files")
                f = get_object_or_404(j.document_set, pk=file)
                record(u, "install.download", pk, document=f.pk)
                response = download(bytes(f.content), f.kind, "installation")
                response["X-Content-Type-Options"] = "nosniff"
                return response
            return Response(detail(u, j))
        p = r.GET
        view = p.get("view", "Jobs")
        check(view in REPORTS + KPIS, "view", "Unknown register.")
        if p.get("report") or p.get("download"):
            require(u, "install.report")
            check(view in REPORTS, "view", "Unknown report.")
        rows, filters = register(u, p)
        if p.get("download"):
            require(u, "install.export")
            check(p["download"] in ["pdf", "xlsx"], "download", "Use PDF or Excel.")
            res = export(
                "Installation " + view,
                [x["values"] for x in rows[view]],
                p.dict(),
                p["download"],
            )
            res["Content-Disposition"] = (
                'attachment; filename="Installation.' + p["download"] + '"'
            )
            record(u, "install.export", view, filters=p.dict())
            return res
        forms = {}
        for a, (model, fields) in FORMS.items():
            if not allowed(u, a):
                continue
            form = []
            for k in fields.split():
                f = model._meta.get_field(k)
                form.append(
                    {
                        "key": k,
                        "type": "date"
                        if f.get_internal_type() == "DateField"
                        else "number"
                        if f.get_internal_type()
                        in ("PositiveSmallIntegerField", "DecimalField")
                        else "text",
                        "required": not f.blank,
                        "choices": [x[0] for x in f.choices or []],
                    }
                )
            if "install.files" in u.role.grants and a not in (
                "submit",
                "reject",
                "approve",
                "configure",
            ):
                form.append({"key": "file", "type": "file", "required": a in FILES})
                if a == "bill":
                    form.append({"key": "proof", "type": "file", "required": False})
            forms[a] = {"title": NAMES[a], "fields": form}
        try:
            offset = max(0, int(p.get("page", 1)) - 1) * 10
        except ValueError:
            raise ValidationError("Invalid page.")
        return Response(
            {
                "forms": forms,
                "today": today(),
                "notice": settings.INSTALL_NOTICE,
                "reports": REPORTS,
                "filters": filters,
                "metrics": {k: len(rows[k]) for k in KPIS},
                "rows": rows[view][offset : offset + 10],
                "count": len(rows[view]),
                "options": {
                    "orders": pairs(u),
                    "staff": options(personnel(u)),
                    "contractor": options(contractors(u)),
                    "material": options(
                        [
                            x
                            for x in materials(u)
                            if x.branch_id == x.unit.branch_id == x.store.branch_id
                        ]
                    ),
                    "sequence": [
                        {"id": x.pk, "name": title(x)}
                        for x in m.Definition.objects.order_by("sequence")
                    ],
                },
            }
        )

    def post(self, r, pk=None):
        try:
            return Response({"id": perform(r.user, pk, r.data)})
        except Invalid as exc:
            raise ValidationError(exc.messages)
        except (IntegrityError, DataError):
            raise ValidationError("Duplicate entry or invalid value.")
