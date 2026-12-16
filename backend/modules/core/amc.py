from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.shortcuts import get_object_or_404

from modules.employees.catalog import label
from modules.employees.masters import AmcType, Frequency, Lift, allocate
from modules.installation.models import Job
from modules.modernization.services import lifts
from modules.sales.services import image, today

from .common import (
    check,
    choices,
    history,
    item,
    log,
    pick,
    read,
    require_action,
    scoped,
    staff,
)
from .models import (
    Agreement,
    AgreementReceipt,
    Case,
    Contract,
    DueNotice,
    Quote,
    Receipt,
    Reminder,
    Verification,
)

FORMS = {
    "Submit payment proof": "reference amount date mode proof",
    "New enquiry": "lift installation? owner date requirements",
    "Edit enquiry": "requirements",
    "Reassign": "owner reason",
    "Submit quotation": "kind frequency date validity amount terms",
    "Record acceptance": "decision",
    "Return quotation": "decision reason",
    "Prepare contract": "start end remarks?",
    "Edit contract": "start end remarks?",
    "Submit contract": "",
    "Record signature": "remarks",
}
FORMS["Schedule reminder"] = "date amount remarks"
VIEWS = [
    "AMC register",
    "Quotation pending",
    "Confirmation pending",
    "Contracts",
    "Not activated",
    "Renewal pending",
    "Expired",
    "Reminder calendar",
    "Warranty register",
    "Site records",
    "Payment reminders",
    "Customer statements",
]


def owners(u):
    return scoped(
        u, staff().filter(role__grants__contains=["amc.manage"], role__locked=False)
    )


def eligible(u):
    return lifts(u).filter(
        site__branch_id=F("branch_id"),
        site__project__branch_id=F("branch_id"),
        site__project__customer__branch_id=F("branch_id"),
    )


def sources(u):
    return Job.objects.filter(lift__in=eligible(u)).select_related("order")


def options(u):
    if "amc.manage" not in u.role.grants:
        return {}
    return {
        "lift": [
            {
                "id": x.pk,
                "name": f"{x.site.project.customer.name} / {x.site.project.name} / {x.site.name} / {label(x)}",
                "branch": x.branch_id,
            }
            for x in eligible(u)
        ],
        "installation": [
            {
                "id": j.pk,
                "name": j.code + " · " + j.order.code + " · " + j.order.job,
                "lift": j.lift_id,
            }
            for j in sources(u)
        ],
        "owner": choices(owners(u)),
        "kind": choices(scoped(u, AmcType.objects.filter(active=True))),
        "frequency": choices(scoped(u, Frequency.objects.filter(active=True))),
    }


def actions(c):
    contract = getattr(c, "contract", None)
    if contract:
        return (
            ([] if contract.submitted else ["Edit contract", "Submit contract"])
            + ([] if contract.signed else ["Record signature"])
            + payment_actions(contract)
            + ["Reassign"]
        )
    if c.status == "Confirmed":
        return ["Prepare contract", "Reassign"]
    return ["Reassign", "Submit quotation"] + (
        ["Record acceptance", "Return quotation"]
        if c.status == "Confirmation pending"
        else ["Edit enquiry"]
    )


def payment_actions(contract):
    return (
        (
            ["Submit payment proof"]
            + (["Schedule reminder"] if settings.FINAL_REVIEW else [])
        )
        if contract.submitted
        else []
    )


def schedule_notice(u, d, source):
    is_contract = isinstance(source, Contract)
    amount = read(d, "amount", "number")
    total = source.quote.amount if is_contract else source.amount
    check(
        0 < amount <= total,
        "amount",
        "Use a positive amount within the contract value.",
    )
    due = read(d, "date", "date")
    DueNotice.objects.create(
        actor=u,
        contract=source if is_contract else None,
        agreement=None if is_contract else source,
        owner=source.case.owner if is_contract else source.owner,
        amount=amount,
        date=due,
        remarks=read(d, "remarks"),
    )
    return f"{source.code} · {due}"


def reminder_row(n):
    source = n.contract or n.agreement
    receipts = (
        source.receipt_set.all()
        if n.contract_id
        else AgreementReceipt.objects.filter(agreement=source)
    )
    return {
        "Contract": source.code,
        "Due": n.date,
        "Amount": str(n.amount),
        "Employee": label(n.owner),
        "Evidence submitted": str(sum(x.amount for x in receipts.defer("proof"))),
        "Status": "Upcoming"
        if n.date > today()
        else "Due"
        if n.date == today()
        else "Overdue",
    }


def statement(contract):
    return {
        "Amount": str(contract.quote.amount),
        "Verified": "0.00",
        "Outstanding": str(contract.quote.amount),
        "Invoice": "Awaiting Accounts",
    }


def run(u, a, d):
    require_action(u, "amc.manage")
    check(a in FORMS, "action", "Unavailable action.")
    if a == "New enquiry":
        lift = pick(d, "lift", eligible(u))
        Lift.objects.select_for_update().get(pk=lift.pk)
        source = (
            pick(d, "installation", sources(u).filter(lift=lift))
            if d.get("installation")
            else None
        )
        person = pick(d, "owner", owners(u).filter(branch=lift.branch))
        c = Case.objects.create(
            lift=lift,
            installation=source,
            actor=u,
            owner=person,
            department=person.department,
            branch=lift.branch,
            code=allocate("amc-enquiry"),
            date=read(d, "date", "date"),
            requirements=read(d, "requirements"),
        )
        log(u, "amc", c.code, a, label(person), person)
        return c.code
    c = get_object_or_404(
        scoped(u, Case.objects.select_for_update()), pk=read(d, "id", "id")
    )
    check(
        str(c.version) == str(d.get("version")) and a in actions(c),
        "action",
        "Reopen the latest record or check its status.",
    )
    q = c.quote_set.last()
    note = ""
    if a == "Edit enquiry":
        note = c.requirements
        c.requirements = read(d, "requirements")
    elif a == "Reassign":
        prev = c.owner
        c.owner = pick(
            d, "owner", owners(u).filter(branch=c.branch, department=c.department)
        )
        check(prev != c.owner, "owner", "Choose a different employee.")
        note = f"{label(prev)} → {label(c.owner)} · {read(d, 'reason')}"
    elif a == "Submit quotation":
        date = read(d, "date", "date")
        validity = read(d, "validity", "date")
        amount = read(d, "amount", "number")
        check(
            c.date <= date <= validity,
            "validity",
            "Check enquiry, quote and validity dates.",
        )
        check(amount > 0, "amount", "Enter a positive amount.")
        if q and q.status == "Submitted":
            q.status = "Superseded"
            q.save()
        fields = {
            k: pick(
                d,
                k,
                model.objects.filter(
                    branch=c.branch, department=c.department, active=True
                ),
            )
            for k, model in [("kind", AmcType), ("frequency", Frequency)]
        }
        q = Quote.objects.create(
            case=c,
            actor=u,
            code=allocate("amc-quote"),
            date=date,
            validity=validity,
            amount=amount,
            terms=read(d, "terms"),
            **fields,
        )
        note = q.code
        c.status = "Confirmation pending"
    elif a in ("Record acceptance", "Return quotation"):
        q.decision = read(d, "decision", "date")
        check(q.date <= q.decision <= today(), "decision", "Check decision date.")
        if a == "Record acceptance":
            check(today() <= q.validity, "validity", "Expired. Submit a revision.")
            q.status = "Accepted"
            c.status = "Confirmed"
        else:
            note = q.reason = read(d, "reason")
            q.status = "Returned"
            c.status = "Quotation pending"
        q.save()
    elif a in ("Prepare contract", "Edit contract"):
        start = read(d, "start", "date")
        end = read(d, "end", "date")
        check(start <= end, "end", "End must follow start.")
        Lift.objects.select_for_update().get(pk=c.lift_id)
        check(
            not Contract.objects.filter(
                case__lift=c.lift, start__lte=end, end__gte=start
            )
            .exclude(case=c)
            .exists(),
            "start",
            "Overlapping contract for this lift.",
        )
        contract = getattr(c, "contract", None)
        if not contract:
            contract = Contract(case=c, actor=u, quote=q, code=allocate("amc-contract"))
        else:
            note = (
                f"Previous dates {contract.start} to {contract.end}. {contract.remarks}"
            )
        contract.start = start
        contract.end = end
        contract.remarks = read(d, "remarks", optional=True)
        contract.save()
        contract.reminder_set.all().delete()
        Reminder.objects.bulk_create(
            [
                Reminder(contract=contract, due=end - timedelta(days=n), days=n)
                for n in [90, 60, 30, 15, 0]
            ]
        )
        c.status = "Draft contract"
    elif a == "Submit contract":
        c.contract.submitted = True
        c.contract.save()
        c.status = "Approval pending"
    elif a == "Record signature":
        note = read(d, "remarks")
        c.contract.signed = True
        c.contract.save()
    else:
        note = (
            schedule_notice(u, d, c.contract)
            if a == "Schedule reminder"
            else payment(u, c.contract, d).code
        )
    c.version += 1
    c.save()
    log(u, "amc", c.code, a, note, c.owner)
    return c.code


def payment(u, contract, d):
    amount = read(d, "amount", "number")
    date = read(d, "date", "date")
    check(
        0 < amount <= contract.quote.amount, "amount", "Check amount against contract."
    )
    check(date <= today(), "date", "No future payment dates.")
    check(hasattr(d.get("proof"), "size"), "proof", "Attach an image.")
    return Receipt.objects.create(
        contract=contract,
        actor=u,
        code=allocate("payments"),
        date=date,
        amount=amount,
        mode=read(d, "mode"),
        reference=read(d, "reference").upper(),
        proof=image(d["proof"]),
    )


def rows(u):
    if settings.FINAL_REVIEW:
        from django.db.models import Q

        contracts = Contract.objects.filter(case__in=scoped(u, Case.objects.all()))
        agreements = scoped(u, Agreement.objects.all())
        for n in DueNotice.objects.filter(
            Q(contract__in=contracts) | Q(agreement__in=agreements)
        ):
            yield item(
                n.pk,
                0,
                reminder_row(n),
                extra={
                    "Remarks": n.remarks,
                    "Settlement": "No credit until Accounts approval",
                },
                tags=["Payment reminders"],
            )
        for sources in (contracts, agreements):
            for source in sources:
                ctr = isinstance(source, Contract)
                lift = source.case.lift if ctr else source.lift
                receipts = (
                    source.receipt_set.all()
                    if ctr
                    else AgreementReceipt.objects.filter(agreement=source)
                )
                value = source.quote.amount if ctr else source.amount
                submitted = sum(x.amount for x in receipts.defer("proof"))
                yield item(
                    source.code,
                    0,
                    {
                        "Customer": lift.site.project.customer.name,
                        "Project": lift.site.project.name,
                        "Lift": label(lift),
                        "Contract": source.code,
                        "Expiry": source.end,
                        "Invoice": "Awaiting Accounts",
                        "Submitted": str(submitted),
                        "Outstanding": str(value),
                        "Status": "Part submitted"
                        if 0 < submitted < value
                        else "Checks pending"
                        if submitted
                        else "No evidence",
                    },
                    extra={
                        "Credit": "Held OD-07",
                        "Type": "AMC" if ctr else source.kind,
                    },
                    groups={
                        "References": [
                            {
                                "Request": r.code,
                                "Date": r.date,
                                "Amount": str(r.amount),
                                "Status": Verification.objects.filter(code=r.code)
                                .values_list("status", flat=True)
                                .first()
                                or r.status,
                            }
                            for r in receipts.defer("proof")
                        ]
                    },
                    tags=["Customer statements"],
                )

    for c in scoped(
        u,
        Case.objects.select_related(
            "owner", "contract", "installation__order", "lift__site__project__customer"
        ),
    ).order_by("-pk"):
        site = c.lift.site
        ctr = getattr(c, "contract", None)
        groups = {
            "Quotations": [
                {
                    "Reference": q.code,
                    "Status": q.status,
                    "Date": q.date,
                    "Valid through": q.validity,
                    "Amount": str(q.amount),
                    "Terms": q.terms,
                    "Type": label(q.kind),
                    "Frequency": label(q.frequency),
                    "Decision": q.decision,
                    "Reason": q.reason,
                }
                for q in c.quote_set.order_by("-pk")
            ],
            "History": history("amc", c.code),
        }
        extra = {
            "requirements": c.requirements,
            "owner": c.owner_id,
            "department": c.department_id,
            "branch": c.branch_id,
            "Address": site.address,
            "Site lift count": eligible(u).filter(site=site).count(),
            "Warranty end": c.lift.warranty_end,
            "Source": f"{c.installation.code} · {c.installation.order.code} · {c.installation.order.job}"
            if c.installation
            else "Existing lift",
        }
        tags = ["AMC register", c.status, "Site records"]
        if ctr:
            tags += ["Contracts", "Not activated"]
            days = (ctr.end - today()).days
            if days <= 90:
                tags.append("Renewal pending")
            if days < 0:
                tags.append("Expired")
            extra.update(
                start=ctr.start,
                end=ctr.end,
                remarks=ctr.remarks,
                Signed="Yes" if ctr.signed else "No",
                Submitted="Yes" if ctr.submitted else "No",
                Approval=ctr.approval,
                Frequency=label(ctr.quote.frequency),
                **{"Contract type": label(ctr.quote.kind), "Days to expiry": days},
            )
            groups["Statement"] = [statement(ctr)]
            groups["Payment requests"] = [
                {
                    "Request": x.code,
                    "Reference": x.reference,
                    "Amount": str(x.amount),
                    "Status": x.status,
                    "Accounts": Verification.objects.filter(code=x.code)
                    .values_list("status", flat=True)
                    .first()
                    or "Awaiting checks",
                }
                for x in ctr.receipt_set.defer("proof")
            ]
            groups["Reminders"] = [
                {
                    "Due": r.due,
                    "Days before expiry": r.days,
                    "Status": "Due" if r.due <= today() else "Upcoming",
                    "Delivery": "Internal only",
                }
                for r in ctr.reminder_set.order_by("due")
            ]
            for r in groups["Reminders"]:
                yield item(
                    c.pk,
                    c.version,
                    {"Contract": ctr.code, "Lift": label(c.lift), **r},
                    tags=["Reminder calendar"],
                )
        yield item(
            c.pk,
            c.version,
            {
                "Enquiry": c.code,
                "Customer": site.project.customer.name,
                "Project": site.project.name,
                "Site": site.name,
                "Lift": label(c.lift),
                "Employee": label(c.owner),
                "Contract": ctr.code if ctr else "—",
                "Expiry": ctr.end if ctr else "—",
                "Status": c.status,
            },
            actions(c) if "amc.manage" in u.role.grants else [],
            extra,
            groups,
            tags,
        )
    for x in eligible(u):
        yield item(
            x.pk,
            0,
            {
                "Lift": label(x),
                "Site": x.site.name,
                "Customer": x.site.project.customer.name,
                "Warranty end": x.warranty_end,
                "Status": "Unknown"
                if not x.warranty_end
                else "Ended"
                if x.warranty_end < today()
                else "In warranty",
            },
            tags=["Warranty register"],
        )


def buttons(u):
    return ["New enquiry"] if "amc.manage" in u.role.grants else []
