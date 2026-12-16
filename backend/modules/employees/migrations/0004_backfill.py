from django.db import migrations


def populate(apps, schema_editor):
    def model(name):
        return apps.get_model("employees", name)

    for key, prefix in zip(
        "customers projects sites lifts contractors suppliers enquiries orders jobs visits breakdowns payments material-requests".split(),
        "CUS PRJ SIT LFT CON SUP ENQ ORD JOB VIS BRK PAY MR".split(),
        strict=True,
    ):
        model("Numbering").objects.get_or_create(
            code=key,
            defaults={
                "name": key.replace("-", " ").title(),
                "prefix": prefix,
                "pattern": "{prefix}-{n}",
            },
        )
    for emp in model("Employee").objects.select_related("department").order_by("pk"):
        branch, _ = model("Branch").objects.get_or_create(
            name=emp.department.branch, defaults={"code": f"BR-{emp.pk}"}
        )
        position, _ = model("Designation").objects.get_or_create(
            name=emp.designation,
            department_id=emp.department_id,
            defaults={"code": f"DS-{emp.pk}"},
        )
        emp.branch = branch
        emp.position = position
        emp.save(update_fields=["branch", "position"])
    for role in model("Role").objects.filter(locked=True):
        grants = [
            f"{k}.{a}"
            for k in "branches designations customers projects sites lifts lift-types contractors suppliers materials units stores amc-types frequencies contract-categories payment-categories statuses".split()
            for a in ["view", "edit", "create", "delete"]
        ]
        role.grants = list(
            dict.fromkeys(
                role.grants
                + grants
                + [
                    "numbering.view",
                    "numbering.edit",
                    "documents.upload",
                    "documents.download",
                    "profiles.view",
                    "profiles.edit",
                ]
            )
        )
        role.save(update_fields=["grants"])


class Migration(migrations.Migration):
    dependencies = [("employees", "0003_masters")]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]
