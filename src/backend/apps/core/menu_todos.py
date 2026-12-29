"""菜单角标：每个菜单里等着当前账号去办的有多少，口径和点进去的列表一致，办完就会变少。

键名就是前端菜单的 key。没有权限的菜单不返回；某一项算不出来时只少这一项，不影响其他菜单。
"""
import logging

from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.access_control.module_policy import has_permission


logger = logging.getLogger(__name__)


def _purchase_inbounds(request, today):
    from apps.inventory.warehouse_workbench_internal import available
    from apps.inventory.warehouse_workbench_internal_purchase import waiting_inbound_ids

    if available(request, 'purchase'):
        return len(waiting_inbound_ids(request))


def _quality_checks(request, today):
    from apps.inventory.purchase_receipt_records import purchase_receipt_scope, receipt_record_permissions
    from apps.outsourcing.quality_services import QUALITY_CONFIRM, quality_schema_ready, scoped_quality_receipts

    counts = []
    if has_permission(request, 'inventory.quality_confirm_material'):
        records, _, _ = purchase_receipt_scope(request, receipt_record_permissions(request))
        counts.append(records.filter(status='PENDING_QUALITY').count())
    if has_permission(request, QUALITY_CONFIRM) and quality_schema_ready():
        counts.append(scoped_quality_receipts(request, QUALITY_CONFIRM).filter(status='PENDING').count())
    return sum(counts) if counts else None


def _warehouse_outsourcing(request, today):
    from apps.inventory.warehouse_workbench_external import waiting_order_ids

    ids = waiting_order_ids(request)
    return None if ids is None else len(ids)


def _material_issues(request, today):
    from apps.inventory.warehouse_workbench_internal import ISSUE, REVIEW, available
    from apps.material_issues.selectors import accessible_material_issues

    if available(request, 'issue'):
        reviewable = accessible_material_issues(request, REVIEW).order_by().values('pk')
        return accessible_material_issues(request, ISSUE).filter(
            pk__in=reviewable, status='PENDING_REVIEW', assembly_root__isnull=True).count()


def _semi_receipts(request, today):
    from apps.inventory.warehouse_workbench_internal import receipt_page

    return receipt_page(request, 'PENDING', 0, 0)[0].get('semi')


def _purchase_tasks(request):
    from apps.procurement.tracking_permissions import VIEW_PERMISSION, accessible_tracking_task_ids

    return accessible_tracking_task_ids(request) if has_permission(request, VIEW_PERMISSION) else None


def _purchases_to_order(request, today):
    from apps.procurement.task_order_selectors import task_order_states, todo_task_ids
    from apps.production_tasks.selectors import accessible_production_tasks

    if has_permission(request, 'procurement.view_purchaseorder'):
        return len(todo_task_ids(task_order_states(accessible_production_tasks(request).filter(
            archived_at__isnull=True).order_by().values_list('pk', flat=True))))


def _overdue_purchases(request, today):
    from apps.procurement.workbench import arrival_queues

    tasks = _purchase_tasks(request)
    return None if tasks is None else len(arrival_queues(tasks, today)[0]['overdue'])


def _late_plans(request, today):
    from apps.production_tasks.director_workbench import late_plan_tasks

    return {category: len(tasks) for category, tasks in late_plan_tasks(request, today).items()} or None


def _unordered_outsourcing(request, today):
    """该开还没开的外协单，车缝、丝印分开；开不了丝印单的人只有车缝。"""
    from apps.access_control.module_operations import CUT_PIECE_PRINTING
    from apps.outsourcing.api.sewing_workbench import SewingWorkbenchPermission
    from apps.outsourcing.printing_todos import unordered_printing_tasks
    from apps.outsourcing.sewing_workbench import unordered_tasks
    from apps.outsourcing.tube_selectors import require_tube_feature

    found = {}
    if SewingWorkbenchPermission().has_permission(request, None):
        found['SEWING'] = unordered_tasks
    if has_permission(request, CUT_PIECE_PRINTING):
        found['SCREEN_PRINTING'] = unordered_printing_tasks
    if found:
        require_tube_feature()
    return {code: tasks(request, today)['late'] for code, tasks in found.items()} or None


def _letters_to_review(request, today):
    from apps.outreach.workbench import review_total

    if request.user.has_perm('outreach.view_sequence'):
        return review_total(employee=request.employee, see_all=request.user.has_perm('outreach.review_all_sequences'))


# 分开给数字的菜单，在返回里叫什么
PARTS = {'workshop-internal-plan': 'plans', 'workshop-outsourcing': 'outsourcing'}
SOURCES = {
    'purchase-inbounds': _purchase_inbounds,
    'purchase-receipt-records': _quality_checks,
    'warehouse-outsourcing': _warehouse_outsourcing,
    'material-issues': _material_issues,
    'semi-receipt-records': _semi_receipts,
    'purchase-orders': _purchases_to_order,
    'purchase-tracking': _overdue_purchases,
    'workshop-internal-plan': _late_plans,
    'workshop-outsourcing': _unordered_outsourcing,
    'outreach-sequences': _letters_to_review,
}


def menu_todos(request):
    """counts 按菜单给数字；plans 把作业计划按车间计划分开，outsourcing 把该开的外协单按工艺分开，页面里要用。"""
    today = timezone.localdate()
    counts, parts = {}, {name: {} for name in PARTS.values()}
    for key, source in SOURCES.items():
        try:
            value = source(request, today)
        except APIException:  # 岗位不符、功能未启用等，等于这个菜单没有要办的
            continue
        except Exception:
            logger.exception('菜单角标 %s 计算失败', key)
            continue
        if isinstance(value, dict):
            parts[PARTS[key]], value = value, sum(value.values())
        if value is not None:
            counts[key] = value
    return {'counts': counts, **parts}
