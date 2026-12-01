"""用练习订单自身的领料、批准工价和报工，补足入库课的示例交仓量。"""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID, uuid4

from django.db import connection
from django.db.models import Q
from django.http import Http404, HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.inventory.assembly_receipts import load_context
from apps.inventory.internal_receipt_services import load_receipt_context
from apps.inventory.receipt_permissions import receipt_plans_for_category
from apps.material_issues.catalog_requirements import catalog_requirement_rows
from apps.material_issues.public_issue_services import public_pipe_requirement_rows
from apps.material_issues.services import create_issue, submit_issue
from .models import WageSchemeLine
from .services import create_work_report
from .training_auto_approvals import RECEIPT_PIPE_REMARK, complete_approval
from .training_database import resolve_training_actors


def _fill_reports(request, plan, worker_id, operations, needed, *, assembly=False):
    today = timezone.localdate()
    deficits = {op['work_item_id']: Decimal(needed) - Decimal(op['reported_quantity' if assembly else 'quantity'])
                for op in operations}
    scheme_lines = WageSchemeLine.objects.filter(work_item_id__in=[pk for pk, qty in deficits.items() if qty > 0],
        scheme__schedule_product=plan, scheme__status='APPROVED', status='ACTIVE',
        scheme__effective_from__lte=today).filter(
            Q(scheme__effective_to__isnull=True) | Q(scheme__effective_to__gte=today)).select_related('scheme')
    by_scheme = defaultdict(list)
    for line in scheme_lines:
        by_scheme[line.scheme].append({'scheme_line_id': line.pk, 'workshop_employee_id': worker_id,
            'quantity': deficits[str(line.work_item_id)], 'production_line': 1 if assembly else None})
    for scheme, lines in by_scheme.items():
        if not has_permission(request, 'workshop_reporting.add_workreport'):
            raise PermissionDenied('练习主管没有报工权限。')
        create_work_report(actor=request.employee, request=request, data={
            'client_request_id': uuid4(), 'schedule_product_id': plan.pk, 'scheme_id': scheme.pk,
            'scheme_revision': scheme.revision, 'production_date': today,
            'lines': lines, 'confirm_plan_completion': True,
        })


def _issue_pipe(request, seat, plan, worker_id, pipe):
    if not all(has_permission(request, code) for code in
               ('material_issues.add_materialissue', 'material_issues.submit_materialissue')):
        raise PermissionDenied('练习主管没有创建及提交领料单的权限。')
    draft = create_issue(actor_employee=request.employee, request=request, validated_data={
        'client_request_id': uuid4(), 'schedule_product_id': plan.pk, 'plan_category': 'METAL',
        'production_task_id': plan.schedule.production_task_id, 'product_line_id': plan.product_line_id,
        'workshop_id': request.employee.workshop_id, 'recipient_workshop_employee_id': worker_id,
        'issue_at': timezone.now(), 'remark': RECEIPT_PIPE_REMARK,
        'lines': [{'requirement_id': UUID(pipe['requirement_id']),
                   'requested_quantity': Decimal(pipe['conversion_snapshot']['pieces_per_bar'])}],
    })
    submit_request = HttpRequest()
    submit_request.method, submit_request.path = 'POST', request.path
    submit_request.user, submit_request.employee = request.user, request.employee
    submit_request.META['HTTP_IF_MATCH'] = etag_for_instance(draft)
    submit_issue(issue_id=draft.pk, actor_employee=request.employee, request=submit_request)
    complete_approval(seat, 'issue', draft.pk)


def _prepare_metal(request, seat, plan, worker_id):
    context = load_receipt_context(request, plan.pk, 'METAL')
    if any(int(row['can_receive']) > 0 for row in context['rows']):
        return False
    components = context['tube_basis']['components']
    candidates = [row for row in components.values() if row['basis_ready']
                  and row['required'] > row['allowance']['used']]
    # 优先使用已领的同部位原管；领料和定价选了不同的管时，再按 BOM 领一根。
    candidate = next((row for row in candidates if row['issued'] > row['allowance']['used']), None)
    if candidate is None:
        args = plan.schedule.production_task_id, plan.product_line_id
        rows = catalog_requirement_rows(*args)[0] + public_pipe_requirement_rows(*args)[0]
        stock = {row['conversion_snapshot']['component_identity']: row for row in rows
                 if row['conversion_snapshot'].get('kind') == 'PIPE'
                 and Decimal(row['max_issue_quantity']) >= Decimal(row['conversion_snapshot']['pieces_per_bar'])}
        candidate = next((row for row in candidates if row['component_identity'] in stock), None)
        if candidate is None:
            raise Conflict('找不到与本练习已批工序匹配且可备料的管件。')
        _issue_pipe(request, seat, plan, worker_id, stock[candidate['component_identity']])
    _fill_reports(request, plan, worker_id, candidate['operations'], candidate['allowance']['used'] + 1)
    if not any(int(row['can_receive']) > 0 for row in load_receipt_context(request, plan.pk, 'METAL')['rows']):
        raise Conflict('练习备料后仍没有可交仓的金工部位，请核对工价和原管来源。')
    return True


def ensure_receipt_ready(request, seat, course):
    """由练习准备接口在事务和课程锁内调用，实际入库仍由主管提交。"""
    workshop = seat['workshop']
    if (connection.settings_dict['NAME'] != seat['database'] or seat['role'] != 'director'
            or course not in {'SEWING': ('semi', 'cutting-receipt'), 'METAL': ('semi',),
                              'ASSEMBLY': ('finished',)}.get(workshop, ())):
        raise Http404
    actors = resolve_training_actors(workshop)
    if str(request.user.pk) != str(actors['director']['userId']):
        raise PermissionDenied('需要本人进入车间练习。')
    if workshop == 'SEWING':
        # 车缝和裁剪按 BOM 的剩余订单用量交仓，不要求先有投入或报工。
        return False
    plan = get_object_or_404(receipt_plans_for_category(request, workshop),
                             schedule__production_task__task_number=seat['taskNumber'])
    worker_id = UUID(actors['reporter-d']['employeeId'])
    if workshop == 'METAL':
        return _prepare_metal(request, seat, plan, worker_id)
    _, _, values, _ = load_context(request, plan.pk)
    sample_quantity = 2 if seat['device'] == 'desktop' else 1
    if values['remaining_receivable'] >= sample_quantity:
        return False
    if not values['reporting_basis_ready'] or values['order_maximum'] < values['received_total'] + sample_quantity:
        raise Conflict('当前练习缺少有效装配工价或订单剩余额度。')
    _fill_reports(request, plan, worker_id, values['reporting_operations'],
                  values['received_total'] + sample_quantity, assembly=True)
    if load_context(request, plan.pk)[2]['remaining_receivable'] < sample_quantity:
        raise Conflict('练习报工后装配可交仓数量仍不足。')
    return True
