from django.conf import settings
from django.db import migrations


def seed(apps, editor):
    apps.get_model("employees", "Numbering").objects.get_or_create(
        code="quotations",
        defaults={"name": "Quotations", "prefix": "QTN", "pattern": "{prefix}-{n}"},
    )
    if not settings.SALES_REVIEW:
        return
    for role in apps.get_model("employees", "Role").objects.all():
        if role.locked or role.name in ["Sales Manager", "Sales Executive"]:
            permissions = "view create edit assign receive respond follow inspect quote confirm order payment files report export".split()
            if role.name == "Sales Executive":
                permissions = "view create edit receive respond follow inspect quote payment files".split()
            role.grants = list(
                dict.fromkeys(role.grants + ["sales." + a for a in permissions])
            )
            role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("sales", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
