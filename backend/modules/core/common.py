from django import forms
from django.conf import settings
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.employees.api import record
from modules.employees.catalog import label
from modules.employees.models import Employee

from .models import Change, Notification


def check(test, key, why):
    if not test:
        raise ValidationError({key: why})


def read(data, key, kind="text", optional=False):
    field = {
        "date": forms.DateField(input_formats=["%Y-%m-%d"]),
        "number": forms.DecimalField(max_digits=15, decimal_places=2, min_value=0),
        "id": forms.IntegerField(min_value=1, max_value=10**18),
        "text": forms.CharField(max_length=1000),
    }[kind]
    field.required = not optional
    try:
        return field.clean(data.get(key))
    except forms.ValidationError as e:
        raise ValidationError({key: e.messages}) from e


def pick(data, key, qs):
    obj = qs.filter(pk=read(data, key, "id")).first()
    check(obj, key, "Choose an eligible record.")
    return obj


def choices(qs):
    return [
        {
            "id": x.pk,
            "name": label(x),
            "branch": getattr(x, "branch_id", None),
            "department": getattr(x, "department_id", None),
        }
        for x in qs
    ]


def scoped(u, qs):
    if not u.role.global_scope or u.role.own_branch:
        qs = qs.filter(branch_id=u.branch_id)
    if not u.role.global_scope:
        qs = qs.filter(department=u.department)
    return qs


def staff():
    return Employee.objects.filter(
        is_active=True, status="Employed", branch__active=True
    ).order_by("username")


def log(u, area, code, action, summary="", recipient=None):
    Change.objects.create(
        actor=u,
        area=area,
        code=code,
        action=action,
        summary=summary,
        recipient=recipient,
    )
    notify(u, area, code, action, [recipient] if recipient else [])
    record(u, area + "." + action, code, summary=summary)


def notify(u, area, code, action, targets):
    if settings.FINAL_REVIEW:
        rule = settings.INBOX_RULES.get(area + "." + action, {})
        recipients = {target for target in targets if target and target.is_active}
        if rule.get("copy_actor"):
            recipients.add(u)
        template = rule.get("template") or "{area} · {action}"
        message = (
            template.replace("{area}", area.title())
            .replace("{action}", action)
            .replace("{reference}", code)
        )
        for target in recipients:
            Notification.objects.create(
                recipient=target,
                event=area,
                reference=code,
                template=template,
                message=message[:1000],
            )


def history(area, code):
    return [
        {"Action": x.action, "By": label(x.actor), "When": x.at, "Details": x.summary}
        for x in Change.objects.filter(area=area, code=code)
        .select_related("actor")
        .order_by("-pk")
    ]


def item(
    pk, version, values, actions=(), extra=None, groups=None, tags=None, file=None
):
    return {
        "id": pk,
        "version": version,
        "values": values,
        "actions": actions,
        "extra": extra or {},
        "groups": groups or {},
        "tags": tags or [],
        "file": file,
    }


def require_action(u, perm):
    if perm not in u.role.grants:
        raise PermissionDenied()
