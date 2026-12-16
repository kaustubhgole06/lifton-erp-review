from django.conf import settings
from django.core.exceptions import ValidationError as Invalid
from django.db import DataError, IntegrityError, transaction
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.employees.api import record
from modules.sales.exports import export
from modules.sales.services import today

from . import accounts, amc, field, inbox, leave, operations, overview
from .common import check

MODULES = {
    "operations": operations,
    "overview": overview,
    "inbox": inbox,
    "field": field,
    "amc": amc,
    "accounts": accounts,
    "leave": leave,
}


class Core(APIView):
    def module(self, u, area):
        if (
            area not in MODULES
            or (
                not settings.FINAL_REVIEW
                and area in ("operations", "field", "overview", "inbox")
            )
            or area + (".apply" if area == "leave" else ".view") not in u.role.grants
        ):
            raise PermissionDenied()
        return MODULES[area]

    def get(self, r, area, code=None):
        u = r.user
        module = self.module(u, area)
        if code:
            if area not in ("accounts", "field"):
                raise PermissionDenied()
            return module.download_proof(u, code)
        p = r.GET
        view = p.get("view") or module.VIEWS[0]
        check(view in module.VIEWS, "view", "Invalid register.")
        terms = p.get("q", "").casefold()
        month = p.get("month", "")
        from django import forms

        try:
            date_field = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
            start = date_field.clean(p.get("from"))
            end = date_field.clean(p.get("to"))
        except Invalid as exc:
            raise ValidationError("Use YYYY-MM-DD.") from exc
        check(not (start and end and start > end), "date", "End date precedes start.")

        def matches(row):
            if not (month or start or end):
                return True
            for key in (
                "Date",
                "Start",
                "Required",
                "When",
                "Expected",
                "Planned",
                "Reported",
                "Arrival",
                "Expiry",
                "Due",
                "Warranty end",
            ):
                raw = str(row["values"].get(key, ""))[:10]
                if (
                    len(raw) == 10
                    and raw.startswith(month)
                    and (not start or str(start) <= raw)
                    and (not end or raw <= str(end))
                ):
                    return True
            return False

        rows = list(module.rows(u))
        states = sorted({x["values"]["Status"] for x in rows})
        facets = {
            "employee": (
                "Employee",
                "Technician",
                "Supervisor",
                "Owner",
                "Team",
                "Manager",
                "Assigned",
                "Requester",
                "Dispatcher",
                "Submitted by",
            ),
            "department": ("Department",),
            "customer": ("Customer",),
            "project": ("Project",),
            "job": (
                "Job",
                "Source",
                "Ticket",
                "Request",
                "Reference",
                "Contract",
                "Order",
                "Enquiry",
            ),
        }

        def dimensions(x):
            details = {**x["extra"], **x["values"]}
            return all(
                not p.get(key)
                or any(
                    p[key].strip().casefold() in str(details.get(col, "")).casefold()
                    for col in columns
                )
                for key, columns in facets.items()
            )

        filtered = [
            x
            for x in rows
            if (not p.get("status") or x["values"]["Status"] == p["status"])
            and matches(x)
            and dimensions(x)
            and terms
            in " ".join(
                map(
                    str,
                    [
                        *x["values"].values(),
                        *(
                            x["extra"].get(k, "")
                            for k in (
                                "Customer",
                                "Project",
                                "Supervisor",
                                "Team",
                                "Requester",
                                "Employee",
                            )
                        ),
                    ],
                )
            ).casefold()
        ]
        visible = [x for x in filtered if view in x["tags"]]
        kind = p.get("download")
        can_export = area + ".report" in u.role.grants
        if kind:
            if not can_export:
                raise PermissionDenied()
            check(kind in ("pdf", "xlsx"), "download", "Unknown format.")
            res = export(
                view,
                [
                    {
                        k: str(v if v is not None else "—")
                        for k, v in x["values"].items()
                    }
                    for x in visible
                ],
                p.dict(),
                kind,
            )
            res["Content-Disposition"] = f'attachment; filename="{area}.{kind}"'
            record(u, area + ".export", view, filters=p.dict())
            return res
        try:
            offset = max(int(p.get("page", 1)) - 1, 0) * 10
        except ValueError:
            raise ValidationError("Invalid page.")
        return Response(
            {
                "metrics": {
                    v: sum(v in x["tags"] for x in filtered) for v in module.VIEWS
                },
                "rows": visible[offset : offset + 10],
                "states": states,
                "view": view,
                "count": len(visible),
                "forms": module.FORMS,
                "options": module.options(u),
                "today": today(),
                "export": can_export,
                "buttons": module.buttons(u),
            }
        )

    def post(self, r, area):
        module = self.module(r.user, area)
        a = r.data.get("action")
        if not isinstance(a, str) or a not in module.FORMS:
            raise PermissionDenied()
        try:
            with transaction.atomic():
                return Response({"code": module.run(r.user, a, r.data)})
        except Invalid as exc:
            raise ValidationError(exc.messages)
        except (IntegrityError, DataError) as exc:
            raise ValidationError(
                "Duplicate or invalid submission. Check references and dates."
            ) from exc
