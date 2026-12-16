from django import forms
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.employees.catalog import label
from modules.employees.masters import Frequency, Material, allocate
from modules.employees.models import Employee
from modules.sales.exports import download
from modules.sales.services import image, today

from .amc import eligible, owners
from .common import check, choices, history, item, log, pick, read, scoped, staff
from .models import (
    Agreement,
    AgreementReceipt,
    Case,
    Contract,
    Supply,
    Verification,
    Visit,
)

SCHEDULE = "date scheduled technician partner? priority instructions"
AGREEMENT = "frequency owner start end amount terms proof"
FORMS = {
    "Schedule reminder": "date amount remarks",
    "Submit payment proof": "reference amount date mode proof",
    "Log breakdown": "lift " + SCHEDULE,
    "Plan agreement visit": "agreement service " + SCHEDULE,
    "Plan maintenance": "contract service " + SCHEDULE,
    "Reschedule": SCHEDULE + " reason",
    "Acknowledge": "",
    "On the Way": "",
    "Check-In": "",
    "Start work": "",
    "Waiting for Material": "reason",
    "Resume work": "",
    "Request material": "material quantity reason",
    "Submit service report": "findings work pending? used? customer_remarks? acknowledgement next_visit? proof?",
    "Check-Out": "",
    "Manager closure": "remarks",
    "Prepare renewal": "contract " + AGREEMENT,
    "Third-party AMC": "lift " + AGREEMENT,
}
VIEWS = [
    "Assignments",
    "Today",
    "Breakdowns",
    "Maintenance plans",
    "Overdue",
    "Active sessions",
    "Reports submitted",
    "Closed",
    "Renewals",
    "Third-party AMC",
    "Workload",
    "Material requests",
    "Service history",
    "Site register",
    "Response times",
    "Daily performance",
    "Group plans",
]
NEXT = {
    "Assigned": "Acknowledge",
    "Acknowledged": "On the Way",
    "On the Way": "Check-In",
    "Reached Site": "Start work",
    "Work In Progress": "Submit service report",
    "Waiting for Material": "Resume work",
    "Report recorded": "Check-Out",
}
STATES = dict(
    zip(
        NEXT.values(),
        [
            "Acknowledged",
            "On the Way",
            "Reached Site",
            "Work In Progress",
            "Report recorded",
            "Work In Progress",
            "Resolved",
        ],
        strict=True,
    )
)


def planner(u):
    return "field.plan" in u.role.grants


def branch(u, qs):
    if not u.role.global_scope or u.role.own_branch:
        return qs.filter(branch_id=u.branch_id)
    return qs


def jobs(u):
    qs = branch(u, Visit.objects.all())
    return qs if planner(u) else qs.filter(Q(technician=u) | Q(team=u)).distinct()


def techs(u):
    return branch(u, staff().filter(role__grants__contains=["field.work"]))


def contracts(u):
    return Contract.objects.filter(
        case__in=scoped(u, Case.objects.all()), submitted=True
    )


def buttons(u):
    return (["Log breakdown"] if planner(u) else []) + (
        [
            "Plan agreement visit",
            "Plan maintenance",
            "Prepare renewal",
            "Third-party AMC",
        ]
        if planner(u) and "amc.manage" in u.role.grants
        else []
    )


def options(u):
    data = {
        "material": choices(
            branch(
                u,
                Material.objects.filter(
                    active=True, unit__active=True, store__active=True
                ),
            )
        )
    }
    if planner(u):
        people = choices(techs(u))
        data.update(
            technician=people,
            partner=people,
            lift=[
                {
                    "id": x.pk,
                    "name": label(x) + " · " + x.site.name,
                    "branch": x.branch_id,
                }
                for x in eligible(u)
            ],
            agreement=[
                {
                    "id": x.pk,
                    "name": x.code + " · " + label(x.lift),
                    "branch": x.branch_id,
                }
                for x in scoped(u, Agreement.objects.all()).defer("document")
                if "amc.manage" in u.role.grants
            ],
            contract=[
                {
                    "id": x.pk,
                    "name": x.code + " · " + label(x.case.lift),
                    "branch": x.case.branch_id,
                }
                for x in contracts(u)
                if "amc.manage" in u.role.grants
            ],
            frequency=choices(scoped(u, Frequency.objects.filter(active=True)))
            if "amc.manage" in u.role.grants
            else [],
            owner=choices(owners(u)) if "amc.manage" in u.role.grants else [],
        )
    return data


def actions(u, v):
    out = []
    if planner(u) and v.status in (
        "Assigned",
        "Acknowledged",
        "Planned · approval held",
    ):
        out.append("Reschedule")
    if v.technician_id == u.pk and "field.work" in u.role.grants:
        if v.status in NEXT:
            out.append(NEXT[v.status])
        if v.status == "Work In Progress":
            out += ["Waiting for Material", "Request material"]
        if v.status == "Waiting for Material":
            out.append("Request material")
    if (
        v.status == "Resolved"
        and "field.close" in u.role.grants
        and v.technician_id != u.pk
    ):
        out.append("Manager closure")
    return out


def schedule(u, d, v):
    v.date = read(d, "date", "date")
    try:
        v.scheduled = forms.TimeField().clean(d.get("scheduled"))
    except forms.ValidationError as exc:
        raise ValidationError({"scheduled": "Use HH:MM."}) from exc
    if v.agreement_id:
        check(
            v.agreement.start <= v.date <= v.agreement.end,
            "date",
            "Outside agreement validity.",
        )
    if v.contract_id:
        check(
            v.contract.start <= v.date <= v.contract.end,
            "date",
            "Outside contract validity.",
        )
    people = techs(u).filter(branch_id=v.branch_id)
    lead = pick(d, "technician", people)
    partner = (
        pick(d, "partner", people.exclude(pk=lead.pk)) if d.get("partner") else None
    )
    ids = [lead.pk] + ([partner.pk] if partner else [])
    list(Employee.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    for pk in ids:
        other = (
            Visit.objects.filter(date=v.date)
            .exclude(pk=v.pk)
            .filter(Q(technician_id=pk) | Q(team__id=pk))
            .distinct()
        )
        check(
            other.count() < 4,
            "date",
            "Four visits already assigned. Fifth-visit authority unresolved under OD-03.",
        )
        check(
            not other.filter(scheduled=v.scheduled).exists(),
            "scheduled",
            "Employee already assigned at this time.",
        )
    taken = set(
        Visit.objects.filter(date=v.date, technician=lead)
        .exclude(pk=v.pk)
        .values_list("slot", flat=True)
    )
    v.slot = next(n for n in range(1, 5) if n not in taken)
    v.technician = lead
    v.priority = read(d, "priority")
    v.instructions = read(d, "instructions")
    v.status = (
        "Planned · approval held" if v.contract_id or v.agreement_id else "Assigned"
    )
    v.supervisor = u
    v.save()
    v.team.set([partner] if partner else [])
    if partner:
        log(u, "field", v.code, "Group assignment", str(v.date), partner)


def evidence(d):
    check(hasattr(d.get("proof"), "size"), "proof", "Use JPEG or PNG.")
    return image(d["proof"])


def run(u, a, d):
    if a in ("Submit payment proof", "Schedule reminder"):
        if not planner(u) or "amc.manage" not in u.role.grants:
            raise PermissionDenied()
        agreement = pick(d, "id", scoped(u, Agreement.objects.select_for_update()))
        if a == "Schedule reminder":
            from .amc import schedule_notice

            note = schedule_notice(u, d, agreement)
            log(u, "field", agreement.code, a, note, agreement.owner)
            return agreement.code
        amount = read(d, "amount", "number")
        date = read(d, "date", "date")
        check(date <= today(), "date", "No future payment dates.")
        check(
            0 < amount <= agreement.amount, "amount", "Check amount against agreement."
        )
        code = allocate("payments")
        AgreementReceipt.objects.create(
            code=code,
            actor=u,
            agreement=agreement,
            reference=read(d, "reference").upper(),
            date=date,
            mode=read(d, "mode"),
            amount=amount,
            proof=evidence(d),
        )
        log(u, "field", agreement.code, a, code, agreement.owner)
        return code
    if a in buttons(u):
        ctr = (
            pick(d, "contract", contracts(u))
            if a in ("Plan maintenance", "Prepare renewal")
            else None
        )
        agreement = (
            pick(d, "agreement", scoped(u, Agreement.objects.all()))
            if a == "Plan agreement visit"
            else None
        )
        lift = (
            agreement.lift
            if agreement
            else ctr.case.lift
            if ctr
            else pick(d, "lift", eligible(u))
        )
        if a in ("Prepare renewal", "Third-party AMC"):
            dep = pick(d, "owner", owners(u).filter(branch=lift.branch))
            freq = pick(
                d,
                "frequency",
                Frequency.objects.filter(
                    active=True, department=dep.department, branch=lift.branch
                ),
            )
            start, end = read(d, "start", "date"), read(d, "end", "date")
            amount = read(d, "amount", "number")
            check(
                amount > 0 and start <= end and (not ctr or start > ctr.end),
                "start",
                "Check renewal dates and positive amount.",
            )
            code = allocate("renewals" if ctr else "third-party")
            Agreement.objects.create(
                code=code,
                actor=u,
                previous=ctr,
                lift=lift,
                department=dep.department,
                branch=lift.branch,
                owner=dep,
                frequency=freq,
                start=start,
                end=end,
                amount=amount,
                terms=read(d, "terms"),
                document=evidence(d),
                kind=a,
            )
            log(u, "field", code, a, "Approval and payment pending", dep)
            return code
        v = Visit(
            code=allocate("visits" if ctr or agreement else "breakdowns"),
            branch=lift.branch,
            lift=lift,
            contract=ctr,
            agreement=agreement,
            service=read(d, "service") if ctr or agreement else "Breakdown",
        )
        schedule(u, d, v)
        note = v.instructions
    else:
        if a in (
            "Plan maintenance",
            "Plan agreement visit",
            "Prepare renewal",
            "Third-party AMC",
            "Log breakdown",
        ):
            raise PermissionDenied()
        v = get_object_or_404(
            Visit.objects.select_for_update(), pk=pick(d, "id", jobs(u)).pk
        )
        if not jobs(u).filter(pk=v.pk).exists() or a not in actions(u, v):
            raise PermissionDenied()
        check(
            str(v.version) == str(d.get("version")),
            "version",
            "Reopen this changed assignment.",
        )
        note = ""
        if a == "Reschedule":
            note = label(v.technician) + " · " + str(v.date) + " · " + read(d, "reason")
            schedule(u, d, v)
        elif a == "Request material":
            mat = pick(
                d,
                "material",
                Material.objects.filter(
                    active=True,
                    branch=v.branch,
                    unit__active=True,
                    store__active=True,
                    unit__branch=v.branch,
                    store__branch=v.branch,
                ),
            )
            qty = read(d, "quantity", "number")
            check(
                qty > 0 and qty.as_tuple().exponent >= -3,
                "quantity",
                "Enter a positive quantity with up to three decimals.",
            )
            request = Supply.objects.create(
                code=allocate("supply"),
                visit=v,
                material=mat,
                actor=u,
                quantity=qty,
                reason=read(d, "reason"),
            )
            note = request.code
        elif a == "Manager closure":
            note = read(d, "remarks")
            v.status = "Closed"
        elif a == "Waiting for Material":
            note = read(d, "reason")
            v.status = a
        else:
            if a == "Check-In":
                check(v.date == today(), "date", "Check in on the scheduled day only.")
                v.arrival = now()
            if a == "Check-Out":
                v.departure = now()
            if a == "Submit service report":
                for key in [
                    "findings",
                    "work",
                    "pending",
                    "used",
                    "customer_remarks",
                    "acknowledgement",
                    "next_visit",
                ]:
                    setattr(
                        v,
                        key,
                        read(
                            d,
                            key,
                            optional=key not in ("findings", "work", "acknowledgement"),
                        ),
                    )
                if d.get("proof"):
                    v.photo = evidence(d)
            v.status = STATES[a]
        v.version += 1
        v.save()
    log(u, "field", v.code, a, note, v.technician if planner(u) else v.supervisor)
    return v.code


def download_proof(u, code):
    if (
        planner(u)
        and "amc.manage" in u.role.grants
        and Agreement.objects.filter(code=code).exists()
    ):
        raw = get_object_or_404(scoped(u, Agreement.objects.all()), code=code).document
    else:
        raw = get_object_or_404(jobs(u), code=code, photo__isnull=False).photo
    log(u, "field", code, "Download evidence")
    return download(bytes(raw), "jpg", "evidence")


def rows(u):
    workload = {}
    performance = {}
    for v in (
        jobs(u)
        .defer("photo")
        .select_related("lift__site__project__customer", "technician", "supervisor")
        .order_by("-pk")
    ):
        site = v.lift.site
        team = list(v.team.all())
        for person in [v.technician, *team]:
            key = (v.date, label(person))
            workload[key] = workload.get(key, 0) + 1
        perf = performance.setdefault((v.date, label(v.technician)), [0, 0, 0, 0])
        perf[0] += 1
        perf[1] += int(bool(v.arrival))
        perf[2] += int(bool(v.departure))
        perf[3] += int(v.status == "Closed")
        tags = [
            "Assignments",
            "Maintenance plans" if v.contract_id or v.agreement_id else "Breakdowns",
        ]
        if team:
            tags.append("Group plans")
        if v.date == today():
            tags.append("Today")
        if v.date < today() and not v.departure:
            tags.append("Overdue")
        if v.arrival and not v.departure:
            tags.append("Active sessions")
        if v.work:
            tags.append("Reports submitted")
        if v.status == "Closed":
            tags.append("Closed")
        extra = {
            "Customer": site.project.customer.name,
            "Project": site.project.name,
            "Address": site.address,
            "Contact": site.contact + " " + site.phone,
            "Lift": label(v.lift),
            "Supervisor": label(v.supervisor),
            "Department": v.technician.department.name
            if v.technician.department_id
            else "",
            "Team": ", ".join(map(label, team)),
            "Instructions": v.instructions,
            "Visit number": v.slot,
            "Frequency": label(v.agreement.frequency)
            if v.agreement_id
            else label(v.contract.quote.frequency)
            if v.contract_id
            else "On demand",
            "Arrival": v.arrival,
            "Departure": v.departure,
            "Findings": v.findings,
            "Work": v.work,
            "Pending": v.pending,
            "Materials": v.used,
            "Acknowledgement": v.acknowledgement,
            "Customer remarks": v.customer_remarks,
            "Next visit": v.next_visit,
            "Contract": v.agreement.code
            if v.agreement_id
            else v.contract.code
            if v.contract_id
            else "Breakdown ticket",
            "branch": v.branch_id,
        }
        yield item(
            v.pk,
            v.version,
            {
                "Reference": v.code,
                "Date": v.date,
                "Time": str(v.scheduled),
                "Site": site.name,
                "Service": v.service,
                "Priority": v.priority,
                "Technician": label(v.technician),
                "Status": v.status,
            },
            actions(u, v),
            extra,
            {"History": history("field", v.code)},
            tags,
            v.code if v.photo else None,
        )
        yield item(
            v.pk,
            v.version,
            {
                "Ticket": v.code,
                "Technician": label(v.technician),
                "Date": v.date,
                "Reported": v.created,
                "Arrival": v.arrival,
                "Departure": v.departure,
                "Minutes to arrival": round(
                    (v.arrival - v.created).total_seconds() / 60
                )
                if v.arrival
                else None,
                "Minutes on site": round((v.departure - v.arrival).total_seconds() / 60)
                if v.departure
                else None,
                "Status": v.status,
            },
            extra=extra,
            tags=["Response times"] if not v.contract_id and not v.agreement_id else [],
        )
        if v.work:
            yield item(
                v.pk,
                v.version,
                {
                    "Ticket": v.code,
                    "Date": v.date,
                    "Site": site.name,
                    "Lift": label(v.lift),
                    "Technician": label(v.technician),
                    "Work": v.work,
                    "Acknowledgement": v.acknowledgement,
                    "Status": v.status,
                },
                extra=extra,
                tags=["Service history"],
            )
        for r in Supply.objects.filter(visit=v):
            yield item(
                r.pk,
                0,
                {
                    "Request": r.code,
                    "Ticket": v.code,
                    "Date": v.date,
                    "Site": site.name,
                    "Lift": label(v.lift),
                    "Contract": extra["Contract"],
                    "Customer": extra["Customer"],
                    "Project": extra["Project"],
                    "Material": label(r.material),
                    "Quantity": str(r.quantity),
                    "Employee": label(r.actor),
                    "Reason": r.reason,
                    "Status": "Approval held",
                },
                tags=["Material requests"],
            )
    for (date, name), (total, arrived, finished, closed) in performance.items():
        yield item(
            name,
            0,
            {
                "Date": date,
                "Employee": name,
                "Lead visits": total,
                "Arrived": arrived,
                "Checked out": finished,
                "Closed": closed,
                "Outstanding": total - closed,
                "Status": "Complete" if total == closed else "Pending",
            },
            tags=["Daily performance"],
        )
    for (date, name), count in workload.items():
        yield item(
            name,
            0,
            {
                "Employee": name,
                "Date": date,
                "Visits": count,
                "Status": "Full" if count >= 4 else "Assigned",
            },
            tags=["Workload"],
        )
    if planner(u) and "amc.manage" in u.role.grants:
        for c in contracts(u).select_related(
            "case__lift__site__project__customer", "quote__frequency", "case__owner"
        ):
            lift = c.case.lift
            site = lift.site
            visits = jobs(u).filter(contract=c)
            last = visits.filter(departure__isnull=False).order_by("-departure").first()
            upcoming = (
                visits.filter(date__gte=today(), departure=None)
                .order_by("date", "scheduled")
                .first()
            )
            yield item(
                c.pk,
                1,
                {
                    "Customer": site.project.customer.name,
                    "Site": site.name,
                    "Lift": label(lift),
                    "Contract": c.code,
                    "Expiry": c.end,
                    "Last visit": last.date if last else None,
                    "Next plan": upcoming.date if upcoming else None,
                    "Status": "Expired" if c.end < today() else "Activation held",
                },
                extra={
                    "Address": site.address,
                    "Lifts at site": eligible(u).filter(site=site).count(),
                    "Employee": label(upcoming.technician)
                    if upcoming
                    else label(c.case.owner),
                    "Frequency": label(c.quote.frequency),
                    "Amount": str(c.quote.amount),
                },
                tags=["Site register"],
            )
        for x in scoped(u, Agreement.objects.all()).defer("document"):
            yield item(
                x.pk,
                1,
                {
                    "Reference": x.code,
                    "Site": x.lift.site.name,
                    "Lift": label(x.lift),
                    "Start": x.start,
                    "End": x.end,
                    "Amount": str(x.amount),
                    "Status": "Approval held",
                },
                actions=["Submit payment proof", "Schedule reminder"],
                groups={
                    "Payment requests": [
                        {
                            "Request": r.code,
                            "Reference": r.reference,
                            "Amount": str(r.amount),
                            "Checks": Verification.objects.filter(code=r.code)
                            .values_list("status", flat=True)
                            .first()
                            or "Awaiting checks",
                            "Status": r.status,
                        }
                        for r in AgreementReceipt.objects.filter(agreement=x).defer(
                            "proof"
                        )
                    ],
                    "History": history("field", x.code),
                },
                extra={
                    "Customer": x.lift.site.project.customer.name,
                    "Project": x.lift.site.project.name,
                    "Lifts at site": eligible(u).filter(site=x.lift.site).count(),
                    "Terms": x.terms,
                    "Previous": x.previous.code if x.previous_id else "Third party",
                    "Frequency": label(x.frequency),
                    "Employee": label(x.owner),
                    "Serial": x.lift.serial_number,
                    "Model": x.lift.model,
                    "Manufacturer": x.lift.manufacturer,
                },
                tags=["Renewals" if x.previous_id else "Third-party AMC"],
                file=x.code,
            )
