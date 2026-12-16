from django.db import models as m

from modules.employees.masters import AmcType, Branch, Frequency, Lift, ref, text
from modules.employees.models import Department, Employee
from modules.installation.models import Job
from modules.sales.models import money


class Case(m.Model):
    code = m.CharField(max_length=60, unique=True)
    lift = ref(Lift)
    installation = ref(Job, True)
    department = ref(Department)
    branch = ref(Branch)
    owner = ref(Employee)
    actor = ref(Employee)
    date = m.DateField()
    requirements = text(1500)
    status = m.CharField(max_length=60, default="Quotation pending")
    version = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["lift", "date", "requirements"], name="core_enquiry_key"
            )
        ]


class Quote(m.Model):
    case = m.ForeignKey(Case, on_delete=m.PROTECT)
    code = m.CharField(max_length=60, unique=True)
    actor = ref(Employee)
    kind = ref(AmcType)
    frequency = ref(Frequency)
    date = m.DateField()
    validity = m.DateField()
    amount = money()
    terms = text(1500)
    status = m.CharField(max_length=40, default="Submitted")
    decision = m.DateField(blank=True, null=True)
    reason = text(500, True)


class Contract(m.Model):
    case = m.OneToOneField(Case, on_delete=m.PROTECT)
    quote = m.OneToOneField(Quote, on_delete=m.PROTECT)
    code = m.CharField(max_length=60, unique=True)
    actor = ref(Employee)
    start = m.DateField()
    end = m.DateField()
    submitted = m.BooleanField(default=False)
    signed = m.BooleanField(default=False)
    approval = m.CharField(max_length=60, default="Pending authorization")
    remarks = text(1000, True)


class Reminder(m.Model):
    contract = m.ForeignKey(Contract, on_delete=m.PROTECT)
    due = m.DateField()
    days = m.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["contract", "days"], name="amc_due_key")
        ]


class Change(m.Model):
    area = text(30)
    code = text(60)
    action = text(100)
    actor = ref(Employee)
    at = m.DateTimeField(auto_now_add=True)
    summary = text(2000, True)
    recipient = ref(Employee, True)


class Receipt(m.Model):
    contract = m.ForeignKey(Contract, on_delete=m.PROTECT)
    code = m.CharField(max_length=60, unique=True)
    reference = m.CharField(max_length=100, unique=True)
    amount = money()
    date = m.DateField()
    mode = text(80)
    proof = m.BinaryField()
    actor = ref(Employee)
    status = m.CharField(max_length=60, default="Pending")


class Verification(m.Model):
    code = m.CharField(max_length=60, unique=True)
    actor = ref(Employee)
    created = m.DateTimeField(auto_now_add=True)
    status = text(60)
    remarks = text(1000)
    reference_result = text()
    proof_result = text()


class Balance(m.Model):
    employee = ref(Employee)
    kind = text(40)
    available = m.DecimalField(max_digits=8, decimal_places=2)
    policy = text(1000)
    version = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["employee", "kind"], name="hr_employee_type"),
            m.CheckConstraint(condition=m.Q(available__gte=0), name="hr_nonnegative"),
        ]


class Leave(m.Model):
    code = m.CharField(max_length=60, unique=True)
    employee = ref(Employee)
    manager = ref(Employee)
    kind = text(40)
    start = m.DateField()
    end = m.DateField()
    days = m.DecimalField(max_digits=8, decimal_places=2)
    reason = text(1000)
    status = m.CharField(max_length=60, default="Manager review")
    deduction = m.DecimalField(max_digits=8, decimal_places=2, null=True)
    version = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(end__gte=m.F("start"), days__gt=0), name="hr_valid_dates"
            )
        ]


class MilestonePlan(m.Model):
    source = text()
    milestone = text()
    owner = ref(Employee)
    actor = ref(Employee)
    start = m.DateField()
    expected = m.DateField()
    reason = text(1000)
    created = m.DateTimeField(auto_now_add=True)
    revision = m.PositiveIntegerField()

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["source", "milestone", "revision"], name="plan_revision"
            )
        ]


class DueNotice(m.Model):
    contract = ref(Contract, True)
    agreement = ref("Agreement", True)
    owner = ref(Employee)
    actor = ref(Employee)
    date = m.DateField()
    amount = money()
    remarks = text(1000)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(contract__isnull=False, agreement=None)
                | m.Q(contract=None, agreement__isnull=False),
                name="one_notice_source",
            ),
            m.UniqueConstraint(fields=["contract", "date"], name="contract_notice_day"),
            m.UniqueConstraint(
                fields=["agreement", "date"], name="agreement_notice_day"
            ),
        ]


class Visit(m.Model):
    agreement = ref("Agreement", True)
    code = m.CharField(max_length=60, unique=True)
    lift = ref(Lift)
    branch = ref(Branch)
    contract = ref(Contract, True)
    supervisor = ref(Employee)
    technician = ref(Employee)
    date = m.DateField()
    slot = m.PositiveSmallIntegerField()
    scheduled = m.TimeField()
    service = text()
    priority = text()
    instructions = text(1000)
    team = m.ManyToManyField(Employee, related_name="+", blank=True)
    status = text()
    created = m.DateTimeField(auto_now_add=True)
    arrival = m.DateTimeField(null=True)
    departure = m.DateTimeField(null=True)
    findings = text(1000, True)
    work = text(1000, True)
    pending = text(1000, True)
    used = text(1000, True)
    customer_remarks = text(1000, True)
    acknowledgement = text(1000, True)
    next_visit = text(1000, True)
    photo = m.BinaryField(null=True)
    version = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["technician", "date", "slot"], name="field_slot"
            ),
            m.UniqueConstraint(
                fields=["technician", "date", "scheduled"], name="field_time"
            ),
            m.UniqueConstraint(
                fields=["lift", "date", "scheduled", "service"], name="field_unique"
            ),
            m.CheckConstraint(
                condition=m.Q(slot__range=(1, 4)), name="normal_visit_cap"
            ),
            m.UniqueConstraint(
                fields=["technician"],
                condition=m.Q(arrival__isnull=False, departure=None),
                name="single_active_visit",
            ),
        ]


class Agreement(m.Model):
    code = m.CharField(max_length=60, unique=True)
    previous = ref(Contract, True)
    lift = ref(Lift)
    branch = ref(Branch)
    department = ref(Department)
    owner = ref(Employee)
    actor = ref(Employee)
    frequency = ref(Frequency)
    amount = money()
    start = m.DateField()
    end = m.DateField()
    terms = text(1000)
    document = m.BinaryField()
    kind = text()
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["lift", "start", "end"], name="agreement_period")
        ]


class Supply(m.Model):
    code = m.CharField(max_length=60, unique=True)
    visit = ref(Visit)
    material = ref("employees.Material")
    quantity = m.DecimalField(max_digits=14, decimal_places=3)
    actor = ref(Employee)
    reason = text(1000)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["visit", "material"], name="visit_material")
        ]


class Availability(m.Model):
    dispatcher = ref(Employee, True)
    reference = m.CharField(max_length=120, unique=True)
    actor = ref(Employee)
    result = text()
    remarks = text(1000)
    vehicle = text(100, True)
    transporter = text(100, True)
    challan = text(100, True)
    receiver = text(100, True)
    planned = m.DateField(null=True)
    created = m.DateTimeField(auto_now_add=True)


class Notification(m.Model):
    recipient = ref(Employee)
    template = text(300, True)
    event = text()
    reference = text()
    message = text(1000)
    created = m.DateTimeField(auto_now_add=True)
    opened = m.DateTimeField(null=True)


class AgreementReceipt(m.Model):
    agreement = ref(Agreement)
    code = m.CharField(max_length=60, unique=True)
    reference = m.CharField(max_length=100, unique=True)
    amount = money()
    date = m.DateField()
    mode = text(80)
    proof = m.BinaryField()
    actor = ref(Employee)
    status = m.CharField(max_length=60, default="Pending")
