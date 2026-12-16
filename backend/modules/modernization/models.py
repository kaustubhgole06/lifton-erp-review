"""BRD §6. Separate R&M records with shared master references."""

from django.db import models as m

from modules.employees.masters import Lift, Material, Unit, ref, text
from modules.employees.models import Department, Employee
from modules.sales.models import money

PROGRESS_STATES = ["Planning", "Planned", "Blocked"]
CATEGORIES = ["Advance", "Material", "Work Completion", "Final"]
MILESTONES = [
    "MIP — Material In Process",
    "WIP — Work In Progress",
    "MD — Material Dispatch",
    "Handover",
]


class Logged(m.Model):
    actor = ref(Employee)
    created = m.DateTimeField(auto_now_add=True)
    remarks = text(1000, True)

    class Meta:
        abstract = True


class Enquiry(Logged):
    code = m.CharField(max_length=50, unique=True)
    fingerprint = m.CharField(max_length=64, unique=True)
    lift = ref(Lift)
    department = ref(Department)
    engineer = ref(Employee)
    date = m.DateField()
    visit = m.DateField()
    lift_number = text()
    age_years = m.PositiveSmallIntegerField()
    condition = text(1000)
    problem = text(1500)
    repairs = text(1500, True)
    modernization = text(1500, True)
    contact = text(300)
    status = m.CharField(max_length=40, default="New")
    version = m.PositiveIntegerField(default=0)
    updated = m.DateTimeField(auto_now=True)


class Related(Logged):
    enquiry = m.ForeignKey(Enquiry, on_delete=m.PROTECT)

    class Meta:
        abstract = True


class Assignment(Related):
    previous = ref(Employee, True)
    engineer = ref(Employee)
    reason = text(500)


class Inspection(Related):
    engineer = ref(Employee)
    scheduled = m.DateField()
    actual = m.DateField()
    condition = text(1000)
    faults = text(1500)
    findings = text(1500)


class Evaluation(Related):
    inspection = ref(Inspection)
    revision = m.PositiveIntegerField()
    repairs = text(1500, True)
    modernization = text(1500, True)
    materials = text(1500)
    recommendations = text(1500)
    status = m.CharField(max_length=30, default="Recorded")

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["enquiry", "revision"], name="rm_evaluation_revision"
            )
        ]


class Quote(Related):
    evaluation = ref(Evaluation)
    code = m.CharField(max_length=50, unique=True)
    revision = m.PositiveIntegerField()
    work = text(1500)
    quantity = m.DecimalField(max_digits=12, decimal_places=3)
    unit = text(60)
    amount = money()
    date = m.DateField()
    validity = m.DateField()
    terms = text(2000)
    snapshot = m.JSONField()
    status = m.CharField(max_length=30, default="Draft")
    decision = m.DateField(null=True, blank=True)
    reason = text(500, True)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["enquiry", "revision"], name="rm_quote_revision"
            ),
            m.CheckConstraint(
                condition=m.Q(amount__gt=0, quantity__gt=0), name="rm_positive_quote"
            ),
        ]


class Job(Logged):
    enquiry = m.OneToOneField(Enquiry, on_delete=m.PROTECT)
    quote = m.OneToOneField(Quote, on_delete=m.PROTECT)
    code = m.CharField(max_length=50, unique=True)
    work_type = text()
    description = text(1500)
    materials = text(1500)
    terms = text(1500)
    amount = money()
    verified = money()
    engineer = ref(Employee)
    manager = ref(Employee)
    start = m.DateField()
    expected = m.DateField()
    completion = m.DateField(null=True, blank=True)
    status = m.CharField(max_length=60, default="Awaiting release")

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(
                    amount__gt=0, verified__gte=0, verified__lte=m.F("amount")
                ),
                name="rm_valid_balance",
            )
        ]


class JobItem(Logged):
    job = m.ForeignKey(Job, on_delete=m.PROTECT)

    class Meta:
        abstract = True


class Requirement(JobItem):
    material = ref(Material)
    unit = ref(Unit)
    quantity = m.DecimalField(max_digits=14, decimal_places=3)
    required_date = m.DateField()
    status = m.CharField(max_length=60, default="Pending dispatch review")

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["job", "material", "required_date"], name="rm_unique_request"
            ),
            m.CheckConstraint(
                condition=m.Q(quantity__gt=0), name="rm_positive_quantity"
            ),
        ]


class Payment(JobItem):
    code = m.CharField(max_length=50, unique=True)
    category = m.CharField(max_length=30, choices=[(x, x) for x in CATEGORIES])
    date = m.DateField()
    amount = money()
    mode = text()
    reference = m.CharField(max_length=100, unique=True)
    proof = m.BinaryField()
    status = m.CharField(max_length=30, default="Pending")

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(amount__gt=0, category__in=CATEGORIES),
                name="rm_valid_payment",
            )
        ]


class Progress(JobItem):
    milestone = m.CharField(max_length=80, choices=[(x, x) for x in MILESTONES])
    owner = ref(Employee)
    planned = m.DateField()
    actual = m.DateField(null=True, blank=True)
    percent = m.PositiveSmallIntegerField()
    status = text(80)
    blocking_reason = text(1000, True)

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(percent__lte=100, milestone__in=MILESTONES),
                name="rm_valid_progress",
            )
        ]


class Safety(JobItem):
    inspector = ref(Employee)
    date = m.DateField()
    testing = text(2000)
    findings = text(2000)
    defects = text(1000, True)
    corrections = text(1000, True)
    pending = text(1000, True)
    result = text(200)


class Handover(JobItem):
    safety = ref(Safety)
    completion = m.DateField()
    pending = text(1000, True)
    customer_remarks = text(1000, True)
    acknowledgement = text(1000, True)
    proposed = m.DateField()
    approval = m.CharField(max_length=80, default="Blocked — approval policy pending")


class Evidence(Related):
    section = text(30)
    record_id = m.PositiveBigIntegerField()
    content = m.BinaryField()


class Outbox(JobItem):
    destination = text(30)
    status = m.CharField(max_length=60, default="Held pending Operations integration")
