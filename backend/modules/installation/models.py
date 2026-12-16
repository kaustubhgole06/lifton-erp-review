from django.db import models as m

from modules.employees.masters import (
    Branch,
    Contractor,
    Lift,
    Material,
    Unit,
    ref,
    text,
)
from modules.employees.models import Department, Employee
from modules.sales.models import Order, money


def day(optional=False):
    return m.DateField(null=optional, blank=optional)


class Definition(m.Model):
    sequence = m.PositiveSmallIntegerField(primary_key=True)
    name = text()

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(sequence__range=(1, 5)),
                name="installation_definition_range",
            )
        ]


class Logged(m.Model):
    actor = ref(Employee)
    created = m.DateTimeField(auto_now_add=True)
    remarks = text(1500, True)

    class Meta:
        abstract = True


class Job(Logged):
    code = text()
    order = ref(Order)
    department = ref(Department)
    branch = ref(Branch)
    lift = ref(Lift)
    engineer = ref(Employee)
    manager = ref(Employee)
    start = day()
    expected = day()
    completion = day(True)
    status = m.CharField(max_length=100, default="Pending release")
    version = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["order", "lift"], name="installation_pair"),
            m.UniqueConstraint(fields=["code"], name="installation_reference"),
        ]


class Entry(Logged):
    job = m.ForeignKey(Job, on_delete=m.PROTECT)

    class Meta:
        abstract = True


class Activity(m.Model):
    job = m.ForeignKey(Job, on_delete=m.PROTECT)
    sequence = m.PositiveSmallIntegerField()
    name = text()

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(sequence__range=(1, 5)), name="installation_stage_range"
            ),
            m.UniqueConstraint(
                fields=["job", "sequence"], name="installation_stage_unique"
            ),
        ]


class Drawing(Entry):
    code = m.CharField(max_length=60, unique=True)
    revision = m.PositiveIntegerField()
    prepared = day()
    description = text(1500)
    submitted = day(True)
    reviewer = ref(Employee, True)
    approved_by = ref(Employee, True)
    approved = day(True)
    rejection = text(500, True)
    confirmation = text(500, True)
    status = m.CharField(max_length=50, default="Draft")

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["job", "revision"], name="installation_drawing_revision"
            )
        ]


class Assignment(Entry):
    contractor = ref(Contractor)
    assigned = day()
    work = text(1500)
    agreed = m.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    expected = day()
    reason = text(500, True)
    status = m.CharField(max_length=50, default="Assigned")


class Progress(Entry):
    activity = ref(Activity)
    employee = ref(Employee, True)
    assignment = ref(Assignment, True)
    planned = day()
    expected = day()
    actual = day(True)
    finished = day(True)
    percent = m.PositiveSmallIntegerField()
    status = m.CharField(
        max_length=30, choices=[(v, v) for v in ["Planned", "Pending", "Blocked"]]
    )
    completed_work = text(1000, True)
    pending_work = text(1000, True)
    blocking_reason = text(500, True)
    approval = m.CharField(max_length=80, default="Pending OD-01")

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(percent__lte=100), name="installation_percent"
            )
        ]


class Bill(Entry):
    code = m.CharField(max_length=60, unique=True)
    assignment = ref(Assignment)
    activity = ref(Activity)
    invoice = m.CharField(max_length=100)
    date = day()
    amount = money()
    work = text(1500)
    status = m.CharField(max_length=80, default="Pending installation verification")

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["assignment", "invoice"], name="installation_invoice"
            ),
            m.CheckConstraint(condition=m.Q(amount__gt=0), name="installation_claim"),
        ]


class Decision(Logged):
    bill = m.ForeignKey(Bill, on_delete=m.PROTECT)
    level = text()
    decision = text()
    rejection = text(1000, True)


class Request(Entry):
    code = m.CharField(max_length=60, unique=True)
    material = ref(Material)
    unit = ref(Unit)
    quantity = m.DecimalField(max_digits=14, decimal_places=3)
    required = day()
    dispatch_reference = text(100, True)
    receipt = m.CharField(max_length=80, default="Unconfirmed")
    status = m.CharField(max_length=80, default="Pending dispatch")

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["job", "material", "required"],
                name="installation_request_unique",
            )
        ]


class Discrepancy(Entry):
    request = ref(Request)
    details = text(1500)


class Inspection(Entry):
    date = day()
    inspector = ref(Employee)
    testing = text(1500)
    findings = text(1500)
    defects = text(1000, True)
    corrections = text(1000, True)
    result = text(200)
    retest_of = ref("self", True)
    approval = m.CharField(max_length=100, default="Unverified")


class Handover(Entry):
    drawing = ref(Drawing)
    inspection = ref(Inspection)
    proposed = day()
    pending_defects = text(1000, True)
    acknowledgement = text(1000, True)
    demonstration = text(500, True)
    checklist = m.JSONField()
    approval = m.CharField(max_length=80, default="Blocked pending approvals")


class Document(Entry):
    section = text(40)
    target = m.PositiveBigIntegerField()
    kind = text(10)
    content = m.BinaryField()
    digest = text(64)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["job", "section", "target", "digest"],
                name="installation_file_unique",
            )
        ]
