from django.db import migrations


def grant_history(apps, schema_editor):
    for role in apps.get_model("employees", "Role").objects.filter(locked=True):
        if "audit.view" not in role.grants:
            role.grants = [*role.grants, "audit.view"]
            role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("employees", "0001_initial")]
    operations = [migrations.RunPython(grant_history, migrations.RunPython.noop)]
