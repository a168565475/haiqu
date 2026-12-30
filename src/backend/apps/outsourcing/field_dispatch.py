"""手机上登记发料：没有发料权限的人能发什么、各要哪一条权限，都在这里定。

登记拉货只管从丝印厂拉走送车缝，裁床发料只管裁床直接发给车缝厂；动仓库、带辅料、发部位的都要发料权限。
"""
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission

from .source_access import NARROW_PERMISSIONS, allowed_source_kinds
from .tube_selectors import CUT_DISPATCH_PERMISSION, DISPATCH_PERMISSION, PICKUP_PERMISSION, saved_orders_for_permission


ALLOWED = {PICKUP_PERMISSION: '从丝印厂拉走送车缝', CUT_DISPATCH_PERMISSION: '裁床直接发给车缝厂的裁片'}


def held_permission(request, narrow):
    """按哪一条权限办：有发料权限的按发料，只有 narrow 这一条的按它，都没有是 None。"""
    return next((code for code in (DISPATCH_PERMISSION, narrow) if has_permission(request, code)), None)


def _narrow_permissions(data):
    """这次发料要哪几条窄权限；窄权限办不了的（动仓库、带辅料、发部位、别的来源）是空。序列化器也挡，这里不靠它。"""
    if 'products' in data:
        batches = [batch for product in data['products'] for batch in product['batches']]
    else:
        batches = data.get('batches', [data])
    if data.get('materials') or any(batch.get(key) for batch in batches for key in ('zone_id', 'materials', 'lines')):
        return []
    kinds = {batch.get('source_kind') for batch in batches}
    return [code for kind, code in NARROW_PERMISSIONS.items() if kind in kinds] if kinds <= NARROW_PERMISSIONS.keys() else []


def dispatch_permission(request, data):
    """有发料权限的走原来的路；没有的，每一批都在他的窄权限里才放行。"""
    if has_permission(request, DISPATCH_PERMISSION):
        return DISPATCH_PERMISSION
    held = [code for code in ALLOWED if has_permission(request, code)]
    needed = _narrow_permissions(data)
    if needed and set(needed) <= set(held):
        return needed[0]
    raise PermissionDenied(f"当前账号只能登记{'，或'.join(ALLOWED[code] for code in held)}。")


def batch_permission(permission, source_kind):
    """一次里可以又有丝印厂的、又有裁床的：用窄权限办时，每一批按自己那种来源的那一条办。"""
    return permission if permission == DISPATCH_PERMISSION else NARROW_PERMISSIONS[source_kind]


def can_dispatch_cut(order, request):
    """这张车缝单上能不能登记裁床发料：没取消、有外厂做的部位，他的权限又管得到这张单和裁床这个来源。"""
    permission = held_permission(request, CUT_DISPATCH_PERMISSION)
    return bool(permission and order.is_plan and order.status != 'CANCELLED' and order.source_snapshot.get('sewing_inputs')
                and order.source_snapshot.get('sewing_part_assignments', {}).get('has_external', True)
                and 'CUTTING' in allowed_source_kinds(request, permission)
                and saved_orders_for_permission(request, permission).filter(pk=order.pk).exists())
