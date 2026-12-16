from django.conf import settings
from django.db import migrations


def setup(apps, editor):
    if not settings.SECTION1:
        return
    for role in apps.get_model("employees", "Role").objects.all():
        if role.locked or role.name == "Accounts":
            role.grants = list(
                dict.fromkeys(
                    role.grants
                    + [
                        "accounts.view",
                        "accounts.check",
                        "accounts.proof",
                        "accounts.report",
                    ]
                )
            )
            role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("core", "0003_receipt_verification")]
    operations = [migrations.RunPython(setup, migrations.RunPython.noop)]
