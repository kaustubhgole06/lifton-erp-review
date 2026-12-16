from django.db import migrations, models


def backfill(apps, editor):
    for j in apps.get_model("installation", "Job").objects.select_related(
        "engineer", "lift"
    ):
        j.department_id = j.engineer.department_id
        j.branch_id = j.lift.branch_id
        j.save(update_fields=["department", "branch"])


def owner(name, nullable):
    return models.ForeignKey(
        "employees." + name, on_delete=models.PROTECT, related_name="+", null=nullable
    )


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("installation", "0002_setup")]
    operations = (
        [
            migrations.AddField("job", key, owner(key, True))
            for key in ("department", "branch")
        ]
        + [migrations.RunPython(backfill, migrations.RunPython.noop)]
        + [
            migrations.AlterField("job", key, owner(key, False))
            for key in ("department", "branch")
        ]
    )
