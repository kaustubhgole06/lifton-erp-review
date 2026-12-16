"""BRD 3, 4, 10.1, 14. Ownership is independent of role permissions."""

from django.core.validators import MaxValueValidator, RegexValidator
from django.db import models as m
from django.db import transaction
from django.utils.timezone import localdate
from rest_framework.exceptions import ValidationError


def text(size=150, optional=False):
    return m.CharField(max_length=size, blank=optional)


def ref(target, optional=False):
    return m.ForeignKey(
        target, null=optional, blank=optional, on_delete=m.PROTECT, related_name="+"
    )


def phone(optional=False):
    return m.CharField(
        max_length=24,
        blank=optional,
        validators=[
            RegexValidator(
                r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$", "Enter a valid phone number."
            )
        ],
    )


class Base(m.Model):
    code = m.CharField(max_length=50, unique=True)
    name = text()
    active = m.BooleanField(default=True)
    created = m.DateTimeField(auto_now_add=True)
    updated = m.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Branch(Base):
    address = text(500)
    contact = text()
    phone = phone()
    email = m.EmailField(blank=True)
    manager = ref("Employee", True)


class Designation(Base):
    department = ref("Department")
    description = text(500, True)


class Owned(Base):
    branch = ref(Branch)
    department = ref("Department")

    class Meta:
        abstract = True


class Customer(Owned):
    primary_contact = text()
    alternate_contact = text(150, True)
    alternate_phone = phone(True)
    phone = phone()
    email = m.EmailField()
    billing_address = text(500)
    correspondence_address = text(500)


class Project(Owned):
    customer = ref(Customer)
    assigned_employee = ref("Employee")
    status = text(60)


class Site(Owned):
    project = ref(Project)
    address = text(500)
    contact = text()
    phone = phone()
    email = m.EmailField(blank=True)
    assigned_employee = ref("Employee")


class LiftType(Owned):
    description = text(500, True)


class Lift(Owned):
    site = ref(Site)
    lift_type = ref(LiftType)
    manufacturer = text()
    model = text()
    serial_number = m.CharField(max_length=100, unique=True)
    installation_date = m.DateField(null=True, blank=True)
    warranty_end = m.DateField(null=True, blank=True)
    warranty_details = text(500, True)
    operational_status = text(60)


class Partner(Owned):
    contact = text()
    phone = phone()
    address = text(500)
    email = m.EmailField()

    class Meta:
        abstract = True


class Contractor(Partner):
    specialization = text()


class Supplier(Partner):
    material_categories = text(300)


class Unit(Owned):
    symbol = text(20)


class Store(Owned):
    location = text(250)


class Material(Owned):
    description = text(500, True)
    category = text()
    unit = ref(Unit)
    store = ref(Store)


class AmcType(Owned):
    description = text(500, True)


class Frequency(Owned):
    interval = m.PositiveIntegerField()
    period = m.CharField(
        max_length=10, choices=[(x, x) for x in ["Days", "Weeks", "Months", "Years"]]
    )


class ContractCategory(Owned):
    description = text(500, True)


class PaymentCategory(Owned):
    description = text(500, True)


class Status(Owned):
    module = text(80)
    description = text(500, True)


class Numbering(Base):
    prefix = m.CharField(max_length=15, validators=[RegexValidator("^[A-Z0-9-]+$")])
    width = m.PositiveSmallIntegerField(default=6, validators=[MaxValueValidator(12)])
    pattern = m.CharField(
        max_length=40,
        choices=[
            (v, v)
            for v in [
                "{prefix}-{n}",
                "{prefix}{n}",
                "{prefix}-{year}-{n}",
                "{year}/{prefix}/{n}",
            ]
        ],
    )
    counter = m.PositiveBigIntegerField(default=0, editable=False)


class Issued(m.Model):
    series = ref(Numbering)
    value = m.CharField(max_length=50, unique=True)


@transaction.atomic
def allocate(key):
    rule = Numbering.objects.select_for_update().filter(code=key, active=True).first()
    if not rule:
        raise ValidationError("Numbering unavailable for this record.")
    while True:
        rule.counter += 1
        value = rule.pattern.format(
            prefix=rule.prefix,
            n=str(rule.counter).zfill(rule.width),
            year=localdate().year,
        )
        if Issued.objects.get_or_create(value=value, defaults={"series": rule})[1]:
            rule.save(update_fields=["counter"])
            return value


class Attachment(m.Model):
    employee = ref("Employee", True)
    lift = ref(Lift, True)
    contractor = ref(Contractor, True)
    category = text(30)
    hint = text(4, True)
    content = m.BinaryField()
    created = m.DateTimeField(auto_now_add=True)
    uploader = ref("Employee")

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=(
                    m.Q(employee__isnull=False, lift=None, contractor=None)
                    | m.Q(employee=None, lift__isnull=False, contractor=None)
                    | m.Q(employee=None, lift=None, contractor__isnull=False)
                ),
                name="single_document_owner",
            )
        ]


CATALOG = {
    "branches": Branch,
    "designations": Designation,
    "customers": Customer,
    "projects": Project,
    "sites": Site,
    "lifts": Lift,
    "lift-types": LiftType,
    "contractors": Contractor,
    "suppliers": Supplier,
    "materials": Material,
    "units": Unit,
    "stores": Store,
    "amc-types": AmcType,
    "frequencies": Frequency,
    "contract-categories": ContractCategory,
    "payment-categories": PaymentCategory,
    "statuses": Status,
    "numbering": Numbering,
}
GRANTS = [
    f"{k}.{a}"
    for k in CATALOG
    for a in ["view", "edit", "create", "delete"]
    if k != "numbering" or a in ["view", "edit"]
] + ["documents.upload", "documents.download", "profiles.view", "profiles.edit"]
