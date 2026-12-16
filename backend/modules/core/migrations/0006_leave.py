from django.conf import settings
from django.db import migrations


def setup(apps, editor):
    apps.get_model("employees", "Numbering").objects.get_or_create(
        code="leave",
        defaults={"name": "Leave", "prefix": "LVE", "pattern": "{prefix}-{n}"},
    )
    if not settings.SECTION1:
        return
    for role in apps.get_model("employees", "Role").objects.all():
        extra = ["leave.apply"]
        if role.locked or role.name == "HR":
            extra += ["leave.policy", "leave.verify", "leave.report"]
        if (
            role.locked
            or role.name
            in ["Reporting Manager", "Department Head", "R&M Head", "Group Supervisor"]
            or role.name.endswith("Manager")
        ):
            extra.append("leave.review")
        role.grants = list(dict.fromkeys(role.grants + extra))
        role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("core", "0005_balance_leave")]
    operations = [migrations.RunPython(setup, migrations.RunPython.noop)]
