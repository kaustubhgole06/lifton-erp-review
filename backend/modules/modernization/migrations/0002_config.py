from django.conf import settings
from django.db import migrations


def populate(apps, editor):
    for name, prefix in [
        ("rm-enquiries", "RME"),
        ("rm-quotes", "RMQ"),
        ("rm-jobs", "RMJ"),
    ]:
        apps.get_model("employees", "Numbering").objects.get_or_create(
            code=name,
            defaults={
                "prefix": prefix,
                "name": name.upper(),
                "pattern": "{prefix}-{n}",
            },
        )
    if settings.RM_REVIEW:
        for role in apps.get_model("employees", "Role").objects.all():
            rights = "view create assign respond engineer manager inspector inspect evaluate quote confirm job material payment progress safety prepare files report export"
            if not role.locked and role.name != "R&M Head":
                if role.name == "R&M Executive":
                    rights = "view create respond quote payment files"
                elif role.name == "Engineer":
                    rights = "view engineer inspect evaluate progress material files"
                else:
                    continue
            role.grants = list(
                dict.fromkeys(role.grants + ["rm." + x for x in rights.split()])
            )
            role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("modernization", "0001_initial"), ("sales", "0002_series")]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
