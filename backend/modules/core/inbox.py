from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.timezone import now

from modules.employees.api import record
from modules.sales.models import Notice
from modules.sales.services import today

from .common import check, item, read
from .models import DueNotice, Notification, Reminder, Visit

VIEWS = ["Messages", "Unread", "Read", "Upcoming", "Service due", "Payment reminders"]
FORMS = {"Mark read": ""}


def buttons(u):
    return []


def options(u):
    return {}


def run(u, a, d):
    n = get_object_or_404(
        Notification.objects.select_for_update(), pk=read(d, "id", "id"), recipient=u
    )
    check(not n.opened, "message", "Already read.")
    n.opened = now()
    n.save()
    record(u, "inbox.read", n.reference)
    return n.reference


def rows(u):
    for n in Notification.objects.filter(recipient=u).order_by("-pk"):
        status = "Read" if n.opened else "Unread"
        yield item(
            n.pk,
            1,
            {
                "When": n.created,
                "Reference": n.reference,
                "Message": n.message,
                "Status": status,
            },
            [] if n.opened else ["Mark read"],
            {
                "Channel": "In-app",
                "Read at": n.opened,
                "Template": n.template or "Earlier notice",
                "Event": n.event,
                "Recipient": u.username,
                "Delivery": "Stored in app",
            },
            tags=["Messages", status],
        )
    for x in Notice.objects.filter(recipient=u).order_by("-pk"):
        yield item(
            x.pk,
            0,
            {
                "When": x.created,
                "Reference": x.enquiry.code,
                "Message": x.message,
                "Status": "Sales notice",
            },
            tags=["Messages"],
        )
    if "field.view" in u.role.grants:
        for visit in Visit.objects.filter(
            Q(technician=u) | Q(team=u) | Q(supervisor=u),
            date__lte=today(),
            departure=None,
            branch_id=u.branch_id,
        ).distinct():
            yield item(
                visit.pk,
                0,
                {
                    "When": visit.date,
                    "Reference": visit.code,
                    "Message": visit.service + " · " + visit.status,
                    "Status": "Overdue" if visit.date < today() else "Today",
                },
                tags=["Service due"],
            )
    if "amc.view" in u.role.grants:
        from .amc import reminder_row

        for n in DueNotice.objects.filter(owner=u):
            yield item(
                n.pk,
                0,
                reminder_row(n),
                extra={"Remarks": n.remarks},
                tags=["Payment reminders"],
            )
        for r in Reminder.objects.filter(contract__case__owner=u).order_by("due"):
            yield item(
                r.pk,
                0,
                {
                    "When": r.due,
                    "Reference": r.contract.code,
                    "Message": f"Expiry reminder · {r.days} days",
                    "Status": "Due" if r.due <= today() else "Upcoming",
                },
                tags=["Messages"] if r.due <= today() else ["Upcoming"],
            )
