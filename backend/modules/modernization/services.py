"""BRD §§6 and 11. One locked enquiry version per command."""

from hashlib import sha256

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers as s
from rest_framework.exceptions import PermissionDenied

from modules.employees.api import record
from modules.employees.catalog import require, scope
from modules.employees.masters import Lift, Material, allocate
from modules.employees.models import Employee
from modules.employees.references import references
from modules.sales.services import ensure, image, today

from .models import (
    CATEGORIES,
    MILESTONES,
    PROGRESS_STATES,
    Assignment,
    Enquiry,
    Evaluation,
    Evidence,
    Handover,
    Inspection,
    Job,
    Outbox,
    Payment,
    Progress,
    Quote,
    Requirement,
    Safety,
)

FORMS = {
    "correct_type": "work_type reason",
    "create": "customer project site lift date lift_number age_years condition problem repairs modernization contact engineer visit remarks",
    "assign": "engineer visit reason",
    "respond": "status reason remarks",
    "inspect": "engineer scheduled actual condition faults findings remarks",
    "evaluate": "repairs modernization materials recommendations remarks",
    "quote": "work quantity unit amount date validity terms remarks",
    "submit": "",
    "accept": "decision",
    "reject": "decision reason",
    "job": "work_type description materials terms engineer manager start expected remarks",
    "material": "material quantity required_date remarks",
    "payment": "category amount date mode reference file remarks",
    "progress": "milestone owner planned actual percent status blocking_reason remarks",
    "safety": "date inspector testing findings defects corrections pending result remarks",
    "prepare": "completion pending customer_remarks acknowledgement proposed remarks",
    "attach": "file remarks",
}
ACCESS = {
    "correct_type": "job",
    "submit": "quote",
    "accept": "confirm",
    "reject": "confirm",
    "attach": "files",
}
CHILDREN = {
    "inspection": Inspection,
    "evaluation": Evaluation,
    "quotation": Quote,
    "job": Job,
    "material": Requirement,
    "test": Safety,
    "handover": Handover,
    "progress": Progress,
}


def field(key, action):
    if key == "work_type":
        return s.ChoiceField(settings.RM_WORK_TYPES)
    if action == "progress":
        if key == "status":
            return s.ChoiceField(PROGRESS_STATES)
        if key == "blocking_reason":
            return s.CharField(required=False, allow_blank=True, max_length=1000)
        if key == "percent":
            return s.IntegerField(min_value=0, max_value=99)
    optional = (
        key
        in [
            "remarks",
            "pending",
            "defects",
            "corrections",
            "repairs",
            "modernization",
            "customer_remarks",
            "acknowledgement",
        ]
        or key == "actual"
        and action == "progress"
        or key == "reason"
        and action == "respond"
    )
    if (
        key
        in "customer project site lift engineer manager material owner inspector".split()
    ):
        return s.IntegerField(min_value=1, max_value=10**18)
    if (
        key
        in "date visit scheduled actual validity decision start expected required_date planned proposed completion".split()
    ):
        return s.DateField(required=not optional, allow_null=optional)
    if key in ("age_years", "percent"):
        return s.IntegerField(min_value=0, max_value=100 if key == "percent" else 32767)
    if key == "file":
        return s.FileField()
    if key == "quantity":
        return s.DecimalField(12, 3)
    if key == "amount":
        return s.DecimalField(15, 2)
    if key == "category":
        return s.ChoiceField(CATEGORIES)
    if key == "milestone":
        return s.ChoiceField(MILESTONES)
    if key == "status" and action == "respond":
        return s.ChoiceField(["In Process", "Lost"])
    return s.CharField(max_length=2000, required=not optional, allow_blank=optional)


def parse(a, data):
    fields = {k: field(k, a) for k in FORMS[a].split()}
    if a != "create":
        fields["version"] = s.IntegerField(min_value=0)
    if a in ("submit", "accept", "reject", "job", "attach"):
        fields["target"] = s.IntegerField(min_value=1, max_value=10**18)
    if a == "attach":
        fields["section"] = s.ChoiceField(["enquiry", *CHILDREN])
    serializer = type("Command", (s.Serializer,), fields)(data=data)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def visible(u):
    require(u, "rm.view")
    qs = Enquiry.objects.all()
    if not u.role.global_scope:
        qs = qs.filter(department=u.department)
    if u.role.own_branch:
        qs = qs.filter(lift__branch_id=u.branch_id)
    return qs


def lifts(u):
    return (
        references(u, Lift)
        .filter(
            active=True,
            site__active=True,
            site__project__active=True,
            site__project__customer__active=True,
            branch__active=True,
        )
        .select_related("site__project__customer", "branch")
    )


def staff(u, role):
    return scope(u, Employee).filter(
        is_active=True,
        status="Employed",
        role__grants__contains=["rm.view", "rm." + role],
        branch__active=True,
    )


def materials(u):
    return references(u, Material).filter(
        active=True, unit__active=True, store__active=True, branch__active=True
    )


def lift_name(lift):
    return f"{lift.name} · {lift.manufacturer} {lift.model} · {lift.serial_number}"


def create(model, **values):
    obj = model(**values)
    obj.full_clean()
    obj.save()
    return obj


def snapshot(e, valuation):
    lift_record = e.lift
    return {
        "customer": lift_record.site.project.customer.name,
        "project": lift_record.site.project.name,
        "site": lift_record.site.name,
        "lift": lift_name(lift_record),
        "materials": valuation.materials,
        "repairs": valuation.repairs,
        "modernization": valuation.modernization,
    }


@transaction.atomic
def perform(u, pk, data):
    a = data.get("action")
    if not isinstance(a, str) or a not in FORMS:
        raise PermissionDenied()
    require(u, "rm.view")
    require(u, "rm." + ACCESS.get(a, a))
    d = parse(a, data)
    if a == "create":
        ensure(not pk, "Invalid target.")
        lift = get_object_or_404(
            lifts(u),
            pk=d.pop("lift"),
            site_id=d.pop("site"),
            site__project_id=d.pop("project"),
            site__project__customer_id=d.pop("customer"),
        )
        ensure(
            d["visit"] >= d["date"] and (d.get("repairs") or d.get("modernization")),
            "Check visit date and describe the required work.",
        )
        engineer = get_object_or_404(
            staff(u, "engineer"), pk=d.pop("engineer"), branch=lift.branch
        )
        ensure(
            lift.branch_id
            == lift.site.branch_id
            == lift.site.project.branch_id
            == lift.site.project.customer.branch_id,
            "Inconsistent branch.",
        )
        key = sha256(
            str((lift.pk, d["date"], d["problem"].casefold())).encode()
        ).hexdigest()
        e = create(
            Enquiry,
            actor=u,
            engineer=engineer,
            department=engineer.department,
            code=allocate("rm-enquiries"),
            fingerprint=key,
            lift=lift,
            **d,
        )
        Assignment.objects.create(
            enquiry=e, actor=u, engineer=engineer, reason="Initial assignment"
        )
    else:
        e = get_object_or_404(visible(u).select_for_update(), pk=pk)
        ensure(
            d.pop("version") == e.version,
            "This record changed. Reopen it before saving.",
        )
        job = getattr(e, "job", None)
        quote = e.quote_set.last()
        if a != "attach":
            ensure(e.status != "Lost", "Lost enquiry is closed.")
            ensure(
                bool(job)
                == (
                    a
                    in [
                        "material",
                        "payment",
                        "progress",
                        "safety",
                        "prepare",
                        "correct_type",
                    ]
                ),
                "Invalid job stage.",
            )
        if quote and quote.status == "Accepted" and not job:
            ensure(a in ("job", "attach"), "Accepted scope is frozen.")
        for name in ("engineer", "manager", "inspector", "owner"):
            if name in d:
                role = "engineer" if name == "owner" else name
                d[name] = get_object_or_404(
                    staff(u, role),
                    pk=d[name],
                    branch=e.lift.branch,
                    department=e.department,
                )
        base = {"enquiry": e, "actor": u}
        if a == "correct_type":
            ensure(
                job.work_type not in settings.RM_WORK_TYPES,
                "Work type is already valid.",
            )
            record(u, "rm.previous_type", e.pk, work_type=job.work_type)
            job.work_type = d["work_type"]
            job.save(update_fields=["work_type"])
        elif a == "assign":
            ensure(
                d["engineer"] != e.engineer and d["visit"] >= e.date,
                "Choose a different engineer and valid date.",
            )
            create(
                Assignment,
                previous=e.engineer,
                engineer=d["engineer"],
                reason=d["reason"],
                **base,
            )
            e.engineer = d["engineer"]
            e.visit = d["visit"]
        elif a == "respond":
            ensure(d["status"] != "Lost" or d.get("reason"), "Provide a loss reason.")
            e.status = d["status"]
        elif a in ["inspect", "evaluate"]:
            if quote and quote.status in ["Draft", "Submitted"]:
                quote.status = "Superseded"
                quote.save()
            if a == "inspect":
                ensure(
                    e.date <= d["actual"] <= today() and d["scheduled"] >= e.date,
                    "Check inspection dates.",
                )
                create(Inspection, **base, **d)
                e.status = "In Process"
            else:
                inspection = e.inspection_set.last()
                ensure(
                    inspection and (d.get("repairs") or d.get("modernization")),
                    "Record an inspection and specify work.",
                )
                create(
                    Evaluation,
                    inspection=inspection,
                    revision=e.evaluation_set.count() + 1,
                    **base,
                    **d,
                )
        elif a == "quote":
            evaluation = e.evaluation_set.last()
            ensure(
                evaluation and evaluation.inspection == e.inspection_set.last(),
                "Evaluate the latest inspection first.",
            )
            ensure(
                evaluation.inspection.actual <= d["date"] <= d["validity"]
                and d["amount"] > 0
                and d["quantity"] > 0,
                "Check dates, amount and quantity.",
            )
            if quote and quote.status in ["Draft", "Submitted"]:
                quote.status = "Superseded"
                quote.save()
            create(
                Quote,
                code=allocate("rm-quotes"),
                revision=e.quote_set.count() + 1,
                evaluation=evaluation,
                snapshot=snapshot(e, evaluation),
                **base,
                **d,
            )
        elif a in ["submit", "accept", "reject", "job"]:
            ensure(
                quote
                and quote.pk == d.pop("target")
                and quote.evaluation == e.evaluation_set.last(),
                "Current quotation and evaluation required.",
            )
            if a == "job":
                ensure(
                    quote.status == "Accepted"
                    and quote.decision <= d["start"] <= d["expected"],
                    "Confirmation and valid work dates required.",
                )
                job = create(
                    Job,
                    quote=quote,
                    code=allocate("rm-jobs"),
                    amount=quote.amount,
                    **base,
                    **d,
                )
                for destination in ["Production", "Procurement"]:
                    Outbox.objects.create(job=job, actor=u, destination=destination)
                e.status = "Order Done"
            else:
                if a == "submit":
                    ensure(quote.status == "Draft", "Only drafts may be submitted.")
                    quote.status = "Submitted"
                else:
                    ensure(
                        quote.status == "Submitted"
                        and quote.date <= d["decision"] <= today(),
                        "Invalid customer decision.",
                    )
                    ensure(
                        a == "reject" or max(today(), d["decision"]) <= quote.validity,
                        "Quotation expired. Prepare a new revision.",
                    )
                    quote.status = "Accepted" if a == "accept" else "Rejected"
                    quote.decision = d["decision"]
                    quote.reason = d.get("reason", "")
                quote.save()
        elif a == "material":
            material = get_object_or_404(
                materials(u),
                pk=d.pop("material"),
                branch=e.lift.branch,
                unit__branch=e.lift.branch,
                store__branch=e.lift.branch,
            )
            ensure(d["quantity"] > 0, "Enter a positive quantity.")
            create(
                Requirement,
                actor=u,
                job=job,
                material=material,
                unit=material.unit,
                **d,
            )
        elif a == "payment":
            ensure(
                job.quote.decision <= d["date"] <= today()
                and 0 < d["amount"] <= job.amount - job.verified,
                "Check date and amount.",
            )
            d["reference"] = d["reference"].upper()
            create(
                Payment,
                job=job,
                actor=u,
                proof=image(d.pop("file")),
                code=allocate("payments"),
                **d,
            )
        elif a == "progress":
            ensure(
                d["status"] != "Blocked" or d.get("blocking_reason"),
                "Describe the blocker.",
            )
            ensure(
                not d.get("blocking_reason") or d["status"] == "Blocked",
                "Choose Blocked to record a blocker.",
            )
            ensure(
                not d.get("actual") or job.start <= d["actual"] <= today(),
                "Invalid actual date.",
            )
            create(Progress, job=job, actor=u, **d)
        elif a == "safety":
            ensure(job.start <= d["date"] <= today(), "Invalid inspection date.")
            create(Safety, job=job, actor=u, **d)
        elif a == "prepare":
            safety = job.safety_set.last()
            ensure(
                safety
                and job.start <= d["completion"] <= today()
                and d["proposed"] >= max(safety.date, d["completion"]),
                "Record testing and safety findings and check completion and handover dates.",
            )
            create(Handover, safety=safety, job=job, actor=u, **d)
            job.completion = d["completion"]
            job.status = "Handover pending"
            job.save()
        elif a == "attach":
            section = d.pop("section")
            target = d.pop("target")
            if section == "enquiry":
                ensure(target == e.pk, "Invalid enquiry.")
            else:
                model = CHILDREN[section]
                lookup = (
                    {"job__enquiry": e}
                    if model in [Requirement, Safety, Handover, Progress]
                    else {"enquiry": e}
                )
                get_object_or_404(model, pk=target, **lookup)
            create(
                Evidence,
                **base,
                section=section,
                record_id=target,
                content=image(d.pop("file")),
                **d,
            )
    e.version += 1
    e.save()
    record(
        u,
        "rm." + a,
        e.pk,
        version=e.version,
        inputs={
            k: str(v) for k, v in data.items() if k in FORMS[a].split() and k != "file"
        },
    )
    return e
