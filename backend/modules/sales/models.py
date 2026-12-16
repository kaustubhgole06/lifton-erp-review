"""Sales lifecycle, BRD 5 and 11. Pending orders never imply payment approval."""

from django.db import models as m

from modules.employees.masters import LiftType, Site, phone, ref, text
from modules.employees.models import Employee

STATES = ["Order Done", "In Process", "Lost", "Not as per Our Requirements"]


def money():
    return m.DecimalField(max_digits=15, decimal_places=2, default=0)


class Enquiry(m.Model):
    code = m.CharField(unique=True, max_length=50)
    date = m.DateField()
    site = ref(Site)
    owner = ref(Employee)
    contact = text()
    phone = phone()
    alternate = text(120, True)
    email = m.EmailField()
    address = text(500)
    remarks = text(1000, True)
    fingerprint = m.CharField(unique=True, max_length=64)
    status = m.CharField(max_length=40, choices=[(s, s) for s in STATES], blank=True)
    percent = m.PositiveSmallIntegerField(default=0)
    version = m.PositiveIntegerField(default=0)
    created = m.DateTimeField(auto_now_add=True)
    updated = m.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            m.CheckConstraint(condition=m.Q(percent__lte=100), name="sales_percent")
        ]


class Line(m.Model):
    enquiry = m.ForeignKey(Enquiry, on_delete=m.PROTECT, related_name="lines")
    lift_type = ref(LiftType)
    quantity = m.PositiveIntegerField()
    specification = text(500)

    class Meta:
        constraints = [
            m.CheckConstraint(condition=m.Q(quantity__gt=0), name="sales_qty")
        ]


class Child(m.Model):
    enquiry = m.ForeignKey(Enquiry, on_delete=m.PROTECT)
    actor = ref(Employee)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Assignment(Child):
    previous = ref(Employee, True)
    owner = ref(Employee)
    reason = text(500, True)


class ResponseLog(Child):
    status = text(40)
    percent = m.PositiveSmallIntegerField()
    remarks = text(1000, True)
    reason = text(500, True)
    follow_up = m.DateTimeField(null=True)


class Follow(Child):
    employee = ref(Employee)
    scheduled = m.DateTimeField()
    method = text(80)
    remarks = text(1000, True)
    response = text(1000, True)
    completed = m.DateTimeField(null=True)
    next_date = m.DateTimeField(null=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["enquiry", "employee", "scheduled"], name="sales_follow_once"
            )
        ]


class Inspection(Child):
    employee = ref(Employee)
    scheduled = m.DateField()
    actual = m.DateField(null=True)
    findings = text(2000, True)
    requirements = text(2000, True)
    remarks = text(1000, True)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["enquiry", "employee", "scheduled"], name="sales_inspect_once"
            )
        ]


class Quote(Child):
    code = m.CharField(max_length=50, unique=True)
    revision = m.PositiveIntegerField()
    date = m.DateField()
    validity = m.DateField()
    amount = money()
    terms = text(2000)
    remarks = text(1000, True)
    snapshot = m.JSONField()
    status = text(30)
    decision = m.DateField(null=True)
    reason = text(500, True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["enquiry", "revision"], name="sales_revision"),
            m.CheckConstraint(condition=m.Q(amount__gt=0), name="sales_quote_positive"),
        ]


class Order(Child):
    enquiry = m.OneToOneField(Enquiry, on_delete=m.PROTECT, related_name="sale")
    quote = m.OneToOneField(Quote, on_delete=m.PROTECT)
    code = m.CharField(max_length=50, unique=True)
    job = m.CharField(max_length=50, unique=True)
    employee = ref(Employee)
    date = m.DateField()
    expected = m.DateField()
    due = m.DateField()
    advance = money()
    amount = money()
    verified = money()
    status = m.CharField(max_length=60, default="Pending Accounts verification")

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(
                    amount__gt=0,
                    verified__gte=0,
                    verified__lte=m.F("amount"),
                    advance__gte=0,
                    advance__lte=m.F("amount"),
                ),
                name="sales_balance",
            )
        ]


class Payment(m.Model):
    order = ref(Order)
    actor = ref(Employee)
    code = m.CharField(max_length=50, unique=True)
    reference = m.CharField(max_length=100, unique=True)
    amount = money()
    date = m.DateField()
    mode = text(80)
    category = text(80)
    remarks = text(500, True)
    status = m.CharField(max_length=30, default="Pending")
    created = m.DateTimeField(auto_now_add=True)
    proof = m.BinaryField()


class Evidence(Child):
    inspection = ref(Inspection, True)
    quote = ref(Quote, True)
    order = ref(Order, True)
    content = m.BinaryField()


class Notice(Child):
    recipient = ref(Employee)
    message = text(250)
    follow = m.OneToOneField(Follow, on_delete=m.PROTECT, null=True)
    seen = m.BooleanField(default=False)
