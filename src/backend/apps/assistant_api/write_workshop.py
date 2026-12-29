from copy import copy
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.organizations.models import Employee
from apps.workshop_reporting import punch_reports as punch
from apps.workshop_reporting.api.punch_reports import PendingConfirmation, PendingGroupConfirmation
from apps.workshop_reporting.api.employee_assignments import AssignmentWrite
from apps.workshop_reporting.employee_assignment_selectors import assignments_for_category
from apps.workshop_reporting.employee_assignment_services import (
    adjust_employee_assignments, assignment_etag, require_assignment_access, MANAGE_PERMISSION, VIEW_PERMISSION,
)
from apps.workshop_reporting.selectors import allowed_workshop_ids
from .write_actions import BoundAction, fields, validated


def bind_punch(request, action, pk, params, request_id):
    group = action in ('punch-group', 'punch-submit')  # 后一个是站内智能体的卡，办的是同一件事
    data = validated(PendingGroupConfirmation if group else PendingConfirmation, params)
    source = punch.visible_pending(request)
    if group:
        source = source.filter(**{punch.TASK_ID: pk}, work_date=data['date'], pk__in=data['row_ids'])
    else:
        source = source.filter(pk=pk)
    rows = list(punch.pending_details(source.select_for_update(of=('self',))).order_by('pk'))
    if not rows or (group and len(rows) != len(data['row_ids'])):
        raise PermissionDenied('没有可操作的待核明细。')
    allowed = punch.confirmable_workshops(request)
    if allowed is not None and any(r.scheme_line.scheme.workshop_id not in allowed for r in rows):
        raise PermissionDenied('没有该车间的报工确认权限。')
    scoped = copy(request)
    tag = punch.group_etag(rows) if group else etag_for_instance(rows[0])
    scoped.headers = {**request.headers, 'If-Match': tag}
    before = {'task_number': rows[0].current_task_number, 'rows': [
        {'id': str(r.pk), 'employee': r.employee.display_name, 'quantity': r.quantity, 'work_date': str(r.work_date),
         'work_item': r.display_name, 'unit': r.unit, 'confirmed': bool(r.confirmed_at)} for r in rows]}

    def run(*, preview):
        if any(r.confirmed_at for r in rows):
            raise Conflict('所选打卡已经确认。')
        if group:
            result = punch.confirm_punch_group(scoped, pk, **data, preview=preview)
            reports = result['reports']
        else:
            result = punch.confirm_punch_row(scoped, pk, **data, preview=preview)
            reports = [result['report_id']] if result['report_id'] else []
        return {'status': 'CONFIRMED', 'row_count': len(rows), 'reports': reports}

    return BoundAction(tag, before, run, '按原打卡数量核实，正数量生成报工；本接口不提供撤销。')


def bind_assignment(request, action, pk, params, request_id):
    fields(params, ['category', 'add', 'remove'])
    category = params.get('category')
    from apps.workshop_config.models import PlanCategory
    if not isinstance(category, str) or category not in PlanCategory.values:
        raise ValidationError({'category': '车间类别无效。'})
    require_assignment_access(request, category, manage=True)
    from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
    employees = Employee.objects.filter(status='ACTIVE', archived_at=None, workshop__name=PLAN_WORKSHOP_NAMES[category])
    if request.employee.workshop_id:
        employees = employees.filter(workshop_id=request.employee.workshop_id)
    for permission in (VIEW_PERMISSION, MANAGE_PERMISSION):
        ids = allowed_workshop_ids(request, for_work_reports=True, permission=permission)
        if ids is not None:
            employees = employees.filter(workshop_id__in=ids)
    employee = employees.filter(pk=pk).first()
    if not employee:
        raise PermissionDenied('员工不在可调整的车间内。')
    current = list(assignments_for_category(category).filter(employee_id=pk))
    tag = assignment_etag(pk, category, current)
    edits = {'employee_id': str(pk), 'etag': tag, 'add': params.get('add', []), 'remove': params.get('remove', [])}
    data = validated(AssignmentWrite, {'category': category, 'changes': [edits]})
    change = data['changes'][0]
    if len(change['add']) + len(change['remove']) != 1:
        raise ValidationError('每次只能调整一名员工的一道工序。')
    for key in ('add', 'remove'):
        for item in edits[key]:
            fields(item, ['schedule_product_id', 'work_item_id', 'production_line'] if key == 'add' else ['schedule_product_id', 'work_item_id'])
    scoped = copy(request)
    scoped.headers = {**request.headers, 'If-Match': tag}
    before = {'employee': employee.display_name, 'assignments': [
        {'schedule_product_id': str(r.schedule_product_id), 'work_item_id': str(r.work_item_id), 'production_line': r.production_line}
        for r in sorted(current, key=lambda r: r.pk) if any(r.schedule_product_id == i['schedule_product_id'] and
        r.work_item_id == i['work_item_id'] for i in change['add'] + change['remove'])]}

    def run(*, preview):
        adjust_employee_assignments(scoped, **data, preview=preview)
        return {'employee_id': str(pk), 'add': edits['add'], 'remove': edits['remove']}

    return BoundAction(tag, before, run, '调整单名员工的一项派工；可按同样流程重新调整。')
