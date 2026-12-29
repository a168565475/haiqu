"""登记拉货：从丝印厂拉走送车缝。发料这个入口按哪一条权限办，在这里定。"""
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission

from ..tube_selectors import DISPATCH_PERMISSION, PICKUP_PERMISSION


def _from_printer_only(batch):
    return (batch.get('source_kind') == 'PROCESSOR'
            and not any(batch.get(key) for key in ('zone_id', 'materials', 'lines')))


def is_pickup_only(data):
    """每一批都是从加工厂直接拉走，不动仓库、不带辅料。序列化器也挡，这里再查一遍，不靠它。"""
    if data.get('materials'):
        return False
    if 'products' in data:
        batches = [batch for product in data['products'] for batch in product['batches']]
    else:
        batches = data.get('batches', [data])
    return bool(batches) and all(_from_printer_only(batch) for batch in batches)


def dispatch_permission(request, data):
    """有发料权限的走原来的路；只有拉货权限的，只放行登记拉货。"""
    if has_permission(request, DISPATCH_PERMISSION):
        return DISPATCH_PERMISSION
    if has_permission(request, PICKUP_PERMISSION) and is_pickup_only(data):
        return PICKUP_PERMISSION
    raise PermissionDenied('当前账号只能登记从丝印厂拉走送车缝。')
