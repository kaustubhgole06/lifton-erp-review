"""Scoped master services and private evidence, BRD §§3–4, 10.1, 14."""

from io import BytesIO

from django.db import IntegrityError, transaction
from django.db import models as m
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from PIL import Image
from rest_framework import serializers as s
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .api import record, scoped
from .masters import (
    CATALOG,
    Attachment,
    Branch,
    Designation,
    Numbering,
    Owned,
    allocate,
)
from .models import Department, Employee, Event

AUTO = {"customers", "projects", "sites", "lifts", "suppliers", "contractors"}
FILES = {"employees": "employee", "contractors": "contractor", "lifts": "lift"}


def require(u, action):
    if action not in u.role.grants:
        raise PermissionDenied()


def scope(u, model):
    if model == Employee:
        return scoped(u, "employees")
    if model == Department:
        return scoped(u, "departments")
    qs = model.objects.order_by("pk")
    if model == Numbering:
        return qs if u.role.global_scope and not u.role.own_branch else qs.none()
    if u.role.own_branch and model != Designation:
        if not u.branch_id:
            return qs.none()
        qs = qs.filter(**{"pk" if model == Branch else "branch_id": u.branch_id})
    if not u.role.global_scope and model != Branch:
        qs = qs.filter(department=u.department)
    return qs


def label(obj):
    if isinstance(obj, Employee):
        return obj.get_full_name() + " · " + obj.username
    return obj.name + (" · " + obj.code if hasattr(obj, "code") else "")


def can_reference(user, model):
    if model in (Employee, Department, Branch):
        return True
    return any(
        target == model and key + ".view" in user.role.grants
        for key, target in CATALOG.items()
    )


def form_for(model):
    class Form(s.ModelSerializer):
        class Meta:
            fields = "__all__"

    Form.Meta.model = model
    return Form


def describe(u, key):
    model = CATALOG[key]
    fields = []
    for f in model._meta.fields:
        if (
            not f.editable
            or f.primary_key
            or (f.name == "code" and (key in AUTO or model == Numbering))
        ):
            continue
        kind = {
            m.EmailField: "email",
            m.DateField: "date",
            m.BooleanField: "checkbox",
            m.PositiveIntegerField: "number",
            m.PositiveSmallIntegerField: "number",
        }.get(type(f), "text")
        options = []
        if f.is_relation:
            target = f.related_model
            if target == Employee:
                choices = (
                    scope(u, target)
                    if "employees.view" in u.role.grants
                    else Employee.objects.filter(pk=u.pk)
                )
            else:
                choices = (
                    scope(u, target)
                    if can_reference(u, target)
                    else target.objects.none()
                )
            options = [[x.pk, label(x)] for x in choices]
            kind = "select"
        if f.choices:
            options = f.choices
            kind = "select"
        fields.append(
            {
                "name": f.name,
                "kind": kind,
                "options": options,
                "required": not f.blank,
                "initial": f.get_default() if f.has_default() else "",
            }
        )
    return fields


def check_links(u, model, values, obj):
    def get(n):
        return values.get(n, getattr(obj, n, None))

    for f in model._meta.fields:
        if not f.is_relation:
            continue
        value = get(f.name)
        if value is None:
            continue
        if (
            not can_reference(u, f.related_model)
            or not scope(u, f.related_model).filter(pk=value.pk).exists()
        ):
            raise PermissionDenied()
        if isinstance(value, Employee) and value != u:
            require(u, "employees.view")
        if (not obj or getattr(obj, f.name) != value) and (
            not getattr(value, "active", True) or not getattr(value, "is_active", True)
        ):
            raise ValidationError({f.name: "Inactive selection."})
        if isinstance(value, Owned | Employee) and issubclass(model, Owned):
            if value.branch != get("branch") or value.department != get("department"):
                raise ValidationError(
                    {f.name: "Choose a record in this branch and department."}
                )
        if model == Branch and (not obj or value.branch_id != obj.pk):
            raise ValidationError(
                "Assign a manager from this branch after creating it."
            )
    if obj and any(
        n in values and values[n] != getattr(obj, n)
        for n in ["branch", "department", "customer", "project", "site"]
    ):
        raise ValidationError(
            "Ownership and parent links cannot be changed in this release."
        )
    if (
        model == CATALOG["lifts"]
        and get("installation_date")
        and get("warranty_end")
        and get("warranty_end") < get("installation_date")
    ):
        raise ValidationError("Warranty end precedes installation.")
    if (
        model == CATALOG["frequencies"]
        and not get("interval")
        or model == Numbering
        and not get("width")
    ):
        raise ValidationError("Enter a positive number.")


class Catalog(APIView):
    def get(self, r, key, pk=None):
        u = r.user
        require(u, key + ".view")
        model = CATALOG[key]
        qs = scope(u, model)
        form = form_for(model)
        if pk:
            obj = get_object_or_404(qs, pk=pk)
            result = dict(form(obj).data)
            if key == "lifts" and {
                "sites.view",
                "projects.view",
                "customers.view",
            }.issubset(u.role.grants):
                result.update(
                    project=label(obj.site.project),
                    customer=label(obj.site.project.customer),
                )
            if key == "sites":
                if {"projects.view", "customers.view"}.issubset(u.role.grants):
                    result.update(customer=label(obj.project.customer))
                if "lifts.view" in u.role.grants:
                    result["lifts"] = ", ".join(
                        label(x) for x in scope(u, CATALOG["lifts"]).filter(site=obj)
                    )
            if key == "projects" and "sites.view" in u.role.grants:
                result["sites"] = ", ".join(
                    label(x) for x in scope(u, CATALOG["sites"]).filter(project=obj)
                )
            return Response(result)
        q = r.GET.get("q", "").strip()
        if q:
            query = m.Q()
            for f in model._meta.fields:
                if isinstance(f, m.CharField):
                    query |= m.Q(**{f.name + "__icontains": q})
                if (
                    f.is_relation
                    and f.related_model != Employee
                    and can_reference(u, f.related_model)
                ):
                    query |= m.Q(**{f.name + "__name__icontains": q})
            qs = qs.filter(query)
        state = r.GET.get("active")
        if state in ["true", "false"]:
            qs = qs.filter(active=state == "true")
        page = r.GET.get("page", "1")
        if not page.isdecimal() or len(page) > 8:
            raise ValidationError("Invalid page.")
        start = max(0, int(page) - 1) * 10
        return Response(
            {
                "fields": describe(u, key),
                "rows": form(qs[start : start + 10], many=True).data,
                "count": qs.count(),
            }
        )

    def post(self, r, key, pk=None):
        u = r.user
        action = "delete" if r.method == "DELETE" else "edit" if pk else "create"
        require(u, key + ".view")
        require(u, key + "." + action)
        model = CATALOG[key]
        if model in (Branch, Numbering) and (
            u.role.own_branch or not u.role.global_scope
        ):
            raise PermissionDenied()
        try:
            with transaction.atomic():
                obj = (
                    get_object_or_404(scope(u, model).select_for_update(), pk=pk)
                    if pk
                    else None
                )
                form = form_for(model)
                before = dict(form(obj).data) if obj else {}
                if action == "delete":
                    if not obj:
                        raise ValidationError("Select a record.")
                    obj.active = False
                    obj.save()
                    saved = obj
                else:
                    data = r.data.copy()
                    if obj:
                        data["code"] = obj.code
                    elif key in AUTO:
                        data["code"] = allocate(key)
                    elif "code" in data:
                        data["code"] = str(data["code"]).strip().upper()
                    if data.get("serial_number"):
                        data["serial_number"] = (
                            str(data["serial_number"]).strip().upper()
                        )
                    serializer = form(obj, data=data, partial=bool(obj))
                    serializer.is_valid(raise_exception=True)
                    check_links(u, model, serializer.validated_data, obj)
                    saved = serializer.save()
                    if model == Designation:
                        Employee.objects.filter(position=saved).update(
                            designation=saved.name
                        )
                after = dict(form(saved).data)
                record(u, key + "." + action, saved.pk, before=before, after=after)
                return Response(after)
        except IntegrityError:
            raise ValidationError("Duplicate or invalid reference.")

    patch = delete = post


def owner(u, key, pk):
    require(u, key + ".view")
    model = Employee if key == "employees" else CATALOG[key]
    return get_object_or_404(scope(u, model), pk=pk)


class Activity(APIView):
    def get(self, r, key, pk):
        owner(r.user, key, pk)
        qs = Event.objects.filter(action__startswith=key + ".", target=str(pk))
        if "documents.download" not in r.user.role.grants:
            qs = qs.exclude(action__contains=".file.")
        if key == "employees":
            qs = qs | Event.objects.filter(
                actor_id=pk, action__in=["login", "logout", "password.reset"]
            )
        return Response(
            list(qs.order_by("-pk").values("at", "action", "actor__username"))
        )


class Evidence(APIView):
    def get(self, r, key, pk, file_id=None):
        require(r.user, "documents.download")
        obj = owner(r.user, key, pk)
        qs = Attachment.objects.filter(**{FILES[key]: obj})
        if not file_id:
            return Response(
                list(qs.order_by("-pk").values("id", "category", "hint", "created"))
            )
        doc = get_object_or_404(qs, pk=file_id)
        record(r.user, key + ".file.download", pk, file=doc.pk)
        response = HttpResponse(bytes(doc.content), content_type="image/jpeg")
        response["Cache-Control"] = "private, no-store"
        response["Content-Disposition"] = f'attachment; filename="record-{doc.pk}.jpg"'
        return response

    @transaction.atomic
    def post(self, r, key, pk, file_id=None):
        require(r.user, "documents.upload")
        obj = owner(r.user, key, pk)
        category = r.data.get("category")
        if file_id or category not in (
            ["Photo", "Aadhaar", "PAN", "Other"] if key == "employees" else ["Other"]
        ):
            raise ValidationError("Invalid category.")
        upload = r.FILES.get("file")
        if not upload or upload.size > 5 * 1024 * 1024:
            raise ValidationError("Choose a JPEG or PNG up to 5 MiB.")
        try:
            with Image.open(upload, formats=["JPEG", "PNG"]) as image:
                if (
                    image.width * image.height > 12000000
                    or image.get_format_mimetype() != upload.content_type
                ):
                    raise ValueError
                clean = image.convert("RGB")
                clean.info.clear()
                buffer = BytesIO()
                clean.save(buffer, "JPEG", quality=90)
        except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
            raise ValidationError("Invalid image or larger than 12 megapixels.")
        hint = str(r.data.get("hint", "")).strip()
        if hint and (not hint.isalnum() or len(hint) != 4):
            raise ValidationError("Supply only the final four characters.")
        doc = Attachment.objects.create(
            **{FILES[key]: obj},
            content=buffer.getvalue(),
            hint=hint,
            category=category,
            uploader=r.user,
        )
        record(r.user, key + ".file.upload", pk, file=doc.pk)
        return Response({"id": doc.pk})
