from django.conf import settings
from django.db import migrations


def setup(apps, editor):
    for name, prefix in [
        ("amc-enquiry", "AME"),
        ("amc-quote", "AMQ"),
        ("amc-contract", "AMC"),
    ]:
        apps.get_model("employees", "Numbering").objects.get_or_create(
            code=name,
            defaults={
                "name": name.upper(),
                "prefix": prefix,
                "pattern": "{prefix}-{n}",
            },
        )
    if not settings.SECTION1:
        return
    for role in apps.get_model("employees", "Role").objects.all():
        if role.locked or role.name in ("AMC Manager", "AMC Executive"):
            role.grants = list(
                dict.fromkeys(
                    role.grants
                    + ["shared.references", "amc.view", "amc.manage", "amc.report"]
                )
            )
            role.save(update_fields=["grants"])
    dep = apps.get_model("employees", "Department").objects.filter(name="AMC").first()
    if dep:
        for b in apps.get_model("employees", "Branch").objects.filter(active=True):
            for cls, code, name, fields in [
                (
                    "AmcType",
                    "TYPE",
                    "Development comprehensive",
                    {"description": "Synthetic testing only"},
                ),
                (
                    "Frequency",
                    "FREQ",
                    "Development monthly",
                    {"interval": 1, "period": "Months"},
                ),
            ]:
                model = apps.get_model("employees", cls)
                if not model.objects.filter(branch=b, department=dep).exists():
                    model.objects.get_or_create(
                        code=f"DEV-{code}-{b.pk}",
                        defaults={
                            "name": name,
                            "branch": b,
                            "department": dep,
                            **fields,
                        },
                    )


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial"), ("installation", "0003_ownership")]
    operations = [migrations.RunPython(setup, migrations.RunPython.noop)]
