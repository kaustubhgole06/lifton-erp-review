"""Read-only operational lookups, separate from catalog CRUD."""

from .catalog import require, scope
from .masters import Contractor, Customer, Lift, LiftType, Material, Project, Site, Unit


def references(u, model):
    if (
        model
        not in (Lift, Material, Contractor, Customer, Project, Site, Unit, LiftType)
        or "shared.references" not in u.role.grants
    ):
        return scope(u, model)
    if u.role.global_scope and not u.role.own_branch:
        return model.objects.order_by("pk")
    if not u.branch_id:
        return model.objects.none()
    return model.objects.filter(branch_id=u.branch_id).order_by("pk")


def directory(u):
    require(u, "shared.references")
    result = {}
    for cls in (Customer, Project, Site, Lift, Material, Unit, Contractor, LiftType):
        result[cls.__name__] = [
            {"id": x.pk, "name": x.name, "code": x.code, "branch": x.branch_id}
            for x in references(u, cls).filter(active=True, branch__active=True)
        ]
    return result
