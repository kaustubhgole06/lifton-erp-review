from django.conf import settings
from rest_framework.exceptions import NotFound, PermissionDenied

from modules.employees.api import record
from modules.employees.catalog import label
from modules.modernization.models import Payment as Repair
from modules.sales.exports import download
from modules.sales.models import Payment as Sales

from .common import check, history, item, log, read, require_action
from .models import AgreementReceipt, Receipt, Verification

FORMS = {"Record checks": "check_reference check_proof remarks"}
VIEWS = [
    "Payment requests",
    "Awaiting checks",
    "Discrepancy",
    "Checked · approval held",
    "New Sales Order",
    "R&M",
    "AMC",
] + (["AMC Renewal", "Third-party AMC"] if settings.FINAL_REVIEW else [])


def buttons(u):
    return []


def options(u):
    return {
        k: [{"id": v, "name": v} for v in ["Matched", "Mismatch"]]
        for k in ["check_reference", "check_proof"]
    }


def sources(u):
    if settings.FINAL_REVIEW:
        agreements = AgreementReceipt.objects.select_related(
            "actor", "agreement__lift__site__project__customer"
        )
        if not u.role.global_scope or u.role.own_branch:
            agreements = agreements.filter(agreement__branch_id=u.branch_id)
        yield agreements.filter(agreement__previous__isnull=False), "AMC Renewal"
        yield agreements.filter(agreement__previous__isnull=True), "Third-party AMC"
    for model, path, key in [
        (Sales, "order__enquiry__site", "New Sales Order"),
        (Repair, "job__enquiry__lift__site", "R&M"),
        (Receipt, "contract__case__lift__site", "AMC"),
    ]:
        qs = model.objects.select_related("actor", path + "__project__customer")
        if not u.role.global_scope or u.role.own_branch:
            if not u.branch_id:
                continue
            qs = qs.filter(**{path + "__branch_id": u.branch_id})
        yield qs, key


def resolve(u, code, lock=False):
    for qs, _key in sources(u):
        if lock:
            qs = qs.select_for_update(of=("self",))
        x = qs.filter(code=code).first()
        if x:
            return x
    raise NotFound()


def download_proof(u, code):
    require_action(u, "accounts.proof")
    x = resolve(u, code)
    record(u, "accounts.proof", code)
    return download(bytes(x.proof), "jpg", "payment-proof")


def run(u, a, d):
    require_action(u, "accounts.check")
    require_action(u, "accounts.proof")
    x = resolve(u, read(d, "id"), True)
    if x.actor_id == u.pk:
        raise PermissionDenied()
    check(
        x.status == "Pending" and not Verification.objects.filter(code=x.code).exists(),
        "request",
        "Already reviewed.",
    )
    ref = read(d, "check_reference")
    proof = read(d, "check_proof")
    check(
        {ref, proof} <= {"Matched", "Mismatch"},
        "review",
        "Choose the outcome of both checks.",
    )
    note = read(d, "remarks")
    state = "Checked · approval held" if ref == proof == "Matched" else "Discrepancy"
    Verification.objects.create(
        code=x.code,
        actor=u,
        status=state,
        reference_result=ref,
        proof_result=proof,
        remarks=note,
    )
    log(u, "accounts", x.code, state, note, x.actor)
    return x.code


def rows(u):
    reviews = {x.code: x for x in Verification.objects.select_related("actor")}
    for qs, key in sources(u):
        for x in qs.defer("proof").order_by("-pk"):
            if isinstance(x, AgreementReceipt):
                parent = x.agreement
                site = parent.lift.site
            elif key == "AMC":
                parent = x.contract
                site = parent.case.lift.site
            elif key == "R&M":
                parent = x.job
                site = parent.enquiry.lift.site
            else:
                parent = x.order
                site = parent.enquiry.site
            review = reviews.get(x.code)
            status = (
                review.status
                if review
                else "Awaiting checks"
                if x.status == "Pending"
                else x.status
            )
            permitted = "accounts.proof" in u.role.grants
            can = (
                permitted
                and "accounts.check" in u.role.grants
                and x.actor_id != u.pk
                and status == "Awaiting checks"
            )
            details = {
                "Project": site.project.name,
                "Department": x.actor.department.name,
                "Site": site.name,
                "Mode": x.mode,
                "Submitted by": label(x.actor),
                "Payment status": x.status,
            }
            if review:
                details.update(
                    {
                        "Proof check": review.proof_result,
                        "Reference check": review.reference_result,
                        "Checked by": label(review.actor),
                        "Checked at": review.created,
                        "Remarks": review.remarks,
                    }
                )
            yield item(
                x.code,
                1,
                {
                    "Request": x.code,
                    "Category": key,
                    "Source": parent.code,
                    "Customer": site.project.customer.name,
                    "Date": x.date,
                    "Reference": x.reference,
                    "Amount": str(x.amount),
                    "Status": status,
                },
                ["Record checks"] if can else [],
                details,
                {"History": history("accounts", x.code)},
                ["Payment requests", status, key],
                x.code if permitted else None,
            )
