"""Transactional in-app routing for source modules. No provider calls."""

from django.conf import settings
from django.db.models.signals import post_save

from modules.installation import models as installation
from modules.modernization import models as repair
from modules.sales import models as sales

from . import models as core
from .common import notify, staff


def queue(branch, permission):
    return staff().filter(
        branch_id=branch, role__grants__contains=[permission, "inbox.view"]
    )


def routed(sender, instance, created, raw, **kwargs):
    if raw or not settings.FINAL_REVIEW:
        return
    x = instance
    if not created and sender not in (sales.Quote, installation.Drawing):
        return
    if sender == sales.Quote:
        notify(x.actor, "sales", x.code, "Quotation " + x.status, [x.enquiry.owner])
    elif sender == sales.Order:
        notify(x.actor, "sales", x.code, "Order created", [x.enquiry.owner, x.employee])
    elif sender in (core.Receipt, core.AgreementReceipt, repair.Payment, sales.Payment):
        if sender == core.Receipt:
            branch = x.contract.case.branch_id
        elif sender == core.AgreementReceipt:
            branch = x.agreement.branch_id
        elif sender == repair.Payment:
            branch = x.job.enquiry.lift.branch_id
        else:
            branch = x.order.enquiry.site.branch_id
        notify(
            x.actor,
            "accounts",
            x.code,
            "Evidence submitted",
            queue(branch, "accounts.check"),
        )
    elif sender == repair.Job:
        notify(
            x.actor,
            "operations",
            x.code,
            "Job planning requested",
            queue(x.enquiry.lift.branch_id, "operations.check"),
        )
    elif sender in (repair.Requirement, installation.Request, core.Supply):
        if sender == repair.Requirement:
            branch = x.job.enquiry.lift.branch_id
            code = f"{x.job.code}-REQ-{x.pk}"
        else:
            branch = x.visit.branch_id if sender == core.Supply else x.job.branch_id
            code = x.code
        notify(
            x.actor,
            "operations",
            code,
            "Material requested",
            queue(branch, "operations.check"),
        )
    else:
        job = x.bill.job if sender == installation.Decision else x.job
        recipients = [job.manager, job.engineer]
        if sender == installation.Drawing and x.reviewer_id:
            recipients.append(x.reviewer)
        if sender == installation.Decision:
            recipients.append(x.bill.actor)
        event = (
            sender.__name__
            + " · "
            + str(getattr(x, "status", getattr(x, "decision", "Recorded")))
        )
        notify(
            x.actor,
            "installation" if sender != repair.Handover else "repair",
            getattr(x, "code", job.code),
            event,
            recipients,
        )


def connect():
    for model in (
        sales.Quote,
        sales.Order,
        sales.Payment,
        repair.Job,
        repair.Payment,
        repair.Requirement,
        repair.Handover,
        installation.Progress,
        installation.Drawing,
        installation.Bill,
        installation.Decision,
        installation.Request,
        installation.Discrepancy,
        installation.Handover,
        core.Supply,
        core.Receipt,
        core.AgreementReceipt,
    ):
        post_save.connect(
            routed, sender=model, dispatch_uid="inbox." + model._meta.label
        )
