from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator as tokens
from django.core.exceptions import ValidationError as PasswordError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers as s
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .masters import CATALOG, Branch, Designation
from .models import ACTIONS, Department, Employee, Event, Role


def record(user, action, target, **changes):
    Event.objects.create(actor=user, action=action, target=str(target), changes=changes)


@method_decorator(csrf_protect, name="dispatch")
class Auth(APIView):
    permission_classes = []
    throttle_classes = [AnonRateThrottle]

    def get(self, r, op="state"):
        return Response(
            {"csrf": get_token(r), "authenticated": r.user.is_authenticated}
        )

    def post(self, r, op):
        data = r.data
        key = str(data.get("identifier", "")).strip()
        pw = str(data.get("password", ""))
        if getattr(settings, "CLOUD_REVIEW", False) and op in ("forgot", "reset"):
            raise PermissionDenied("Contact the review administrator.")
        if op == "login":
            name = (
                Employee.objects.filter(email__iexact=key)
                .values_list("username", flat=True)
                .first()
                if "@" in key
                else key.upper()
            )
            user = authenticate(r, username=name or "-", password=pw)
            if not user:
                raise ValidationError("Invalid credentials or disabled account.")
            login(r, user)
            record(user, "login", user.pk)
        elif op == "logout":
            if r.user.is_authenticated:
                record(r.user, "logout", r.user.pk)
            logout(r)
        elif op == "forgot":
            user = Employee.objects.filter(
                Q(email__iexact=key) | Q(username__iexact=key), is_active=True
            ).first()
            if user:
                url = f"{settings.WEB_URL}/#reset/{user.pk}/{tokens.make_token(user)}"
                send_mail(
                    "Lifton password reset",
                    url,
                    "accounts@lifton.example",
                    [user.email],
                )
        elif op == "reset":
            if not str(data.get("uid", "")).isdecimal() or len(str(data["uid"])) > 18:
                raise ValidationError("Invalid link.")
            with transaction.atomic():
                user = get_object_or_404(
                    Employee.objects.select_for_update(),
                    pk=data.get("uid"),
                    is_active=True,
                )
                if not tokens.check_token(user, data.get("token", "")):
                    raise ValidationError("Expired or invalid reset link.")
                try:
                    validate_password(pw, user)
                except PasswordError as exc:
                    raise ValidationError(str(exc))
                user.set_password(pw)
                user.save()
                record(user, "password.reset", user.pk)
        else:
            raise PermissionDenied()
        return self.get(r)


class Staff(s.ModelSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        viewer = self.context.get("viewer")
        if not viewer or "profiles.view" not in viewer.role.grants:
            for key in ("mobile", "address", "birth_date", "joining_date"):
                result.pop(key, None)
        return result

    locked = s.SerializerMethodField()

    def get_locked(self, employee):
        viewer = self.context.get("viewer")
        return employee.role.locked or bool(viewer and not manageable(viewer, employee))

    class Meta:
        model = Employee
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "designation",
            "branch",
            "position",
            "mobile",
            "address",
            "birth_date",
            "joining_date",
            "department",
            "manager",
            "role",
            "status",
            "is_active",
            "locked",
        ]
        read_only_fields = ["username"]
        extra_kwargs = {
            "first_name": {"required": True, "allow_blank": False},
            "designation": {"required": False},
        }

    def validate_email(self, value):
        return value.lower()


class Team(s.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "branch"]


class Access(s.ModelSerializer):
    grants = s.ListField(child=s.ChoiceField(choices=ACTIONS))

    class Meta:
        model = Role
        fields = ["id", "name", "grants", "global_scope", "locked", "own_branch"]
        read_only_fields = ["locked"]


class History(s.ModelSerializer):
    username = s.CharField(source="actor.username", read_only=True)
    actor_label = s.SerializerMethodField()

    def get_actor_label(self, obj):
        return (
            f"{obj.actor.get_full_name()} · {obj.actor.username}"
            if obj.actor
            else "System"
        )

    class Meta:
        model = Event
        fields = ["id", "username", "actor_label", "action", "target", "at"]


def manageable(viewer, employee):
    if employee == viewer or employee.role.locked:
        return False
    if viewer.role.locked:
        return True
    grants = viewer.role.grants
    return not employee.role.grants or (
        "employees.assign" in grants
        and set(employee.role.grants).issubset(grants)
        and (viewer.role.global_scope or not employee.role.global_scope)
    )


resources = {"employees": Staff, "departments": Team, "roles": Access, "audit": History}


def scoped(user, kind):
    qs = resources[kind].Meta.model.objects.order_by("pk")
    if user.role.own_branch and kind == "employees":
        qs = qs.filter(branch=user.branch) if user.branch_id else qs.none()
    if user.role.global_scope:
        return qs
    if kind == "employees":
        return qs.filter(department=user.department)
    if kind == "departments":
        return qs.filter(pk=user.department_id)
    return qs.none()


def personal_summary(user):
    if not settings.FINAL_REVIEW:
        return {}
    from modules.core.field import jobs
    from modules.core.models import Leave, Notification
    from modules.sales.services import today

    grants = user.role.grants
    result = {}
    if "leave.apply" in grants:
        leave = Leave.objects.filter(employee=user).order_by("-pk").first()
        result["leave"] = f"{leave.code} · {leave.status}" if leave else "No requests"
    if "inbox.view" in grants:
        result["inbox"] = (
            str(Notification.objects.filter(recipient=user, opened=None).count())
            + " unread"
        )
    if "field.view" in grants:
        visits = jobs(user).filter(date=today())
        result["field"] = (
            f"{visits.count()} today · {visits.filter(departure__isnull=False).count()} checked out"
        )
    return result


class Home(APIView):
    def get(self, r):
        u = r.user
        g = u.role.grants
        people = (
            scoped(u, "employees")
            if "employees.view" in g
            else Employee.objects.filter(pk=u.pk)
        )
        return Response(
            {
                "me": Staff(u).data,
                "summary": personal_summary(u),
                "review": settings.REVIEW,
                "sales_review": settings.SALES_REVIEW,
                "final_review": settings.FINAL_REVIEW,
                "section1": settings.SECTION1,
                "s1_fixture": settings.SECTION1
                and settings.DATABASES["default"]["NAME"]
                in ("lifton_section1_browser", "lifton_final_browser"),
                "install_review": settings.INSTALL_REVIEW,
                "install_fixture": settings.INSTALL_REVIEW
                and settings.DATABASES["default"]["NAME"] == "lifton_phase1e_browser",
                "rm_review": settings.RM_REVIEW,
                "browser_fixture": settings.RM_REVIEW
                and settings.DATABASES["default"]["NAME"] == "lifton_phase1d_browser",
                "title": u.role.name,
                "grants": g,
                "actions": ACTIONS,
                "global_scope": u.role.global_scope,
                "masters": [key for key in CATALOG if key + ".view" in g],
                "branches": list(
                    (
                        Branch.objects.filter(pk=u.branch_id)
                        if u.role.own_branch
                        else Branch.objects.all()
                    ).values("id", "name", "active")
                ),
                "positions": list(
                    Designation.objects.filter(
                        department__in=scoped(u, "departments")
                    ).values("id", "name", "department_id", "active")
                ),
                "total": people.count(),
                "active": people.filter(is_active=True).count(),
                "teams": list(
                    people.values("department__name")
                    .annotate(total=Count("pk"))
                    .order_by("-total")
                ),
                "departments": list(scoped(u, "departments").values("id", "name")),
                "managers": [{"id": x.pk, "name": x.get_full_name()} for x in people],
                "roles": list(Role.objects.filter(locked=False).values("id", "name"))
                if "employees.assign" in g
                else list(
                    Role.objects.filter(grants=[], locked=False).values("id", "name")
                ),
            }
        )


class Resource(APIView):
    def check(self, u, k, a):
        if f"{k}.{a}" not in u.role.grants or (
            k != "employees" and not u.role.global_scope
        ):
            raise PermissionDenied()

    def get(self, r, k, pk=None):
        self.check(r.user, k, "view")
        qs = scoped(r.user, k)
        if k == "audit":
            qs = qs.select_related("actor").order_by("-at", "-id")
        if k == "employees":
            qs = qs.select_related("role")
        if pk:
            return Response(
                resources[k](
                    get_object_or_404(qs, pk=pk), context={"viewer": r.user}
                ).data
            )
        q = r.GET.get("q", "")
        department = r.GET.get("department")
        if department and (not department.isdecimal() or len(department) > 18):
            raise ValidationError("Invalid department")
        if k == "employees":
            qs = qs.filter(
                Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
                | Q(username__icontains=q)
                | Q(email__icontains=q)
            )
            for key in ["department", "status"]:
                if r.GET.get(key):
                    qs = qs.filter(**{key: r.GET[key]})
        elif k == "audit":
            qs = qs.filter(
                Q(actor__username__icontains=q)
                | Q(action__icontains=q)
                | Q(target__icontains=q)
            )
        else:
            qs = qs.filter(name__icontains=q)
        if (
            not r.GET.get("page", "1").isdecimal()
            or len(r.GET.get("page", "1")) > 8
            or (r.GET.get("department") and not r.GET["department"].isdigit())
        ):
            raise ValidationError("Invalid filter")
        start = (max(1, int(r.GET.get("page", 1))) - 1) * 10
        return Response(
            {
                "count": qs.count(),
                "rows": resources[k](
                    qs[start : start + 10], many=True, context={"viewer": r.user}
                ).data,
            }
        )

    def post(self, r, k, pk=None):
        try:
            with transaction.atomic():
                return self.write(r, k, pk)
        except (ProtectedError, IntegrityError):
            raise ValidationError("Duplicate value or record still referenced.")

    patch = delete = post

    def write(self, r, k, pk):
        u = r.user
        action = "delete" if r.method == "DELETE" else "edit" if pk else "create"
        self.check(u, k, action)
        obj = get_object_or_404(scoped(u, k).select_for_update(), pk=pk) if pk else None
        if (k == "roles" and obj and obj.locked) or (
            k == "employees" and obj and (obj.role.locked or obj == u)
        ):
            raise PermissionDenied("Protected account or role.")
        if k == "employees" and obj and not manageable(u, obj):
            raise PermissionDenied("Privileged account.")
        if k == "roles" and obj and not set(obj.grants).issubset(u.role.grants):
            raise PermissionDenied()
        before = dict(resources[k](obj).data) if obj else {}
        if action == "delete":
            if not obj:
                raise ValidationError("Choose a record.")
            if k == "employees":
                obj.status = "Left"
                obj.is_active = False
                obj.revision += 1
                obj.save()
            else:
                obj.delete()
            record(u, k + ".delete", pk, before=before)
            return Response({})
        form = resources[k](obj, data=r.data, partial=bool(obj))
        form.is_valid(raise_exception=True)
        v = form.validated_data
        if k == "roles":
            if not u.role.locked and (
                set(v.get("grants", [])) - set(u.role.grants)
                or obj
                and set(obj.grants) - set(u.role.grants)
            ):
                raise PermissionDenied()
            if (
                not v.get("global_scope", obj and obj.global_scope)
                or v.get("own_branch", obj and obj.own_branch)
            ) and any(
                a.startswith(("roles.", "departments.", "audit.", "numbering."))
                or a == "employees.assign"
                or a in ["branches.edit", "branches.create", "branches.delete"]
                for a in v.get("grants", obj.grants if obj else [])
            ):
                raise ValidationError("Configuration privileges require global scope.")
        if k == "employees":
            if (
                any(x in v for x in ["mobile", "address", "birth_date", "joining_date"])
                and "profiles.edit" not in u.role.grants
            ):
                raise PermissionDenied()
            birth = v.get("birth_date", obj and obj.birth_date)
            joined = v.get("joining_date", obj and obj.joining_date)
            from django.utils.timezone import localdate

            if birth and (birth >= localdate() or joined and birth >= joined):
                raise ValidationError("Check birth and joining dates.")
            branch = v.get("branch", obj and obj.branch)
            if u.role.own_branch and (not branch or branch != u.branch):
                raise PermissionDenied()
            if branch and not branch.active and (not obj or branch != obj.branch):
                raise ValidationError("Inactive branch.")
            if (
                obj
                and branch != obj.branch
                and Branch.objects.filter(manager=obj).exists()
            ):
                raise ValidationError("Reassign the branch manager before transfer.")
            position = v.get("position", obj and obj.position)
            if position:
                if (
                    position.department != v.get("department", obj and obj.department)
                    or not position.active
                    and (not obj or position != obj.position)
                ):
                    raise ValidationError(
                        "Choose an active designation for this department."
                    )
                v["designation"] = position.name
            elif not obj and not v.get("designation"):
                raise ValidationError("Designation required.")
            role = v.get("role", obj and obj.role)
            if not u.role.locked and (
                (obj and set(obj.role.grants) - set(u.role.grants) and obj.role.grants)
                or (role and set(role.grants) - set(u.role.grants))
            ):
                raise PermissionDenied()
            if (
                not role
                or role.locked
                or (not obj or role != obj.role)
                and "employees.assign" not in u.role.grants
                and role.grants
            ):
                raise PermissionDenied()
            if obj and (
                "is_active" in v
                and v["is_active"] != obj.is_active
                or "status" in v
                and v["status"] != obj.status
            ):
                self.check(u, k, "activate")
            manager = v.get("manager", obj and obj.manager)
            if u.role.own_branch and manager and manager.branch != u.branch:
                raise PermissionDenied()
            if not u.role.global_scope and (
                v.get("department", obj and obj.department) != u.department
                or manager
                and manager.department != u.department
            ):
                raise PermissionDenied()
            seen = set()
            while manager:
                if manager == obj or manager.pk in seen:
                    raise ValidationError("Circular reporting line.")
                seen.add(manager.pk)
                manager = manager.manager
            if v.get("status", obj.status if obj else "Employed") != "Employed":
                v["is_active"] = False
            if obj:
                obj.revision += 1
            else:
                from django.contrib.auth.hashers import make_password

                v["password"] = make_password(token_urlsafe(32))
        saved = form.save()
        record(u, k + "." + action, saved.pk, before=before, after=dict(form.data))
        return Response(form.data)
