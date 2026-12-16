from rest_framework.exceptions import PermissionDenied

from modules.employees.catalog import label
from modules.employees.masters import Material
from modules.installation.models import Discrepancy, Request
from modules.installation.models import Job as Installation
from modules.modernization.models import Job, Requirement
from modules.sales.models import Order
from modules.sales.services import today

from .common import (
    check,
    choices,
    history,
    item,
    log,
    pick,
    read,
    require_action,
    staff,
)
from .models import Availability, MilestonePlan, Supply

VIEWS = [
    "Material requests",
    "Availability pending",
    "Procurement review",
    "Dispatch preparation",
    "Production holds",
    "Milestone plans",
    "Discrepancies",
    "Dispatch drafts",
    "Overdue requests",
    "Material catalog",
]
STAGES = {
    "MIP": "Material In Process",
    "WIP": "Work In Progress",
    "MD": "Material Dispatch",
    "Handover": "Handover",
}
FORMS = {
    "Plan milestone": "milestone responsible start expected reason",
    "Check availability": "availability remarks",
    "Prepare dispatch": "planned vehicle transporter challan receiver",
}


def options(u):
    return {
        "milestone": [{"id": k, "name": k + " · " + v} for k, v in STAGES.items()],
        "responsible": choices(scope(u, staff(), "branch_id"))
        if "operations.check" in u.role.grants
        else [],
        "availability": [
            {"id": x, "name": x} for x in ["Available", "Shortage", "Unknown"]
        ],
    }


def buttons(u):
    return []


def scope(u, qs, path):
    if u.role.global_scope and not u.role.own_branch:
        return qs
    if not u.branch_id:
        return qs.none()
    return qs.filter(**{path: u.branch_id})


def requests(u):
    for x in scope(u, Requirement.objects.all(), "job__enquiry__lift__branch_id"):
        yield (
            f"{x.job.code}-REQ-{x.pk}",
            x,
            x.job.code,
            x.job.enquiry.lift.site,
            x.required_date,
        )
    for x in scope(u, Request.objects.all(), "job__branch_id"):
        yield x.code, x, x.job.code, x.job.lift.site, x.required
    for x in scope(u, Supply.objects.all(), "visit__branch_id"):
        yield x.code, x, x.visit.code, x.visit.lift.site, x.visit.date


def sources(u):
    for model, path in [
        (Order, "enquiry__site__branch_id"),
        (Job, "enquiry__lift__branch_id"),
        (Installation, "branch_id"),
    ]:
        for x in scope(u, model.objects.all(), path):
            site = (
                x.enquiry.site
                if model == Order
                else x.enquiry.lift.site
                if model == Job
                else x.lift.site
            )
            yield x, site


def run(u, a, d):
    require_action(u, "operations.check")
    ref = read(d, "id")
    if a == "Plan milestone":
        match = next(((x, site) for x, site in sources(u) if x.code == ref), None)
        if not match:
            raise PermissionDenied()
        obj, site = match
        type(obj).objects.select_for_update().get(pk=obj.pk)
        stage = read(d, "milestone")
        check(stage in STAGES, "milestone", "Choose an existing milestone.")
        start, end = read(d, "start", "date"), read(d, "expected", "date")
        check(start <= end, "expected", "Expected end precedes start.")
        owner = pick(d, "responsible", staff().filter(branch_id=site.branch_id))
        plans = MilestonePlan.objects.filter(source=ref)
        check(
            read(d, "version", "id") == plans.count() + 1,
            "version",
            "Reopen the changed plan.",
        )
        reason = read(d, "reason")
        MilestonePlan.objects.create(
            source=ref,
            milestone=stage,
            owner=owner,
            actor=u,
            start=start,
            expected=end,
            reason=reason,
            revision=plans.filter(milestone=stage).count() + 1,
        )
        log(u, "operations", ref, a, stage + " · " + reason, owner)
        return ref
    obj = next((x for code, x, *_ in requests(u) if code == ref), None)
    if not obj:
        raise PermissionDenied()
    type(obj).objects.select_for_update().get(pk=obj.pk)
    review = Availability.objects.select_for_update().filter(reference=ref).first()
    if a == "Check availability":
        check(
            not review or review.result != "Available",
            "availability",
            "Already checked.",
        )
        result = read(d, "availability")
        check(
            result in ("Available", "Shortage", "Unknown"),
            "availability",
            "Choose a result.",
        )
        note = read(d, "remarks")
        Availability.objects.update_or_create(
            reference=ref, defaults={"actor": u, "result": result, "remarks": note}
        )
        note = result + " · " + note
    else:
        check(
            review and review.result == "Available" and not review.planned,
            "request",
            "Availability required or draft already saved.",
        )
        review.dispatcher = u
        review.planned = read(d, "planned", "date")
        for k in ["vehicle", "transporter", "challan", "receiver"]:
            setattr(review, k, read(d, k))
        review.full_clean()
        review.save()
        note = "Draft only. Release held under OD-02."
    log(u, "operations", ref, a, note, obj.actor)
    return ref


def rows(u):
    for code, x, job, site, day in requests(u):
        r = Availability.objects.filter(reference=code).first()
        state = (
            "Availability pending" if not r else "Draft held" if r.planned else r.result
        )
        tags = [
            "Material requests",
            "Dispatch preparation"
            if r and r.result == "Available"
            else "Procurement review"
            if r and r.result == "Shortage"
            else "Availability pending",
        ]
        if r and r.planned:
            yield item(
                code,
                0,
                {
                    "Request": code,
                    "Job": job,
                    "Site": site.name,
                    "Date": r.planned,
                    "Material": label(x.material),
                    "Quantity": str(x.quantity),
                    "Vehicle": r.vehicle,
                    "Transporter": r.transporter,
                    "Challan": r.challan,
                    "Receiver": r.receiver,
                    "Dispatcher": label(r.dispatcher)
                    if r.dispatcher_id
                    else "Unrecorded",
                    "Status": "Draft held",
                },
                extra={
                    "Customer": site.project.customer.name,
                    "Project": site.project.name,
                },
                tags=["Dispatch drafts"],
            )
        if day < today():
            tags.append("Overdue requests")
        actions = (
            []
            if "operations.check" not in u.role.grants or r and r.planned
            else ["Prepare dispatch"]
            if r and r.result == "Available"
            else ["Check availability"]
        )
        extra = {
            "Customer": site.project.customer.name,
            "Project": site.project.name,
            "Requester": label(x.actor),
            "Department": x.actor.department.name if x.actor.department_id else "",
            "Reason": getattr(x, "reason", getattr(x, "remarks", "")),
            "Release": "OD-02 · no issue, shipment or receipt",
        }
        if r:
            extra.update(
                Checked=label(r.actor),
                Remarks=r.remarks,
                Planned=r.planned,
                Vehicle=r.vehicle,
                Transporter=r.transporter,
                Challan=r.challan,
                Receiver=r.receiver,
            )
        yield item(
            code,
            1,
            {
                "Request": code,
                "Source": job,
                "Site": site.name,
                "Material": label(x.material),
                "Quantity": str(x.quantity),
                "Unit": x.material.unit.symbol,
                "Required": day,
                "Status": state,
            },
            actions,
            extra,
            {"History": history("operations", code)},
            tags,
        )
    for issue in scope(u, Discrepancy.objects.all(), "job__branch_id"):
        yield item(
            issue.pk,
            0,
            {
                "Job": issue.job.code,
                "Request": issue.request.code,
                "Date": issue.created,
                "Employee": label(issue.actor),
                "Details": issue.details,
                "Status": "Reported",
            },
            tags=["Discrepancies"],
        )
    for x, site in sources(u):
        job = (
            x.job
            if isinstance(x, Order)
            else x.order.job
            if isinstance(x, Installation)
            else x.code
        )
        plans = list(
            MilestonePlan.objects.filter(source=x.code)
            .select_related("owner", "actor")
            .order_by("-pk")
        )
        details = {
            "branch": site.branch_id,
            "Department": "Dispatch",
            "Customer": site.project.customer.name,
            "Project": site.project.name,
            "Site": site.name,
            "Gate": "OD-02 · Planning only. No execution or approval.",
        }
        revisions = []
        for plan in plans:
            revisions.append(
                {
                    "Stage": plan.milestone,
                    "Revision": plan.revision,
                    "Owner": label(plan.owner),
                    "Start": plan.start,
                    "Expected": plan.expected,
                    "Reason": plan.reason,
                    "Recorded by": label(plan.actor),
                    "Recorded at": plan.created,
                }
            )
        for stage, name in STAGES.items():
            plan = next((r for r in plans if r.milestone == stage), None)
            details[stage] = name + " · held"
            yield item(
                x.code,
                len(plans) + 1,
                {
                    "Reference": x.code,
                    "Job": job,
                    "Stage": stage,
                    "Employee": label(plan.owner) if plan else "Unassigned",
                    "Start": plan.start if plan else None,
                    "Expected": plan.expected if plan else None,
                    "Status": "Planned · held" if plan else "Unplanned · held",
                },
                extra={**details, "Reason": plan.reason if plan else "Not planned"},
                tags=["Milestone plans"],
            )
        yield item(
            x.code,
            len(plans) + 1,
            {"Reference": x.code, "Job": job, "Status": x.status},
            ["Plan milestone"] if "operations.check" in u.role.grants else [],
            details,
            {"Revisions": revisions, "History": history("operations", x.code)},
            ["Production holds"],
        )
    for x in scope(u, Material.objects.filter(active=True), "branch_id"):
        yield item(
            x.code,
            0,
            {
                "Material": label(x),
                "Store": label(x.store),
                "Unit": x.unit.symbol,
                "Status": "Reference only",
            },
            tags=["Material catalog"],
        )
