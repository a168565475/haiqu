"""仓库委外读取按实际操作授权取并集，不借查看权限扩大操作范围。"""
from django.db.models import Q
from rest_framework import serializers

from apps.access_control import module_policy
from apps.access_control.resource_scopes import filter_crafts
from apps.core.api.permissions import BusinessActionPermission

from .models import TubeOutsourcingOrder
from .tube_selectors import DISPATCH_PERMISSION, RETURN_PERMISSION, saved_orders_for_permission


WAREHOUSE_PERMISSIONS = (DISPATCH_PERMISSION, RETURN_PERMISSION)


def warehouse_stage(request):
    value = getattr(request, 'query_params', {}).get('warehouse_stage')
    if value is None:
        return None
    return serializers.ChoiceField(choices=['all']).run_validation(value)


def warehouse_read_permission(request, view):
    if view.action not in getattr(view, 'warehouse_read_actions', ()) or not warehouse_stage(request):
        return None
    permissions = getattr(view, 'warehouse_read_permissions', WAREHOUSE_PERMISSIONS)
    return any(module_policy.has_permission(request, permission) for permission in permissions)


class WarehouseActionReadPermission(BusinessActionPermission):
    def has_permission(self, request, view):
        allowed = warehouse_read_permission(request, view)
        return super().has_permission(request, view) if allowed is None else allowed


def warehouse_tube_orders(request, permission=None):
    permissions = (permission,) if permission else (DISPATCH_PERMISSION, RETURN_PERMISSION)
    allowed = Q(pk__in=[])
    for code in permissions:
        if module_policy.has_permission(request, code):
            scoped = saved_orders_for_permission(request, code)
            allowed |= Q(pk__in=scoped.values('pk'))
    return TubeOutsourcingOrder.objects.filter(allowed).exclude(source_snapshot__contains={
        'sewing_part_assignments': {'has_external': False}})


def warehouse_crafts(request, crafts):
    allowed = Q(pk__in=[])
    for code in WAREHOUSE_PERMISSIONS:
        if module_policy.has_permission(request, code):
            scoped = filter_crafts(crafts, request, code, 'pk')
            allowed |= Q(pk__in=scoped.values('pk'))
    return crafts.filter(allowed)
