from django.utils.timezone import now

from modules.employees.catalog import label
from modules.installation import models as i
from modules.modernization import models as r
from modules.sales import models as s
from modules.sales.services import today

from . import models as m
from .common import item
from .operations import requests, scope

VIEWS = [
    "Department queues",
    "Overdue",
    "Approvals",
    "Field service",
    "Project register",
    "Contractor bills",
    "Handover reviews",
    "Verification queues",
    "Service coverage",
    "Production readiness",
]
FORMS = {}


def options(u):
    return {}


def buttons(u):
    return []


def rows(u):
    def count(model, path, **kwargs):
        return scope(u, model.objects.filter(**kwargs), path).count()

    def row(dep, key, value, group="Pending"):
        return item(
            key,
            0,
            {"Department": dep, "Queue": key, "Count": value, "Status": group},
            tags=["Department queues", group],
        )

    yield row(
        "Sales", "Orders", count(s.Order, "enquiry__site__branch_id"), "Approvals"
    )
    yield row(
        "Sales",
        "Follow-ups",
        count(
            s.Follow, "enquiry__site__branch_id", scheduled__lt=now(), completed=None
        ),
        "Overdue",
    )
    yield row(
        "R&M",
        "Open jobs",
        scope(
            u, r.Job.objects.exclude(status="Completed"), "enquiry__lift__branch_id"
        ).count(),
    )
    yield row(
        "Installation",
        "Open installations",
        scope(u, i.Job.objects.exclude(status="Completed"), "branch_id").count(),
    )
    yield row(
        "Installation", "Contractor bills", count(i.Bill, "job__branch_id"), "Approvals"
    )
    yield row(
        "Installation",
        "Past planned end",
        scope(
            u,
            i.Job.objects.exclude(status="Completed").filter(expected__lt=today()),
            "branch_id",
        ).count(),
        "Overdue",
    )
    yield row("Dispatch", "Material requests", sum(1 for _ in requests(u)))
    yield row(
        "HR",
        "Leave verification",
        count(m.Leave, "employee__branch_id", status="HR verification"),
        "Approvals",
    )
    yield row(
        "AMC",
        "Contracts",
        count(m.Contract, "case__branch_id", submitted=True),
        "Approvals",
    )
    yield row(
        "AMC",
        "Expired",
        count(m.Contract, "case__branch_id", end__lt=today()),
        "Overdue",
    )
    for title, model, path in [
        ("Sales", s.Payment, "order__enquiry__site__branch_id"),
        ("Repair", r.Payment, "job__enquiry__lift__branch_id"),
        ("Renewal and third-party", m.AgreementReceipt, "agreement__branch_id"),
        ("AMC", m.Receipt, "contract__case__branch_id"),
    ]:
        yield row(
            "Accounts",
            title + " payments",
            count(model, path, status="Pending"),
            "Approvals",
        )
    visits = scope(u, m.Visit.objects.all(), "branch_id")
    yield row(
        "Field",
        "Open breakdowns",
        visits.filter(contract=None, agreement=None).exclude(status="Closed").count(),
        "Field service",
    )
    yield row("Field", "Today", visits.filter(date=today()).count(), "Field service")
    yield row(
        "Field",
        "Past due",
        visits.filter(date__lt=today(), departure=None).count(),
        "Overdue",
    )
    yield row(
        "Field",
        "Resolved visits",
        visits.filter(departure__isnull=False).count(),
        "Field service",
    )

    yield row(
        "Field",
        "Checked in",
        visits.filter(arrival__isnull=False, departure=None).count(),
        "Field service",
    )
    yield row(
        "Field",
        "Awaiting closure",
        visits.filter(status="Resolved").count(),
        "Approvals",
    )
    yield row("AMC", "Agreements held", count(m.Agreement, "branch_id"), "Approvals")
    for visit in visits.select_related("technician", "lift__site__project__customer"):
        site = visit.lift.site
        yield item(
            visit.code,
            0,
            {
                "Department": "Field Service",
                "Ticket": visit.code,
                "Customer": site.project.customer.name,
                "Project": site.project.name,
                "Site": site.name,
                "Date": visit.date,
                "Employee": label(visit.technician),
                "Service": visit.service,
                "Status": visit.status,
            },
            tags=["Service coverage"],
        )
    from .operations import STAGES, sources

    for obj, site in sources(u):
        sales = isinstance(obj, s.Order)
        install = isinstance(obj, i.Job)
        job = obj.job if sales else obj.order.job if install else obj.code
        employee = obj.employee if sales else obj.engineer
        common = {
            "Department": "Sales" if sales else "Installation" if install else "R&M",
            "Job": job,
            "Reference": obj.code,
            "Customer": site.project.customer.name,
            "Project": site.project.name,
            "Site": site.name,
            "Employee": label(employee),
        }
        yield item(
            obj.code,
            0,
            {
                **common,
                "Start": obj.date if sales else obj.start,
                "Expected": obj.expected,
                "Status": obj.status,
            },
            tags=["Project register"],
        )
        stages = {
            plan.milestone: plan
            for plan in m.MilestonePlan.objects.filter(source=obj.code).order_by(
                "revision"
            )
        }
        yield item(
            obj.code,
            0,
            {
                **common,
                **{
                    stage: stages[stage].expected if stage in stages else "Unplanned"
                    for stage in STAGES
                },
                "Status": "Release held",
            },
            tags=["Production readiness"],
        )
        if sales:
            continue
        handovers = (i.Handover if install else r.Handover).objects.filter(job=obj)
        for h in handovers:
            yield item(
                h.pk,
                0,
                {**common, "Date": h.proposed, "Status": h.approval},
                tags=["Handover reviews"],
            )
    for bill in scope(u, i.Bill.objects.all(), "job__branch_id"):
        site = bill.job.lift.site
        yield item(
            bill.code,
            0,
            {
                "Department": "Installation",
                "Job": bill.job.code,
                "Project": site.project.name,
                "Customer": site.project.customer.name,
                "Contractor": label(bill.assignment.contractor),
                "Stage": bill.activity.sequence,
                "Bill": bill.code,
                "Date": bill.date,
                "Status": bill.status,
            },
            tags=["Contractor bills"],
        )
    from .accounts import sources as payments

    for qs, kind in payments(u):
        for receipt in qs.defer("proof"):
            status = (
                m.Verification.objects.filter(code=receipt.code)
                .values_list("status", flat=True)
                .first()
            )
            yield item(
                receipt.code,
                0,
                {
                    "Department": "Accounts",
                    "Category": kind,
                    "Request": receipt.code,
                    "Date": receipt.date,
                    "Status": status or "Awaiting checks",
                },
                tags=["Verification queues"],
            )
