from uuid import uuid4

from django.contrib.auth.models import AbstractUser
from django.db import models as m
from django.db.models.functions import Lower
from django.utils.crypto import salted_hmac

from modules.core import ACTIONS as CORE
from modules.installation import ACTIONS as INSTALL
from modules.modernization import ACTIONS as RM
from modules.sales import ACTIONS as SALES

from .masters import GRANTS, Branch, Designation, phone

ACTIONS = (
    [
        f"{resource}.{action}"
        for resource in ["employees", "departments", "roles"]
        for action in ["view", "create", "edit", "delete"]
    ]
    + ["employees.activate", "employees.assign", "audit.view"]
    + GRANTS
    + SALES
    + RM
    + INSTALL
    + CORE
)


class Department(m.Model):
    name = m.CharField(max_length=80, unique=True)
    branch = m.CharField(max_length=80)


class Role(m.Model):
    own_branch = m.BooleanField(default=False)
    name = m.CharField(max_length=80, unique=True)
    grants = m.JSONField(default=list)
    global_scope = m.BooleanField(default=False)
    locked = m.BooleanField(default=False)


def employee_id():
    return "EMP-" + uuid4().hex[:12].upper()


class Employee(AbstractUser):
    branch = m.ForeignKey(Branch, null=True, blank=True, on_delete=m.PROTECT)
    position = m.ForeignKey(Designation, null=True, blank=True, on_delete=m.PROTECT)
    mobile = phone(True)
    address = m.CharField(max_length=500, blank=True)
    birth_date = m.DateField(null=True, blank=True)
    joining_date = m.DateField(null=True, blank=True)
    username = m.CharField(max_length=40, unique=True, default=employee_id)
    email = m.EmailField(unique=True)
    department = m.ForeignKey(Department, on_delete=m.PROTECT)
    designation = m.CharField(max_length=100)
    manager = m.ForeignKey("self", on_delete=m.PROTECT, null=True, blank=True)
    role = m.ForeignKey(Role, on_delete=m.PROTECT)
    status = m.CharField(
        max_length=15,
        choices=[(x, x) for x in ["Employed", "Suspended", "Left"]],
        default="Employed",
    )
    revision = m.PositiveIntegerField(default=0)

    class Meta:
        constraints = [m.UniqueConstraint(Lower("email"), name="unique_email_ci")]

    def get_session_auth_hash(self):
        return salted_hmac(
            "lifton.session", f"{self.password}:{self.revision}", algorithm="sha256"
        ).hexdigest()


class Event(m.Model):
    actor = m.ForeignKey(Employee, on_delete=m.PROTECT)
    action = m.CharField(max_length=80)
    target = m.CharField(max_length=80)
    changes = m.JSONField(default=dict)
    at = m.DateTimeField(auto_now_add=True)
