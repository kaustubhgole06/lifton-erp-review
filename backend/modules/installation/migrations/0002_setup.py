from django.conf import settings
from django.db import migrations


def setup(apps, editor):
    for n in range(1, 6):
        apps.get_model("installation", "Definition").objects.get_or_create(
            sequence=n, defaults={"name": f"Activity {n}"}
        )
    for key, prefix in [
        ("installation", "INS"),
        ("drawings", "GAD"),
        ("contractor-bills", "CB"),
        ("install-material", "IMR"),
    ]:
        apps.get_model("employees", "Numbering").objects.get_or_create(
            code=key,
            defaults={"name": key.upper(), "prefix": prefix, "pattern": "{prefix}-{n}"},
        )
    if not settings.INSTALL_REVIEW:
        return
    for role in apps.get_model("employees", "Role").objects.all():
        extra = []
        if role.locked or role.name in ["Installation Engineer", "Project Manager"]:
            extra = [
                "install." + x
                for x in "view plan gad submit activity assign bill material inspect handover files report export".split()
            ]
            if role.locked:
                extra += ["install.configure", "install.review"]
        if extra or role.name in [
            "AMC Executive",
            "AMC Manager",
            "Dispatch",
            "R&M Head",
            "R&M Executive",
            "Engineer",
        ]:
            role.grants = list(
                dict.fromkeys([*role.grants, "shared.references", *extra])
            )
            role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [
        ("installation", "0001_initial"),
        ("modernization", "0003_progress_blocking_reason"),
    ]
    operations = [migrations.RunPython(setup, migrations.RunPython.noop)]
