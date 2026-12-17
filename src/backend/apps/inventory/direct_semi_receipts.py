"""仓库按有效生产任务直接收厂内半成品，仅返回入库表单需要的排产信息。"""
from types import SimpleNamespace

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from apps.sales_orders.presentation import specification_display
from .models import InternalReceiptStatus, InternalSemiFinishedReceipt
from .receipt_permissions import SEMI_CATEGORIES, direct_semi_links, require_direct_semi


def _color(plan):
    product = plan.product_line
    summary = dict(product_name=product.product_name_snapshot, color_name=product.color_name_snapshot,
                   color_code=product.color_code_snapshot, material=product.material_snapshot,
                   specification=product.specification_snapshot)
    summary['specification_display'] = specification_display(SimpleNamespace(
        specification_snapshot=summary['specification'], color_snapshot=summary['color_name'],
        material_snapshot=summary['material']))
    return dict(id=str(plan.pk), schedule_id=str(plan.schedule_id), task_number=plan.schedule.production_task.task_number,
                line_number=plan.line_number, planned_quantity=plan.planned_quantity, unit_name=plan.unit_name_snapshot,
                product=summary)


def direct_semi_options(request, *, search='', schedule_id=None):
    links = direct_semi_links(request)
    if schedule_id:
        links = links.filter(schedule_product__schedule_id=schedule_id)
    if search:
        links = links.filter(Q(schedule_product__schedule__production_task__task_number__icontains=search)
                             | Q(schedule_product__schedule__production_task__order_number__icontains=search))
    # 先按排产单分页，再读完整款色，避免多款任务在页尾被截断。
    ids = links.order_by('-schedule_product__schedule__created_at', 'schedule_product__schedule_id').values_list(
        'schedule_product__schedule_id', flat=True).distinct()[:100]
    rows = links.filter(schedule_product__schedule_id__in=list(ids)).select_related(
        'schedule_product__schedule__production_task', 'schedule_product__product_line'
    ).order_by('-schedule_product__schedule__created_at', 'schedule_product__schedule_id',
               'schedule_product__line_number', 'schedule_product_id')
    grouped = {}
    for link in rows:
        plan = link.schedule_product
        task = plan.schedule.production_task
        entry = grouped.setdefault(plan.schedule_id, dict(id=str(task.pk), task_number=task.task_number,
            order_number=task.order_number, choices={}))
        members = entry['choices'].setdefault(link.plan_category, {})
        members[plan.pk] = _color(plan)
    for pk, entry in grouped.items():
        choices = entry['choices']
        entry['choices'] = [dict(plan_category=category, schedule_id=str(pk),
            products=list(choices[category].values())) for category in SEMI_CATEGORIES if category in choices]
    return list(grouped.values())


def direct_semi_result(request, request_id):
    """只核对本人成功直收的原请求，避免开放整个排产或他人请求的查询权限。"""
    require_direct_semi(request)
    receipt = get_object_or_404(InternalSemiFinishedReceipt, request_id=request_id,
        status=InternalReceiptStatus.CONFIRMED, source_snapshot__warehouse_direct=True)
    if receipt.actor_employee_id != request.employee.pk:
        raise PermissionDenied('只能核对本人提交的入库结果。')
    return receipt
