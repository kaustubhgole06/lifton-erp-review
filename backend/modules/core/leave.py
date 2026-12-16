from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from modules.employees.catalog import label
from modules.employees.masters import allocate
from modules.employees.models import Employee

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
from .models import Balance, Change, Leave

KINDS = ["Paid", "Unpaid", "Half-Day", "Loss of Pay"]
FORM = "type start end days reason"
FORMS = {
    "Apply for leave": FORM,
    "Edit request": FORM,
    "Resubmit": FORM,
    "Send to HR": "remarks",
    "Return request": "remarks",
    "Reject request": "remarks",
    "Verify leave": "deduct remarks",
    "Set balance": "employee type balance policy",
    "Edit balance": "balance policy",
}
VIEWS = [
    "Requests",
    "Manager review",
    "HR verification",
    "Approved",
    "Returned",
    "Rejected",
    "Balances",
    "Notifications",
    "Employee summary",
    "Field attendance",
]


def can(u, key):
    return "leave." + key in u.role.grants


def hr_scope(u, qs):
    if not u.role.global_scope or u.role.own_branch:
        if not u.branch_id:
            return qs.none()
        qs = qs.filter(employee__branch_id=u.branch_id)
    return qs


def eligible(u):
    users = staff().exclude(pk=u.pk)
    if not u.role.global_scope or u.role.own_branch:
        users = users.filter(branch_id=u.branch_id)
    return users


def options(u):
    return {
        "employee": choices(eligible(u)) if can(u, "policy") else [],
        "type": [{"id": k, "name": k} for k in KINDS],
    }


def buttons(u):
    return ["Apply for leave"] + (["Set balance"] if can(u, "policy") else [])


def visible(u):
    qs = Leave.objects.all()
    if can(u, "verify"):
        return hr_scope(u, qs) | qs.filter(employee=u)
    return (
        qs.filter(Q(employee=u) | Q(manager=u))
        if can(u, "review")
        else qs.filter(employee=u)
    )


def actions(u, x):
    if x.employee_id == u.pk:
        if x.status in ("Returned", "Rejected"):
            return ["Resubmit"]
        if x.status == "Manager review":
            return ["Edit request"]
        return []
    if x.status == "Manager review" and can(u, "review") and x.manager_id == u.pk:
        return ["Send to HR", "Return request"]
    if x.status == "HR verification" and can(u, "verify") and x.manager_id != u.pk:
        return (
            ["Verify leave", "Return request", "Reject request"]
            if settings.FINAL_REVIEW
            else ["Verify leave", "Return request"]
        )
    return []


def kind(d):
    k = read(d, "type")
    check(k in KINDS, "type", "Choose a leave type.")
    return k


def version(x, d):
    check(
        str(x.version) == str(d.get("version")),
        "version",
        "Reopen this updated record.",
    )


def balance_key(b):
    return "Balance-" + str(b.pk)


def run(u, a, d):
    if a in ("Set balance", "Edit balance"):
        require_action(u, "leave.policy")
        if a == "Set balance":
            b = Balance(employee=pick(d, "employee", eligible(u)), kind=kind(d))
        else:
            b = get_object_or_404(
                hr_scope(u, Balance.objects.select_for_update()).exclude(employee=u),
                pk=read(d, "id", "id"),
            )
            version(b, d)
            b.version += 1
        old = b.available
        b.available = read(d, "balance", "number")
        b.policy = read(d, "policy")
        b.full_clean()
        b.save()
        log(
            u,
            "leave",
            balance_key(b),
            a,
            f"{b.kind} · {old if old is not None else 'New'} → {b.available} · {b.policy}",
            b.employee,
        )
        return balance_key(b)
    if a == "Apply for leave":
        x = Leave(employee=u, code=allocate("leave"))
    else:
        x = get_object_or_404(visible(u).select_for_update(), pk=read(d, "id", "id"))
        if a not in actions(u, x):
            raise PermissionDenied()
        version(x, d)
        x.version += 1
    recipient = x.employee
    if a in ("Apply for leave", "Edit request", "Resubmit"):
        person = Employee.objects.select_for_update().get(pk=u.pk)
        check(
            person.manager_id
            and person.manager_id != u.pk
            and person.manager.is_active
            and person.manager.status == "Employed"
            and can(person.manager, "review"),
            "manager",
            "Assign an active reporting manager with leave review rights first.",
        )
        x.manager = recipient = person.manager
        x.kind = kind(d)
        x.start = read(d, "start", "date")
        x.end = read(d, "end", "date")
        x.days = read(d, "days", "number")
        x.reason = read(d, "reason")
        check(
            0 < x.days <= (x.end - x.start).days + 1,
            "days",
            "Check dates and days requested.",
        )
        check(
            x.kind != "Half-Day" or x.days == 0.5 and x.start == x.end,
            "days",
            "Half-Day requires 0.5 and a single date.",
        )
        check(
            not Leave.objects.filter(
                employee=u, start=x.start, end=x.end, kind=x.kind, days=x.days
            )
            .exclude(pk=x.pk)
            .exclude(status__in=["Returned", "Rejected"])
            .exists(),
            "start",
            "Duplicate request.",
        )
        x.status = "Manager review"
        note = f"{x.kind} · {x.start} to {x.end} · {x.days} days · {x.reason}"
    else:
        note = read(d, "remarks")
        if a == "Reject request":
            x.status = "Rejected"
        elif a == "Return request":
            x.status = "Returned"
        elif a == "Send to HR":
            x.status = "HR verification"
            from .common import notify

            notify(
                u,
                "leave",
                x.code,
                "Review pending",
                staff()
                .filter(
                    branch_id=x.employee.branch_id,
                    role__grants__contains=["inbox.view", "leave.verify"],
                )
                .exclude(pk__in=[x.manager_id, x.employee_id]),
            )
        else:
            b = (
                Balance.objects.select_for_update()
                .filter(employee=x.employee, kind=x.kind)
                .first()
            )
            check(b, "balance", "Configure a balance and policy first.")
            x.deduction = read(d, "deduct", "number")
            check(
                x.deduction <= min(b.available, x.days),
                "deduct",
                "Deduction exceeds available or requested days.",
            )
            b.available -= x.deduction
            b.version += 1
            b.save()
            x.status = "Approved"
            log(
                u,
                "leave",
                balance_key(b),
                "Balance updated",
                f"{x.code} · deduction {x.deduction} · remaining {b.available}",
                x.employee,
            )
            note += f" · deducted {x.deduction} · remaining {b.available}"
    x.save()
    log(u, "leave", x.code, a, note, recipient)
    return x.code


def rows(u):
    if settings.FINAL_REVIEW and can(u, "verify") and can(u, "report"):
        from .models import Visit

        for person in eligible(u).select_related("department"):
            leaves = Leave.objects.filter(employee=person)
            yield item(
                person.pk,
                0,
                {
                    "Employee": label(person),
                    "Department": person.department.name
                    if person.department_id
                    else "—",
                    "Requests": leaves.count(),
                    "Approved": leaves.filter(status="Approved").count(),
                    "Returned": leaves.filter(status="Returned").count(),
                    "Rejected": leaves.filter(status="Rejected").count(),
                    "Days deducted": str(sum(x.deduction or 0 for x in leaves)),
                    "Status": person.status,
                },
                tags=["Employee summary"],
            )
        for v in Visit.objects.filter(
            technician__in=eligible(u), arrival__isnull=False
        ).select_related("technician__department"):
            yield item(
                v.pk,
                0,
                {
                    "Employee": label(v.technician),
                    "Department": v.technician.department.name
                    if v.technician.department_id
                    else "—",
                    "Ticket": v.code,
                    "Date": v.date,
                    "Arrival": v.arrival,
                    "Departure": v.departure,
                    "Minutes": int((v.departure - v.arrival).total_seconds() / 60)
                    if v.departure
                    else None,
                    "Status": "Checked out" if v.departure else "Active",
                },
                tags=["Field attendance"],
            )

    for x in visible(u).select_related("employee", "manager").order_by("-pk"):
        b = Balance.objects.filter(employee=x.employee, kind=x.kind).first()
        extra = {
            "type": x.kind,
            "start": x.start,
            "end": x.end,
            "days": str(x.days),
            "reason": x.reason,
            "Policy": b.policy if b else "Not configured",
            "Available": str(b.available) if b else "Unconfigured",
            "Deduction": str(x.deduction) if x.deduction is not None else "Pending",
        }
        yield item(
            x.pk,
            x.version,
            {
                "Request": x.code,
                "Employee": label(x.employee),
                "Manager": label(x.manager),
                "Department": x.employee.department.name
                if x.employee.department_id
                else "",
                "Type": x.kind,
                "Start": x.start,
                "End": x.end,
                "Days": str(x.days),
                "Status": x.status,
            },
            actions(u, x),
            extra,
            {"History": history("leave", x.code)},
            ["Requests", x.status],
        )
    balances = (
        hr_scope(u, Balance.objects.all())
        if can(u, "policy")
        else Balance.objects.filter(employee=u)
    )
    for b in balances.select_related("employee").order_by("-pk"):
        yield item(
            b.pk,
            b.version,
            {
                "Employee": label(b.employee),
                "Type": b.kind,
                "Available": str(b.available),
                "Status": "Configured",
            },
            ["Edit balance"] if can(u, "policy") and b.employee_id != u.pk else [],
            {"policy": b.policy, "balance": str(b.available)},
            {"History": history("leave", balance_key(b))},
            ["Balances"],
        )
    for x in Change.objects.filter(area="leave", recipient=u).order_by("-pk"):
        yield item(
            x.pk,
            0,
            {"Reference": x.code, "Date": x.at, "Status": x.action},
            extra={"Details": x.summary},
            tags=["Notifications"],
        )
