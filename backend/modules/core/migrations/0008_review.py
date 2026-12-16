from django.conf import settings
from django.db import migrations


def setup(apps, editor):
    for code, prefix in [
        ("visits", "VIS"),
        ("breakdowns", "BRK"),
        ("renewals", "REN"),
        ("third-party", "TPA"),
        ("supply", "SUP"),
    ]:
        apps.get_model("employees", "Numbering").objects.get_or_create(
            code=code,
            defaults={
                "name": code.upper(),
                "prefix": prefix,
                "pattern": "{prefix}-{n}",
            },
        )
    if not settings.FINAL_REVIEW:
        return
    for r in apps.get_model("employees", "Role").objects.all():
        rights = ["inbox.view"]
        if r.locked or r.name in ("AMC Manager", "Group Supervisor"):
            rights += "field.view field.plan field.close field.report shared.references".split()
        if r.name in ("Technician", "Field Engineer"):
            rights += "field.view field.work".split()
        if r.name == "Dispatch" or r.locked:
            rights += "operations.view operations.check operations.report".split()
        if r.name == "Director" or r.locked:
            rights += "overview.view overview.report".split()
        r.grants = list(dict.fromkeys(r.grants + rights))
        r.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_availability_notification_visit_supply_agreement_and_more")
    ]
    operations = [migrations.RunPython(setup, migrations.RunPython.noop)]
