"""Bootstrap once on the dedicated, empty cloud review database."""

import json
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import identify_hasher
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from modules.employees.masters import (
    AmcType,
    Branch,
    Designation,
    Frequency,
    LiftType,
    Numbering,
    Unit,
)
from modules.employees.models import ACTIONS, Department, Employee, Role


class Command(BaseCommand):
    @transaction.atomic
    def handle(self, **options):
        if not getattr(settings, "CLOUD_REVIEW", False):
            raise CommandError("Requires the isolated cloud review settings.")
        with connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(604293211)")
            cur.execute("SELECT current_database()")
            if cur.fetchone()[0] not in (
                "lifton_review",
                "lifton_cloud_rehearsal",
                "lifton_cloud_checks",
            ):
                raise CommandError("Unexpected database")
        if Employee.objects.filter(username="RV-ADMIN", role__locked=True).exists():
            self.stdout.write("Existing review preserved.")
            return
        if (
            Employee.objects.exists()
            or Role.objects.exists()
            or Department.objects.exists()
            or Branch.objects.exists()
        ):
            raise CommandError("Refusing to bootstrap a populated database")
        policy = json.loads(
            (Path(__file__).resolve().parents[2] / "review_policy.json").read_text()
        )
        hashes = json.loads(os.environ.get("REVIEW_PASSWORD_HASHES", "{}"))
        if set(hashes) != set(policy["reviewers"]) or len(set(hashes.values())) != len(
            hashes
        ):
            raise CommandError("Missing reviewer password hashes")
        for encoded in hashes.values():
            if identify_hasher(encoded).algorithm != "argon2":
                raise CommandError("Argon2 required")
        branch = Branch.objects.create(
            code="BR-1",
            name="Review",
            address="Review only",
            contact="Review desk",
            phone="0000000000",
        )
        departments = {
            name: Department.objects.create(name=name, branch=branch.name)
            for name in policy["departments"]
        }
        roles = {}
        for role in policy["roles"]:
            if (
                set(role["grants"]) - set(ACTIONS)
                or "install.approve" in role["grants"]
            ):
                raise CommandError("Invalid review permission")
            roles[role["name"]] = Role.objects.create(**role)
        for series in policy["series"]:
            code = series["code"]
            obj, _ = Numbering.objects.get_or_create(
                code=code, defaults={"name": code.title()}
            )
            for key, value in series.items():
                setattr(obj, key, value)
            obj.save()
        people = {}
        for idx, (key, (role, dep)) in enumerate(policy["reviewers"].items(), 1):
            title = "Administrator" if key == "RV-ADMIN" else role
            position = Designation.objects.create(
                code=f"RV-D{idx}", name=title, department=departments[dep]
            )
            people[key] = Employee.objects.create(
                username=key,
                password=hashes[key],
                first_name="Review",
                last_name=role,
                department=departments[dep],
                position=position,
                designation=title,
                role=roles[role],
                branch=branch,
                email=key.lower() + "@example.invalid",
            )
        for key in [
            "RV-STAFF",
            "RV-TECH",
            "RV-FIELD",
            "RV-SALES",
            "RV-INSTALL",
            "RV-REPAIR",
            "RV-CONTRACTS",
            "RV-DISPATCH",
            "RV-ACCOUNTS",
        ]:
            person = people[key]
            person.manager = people["RV-MANAGER"]
            person.save(update_fields=["manager"])
        Unit.objects.create(
            code="PCS",
            name="Pieces",
            symbol="pcs",
            branch=branch,
            department=departments["Sales"],
        )
        LiftType.objects.create(
            code="PL",
            name="Passenger Lift",
            branch=branch,
            department=departments["Sales"],
        )
        AmcType.objects.create(
            code="COMPREHENSIVE",
            name="Comprehensive",
            branch=branch,
            department=departments["AMC"],
        )
        Frequency.objects.create(
            code="MONTHLY",
            name="Monthly",
            period="Months",
            interval=1,
            branch=branch,
            department=departments["AMC"],
        )
        self.stdout.write(
            "Initialized dedicated review accounts and reference configuration."
        )
