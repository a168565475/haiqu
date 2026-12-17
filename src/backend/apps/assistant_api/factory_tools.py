"""厂长工具直接调用看板查询和受控写入服务。"""
from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.access_control.sales_policy import access_for
from apps.outsourcing.tube_selectors import CREATE_PERMISSION
from apps.production_tasks.dashboard import source_permissions
from apps.workflow.factory_access import is_manager
from apps.workflow.factory_selectors import work_summary

from . import brief, factory_analysis, factory_coordination, factory_issues, inspection, orders
from .factory_schemas import (
    ANALYSIS_READS, COORDINATION_OPERATIONS, COORDINATION_READS, ISSUE_OPERATIONS, ISSUE_READS, LIGHT,
    READS, WORK_OPERATIONS, WORK_READS, catalog,
)
from .factory_sections import available, logger, read_section
from .factory_work import perform_work, read_work
from .follow_up import LightActionInput, can_review, handle_action
from .models import ACT, PLAN_CREATE, READ
from .write_actions import WriteInput, perform, validated
from .write_catalog import OPERATIONS


def _visible_reads(request):
    permissions, _ = source_permissions(request)
    actions = {'me', 'daily-brief', 'action-items'}
    if permissions['tasks']:
        actions.update({'overview', 'delivery-risks', 'production-progress', 'task-detail'})
    if (permissions['tasks'] or has_permission(request, brief.VIEW_PERMISSION)
            or has_permission(request, brief.PACKAGING_PERMISSION)):
        actions.add('material-shortages')
    if permissions['outsourcing']:
        actions.add('outsourcing-status')
    if permissions['reports'] or has_permission(request, 'attendance.view_attendance'):
        actions.add('workforce-today')
    if is_manager(request):
        actions.update(WORK_READS)
    if inspection.enabled(request):
        actions.update(ISSUE_READS)
    if factory_coordination.enabled(request):
        actions.update(COORDINATION_READS)
    if factory_analysis.enabled(request) and permissions['tasks']:
        actions.update(ANALYSIS_READS)
        if not permissions['outsourcing']:
            actions.discard('outsourcing-performance')
        if not all(permissions[name] for name in ('schedules', 'workshop', 'reports')):
            actions.difference_update(('workshop-load', 'bottlenecks'))
    return actions


def _can_write(request, action):
    if ACT not in request.auth.scopes:
        return False
    if action == 'tube-create':
        return has_permission(request, CREATE_PERMISSION) or has_permission(request, PLAN_CREATE)
    if action in COORDINATION_OPERATIONS:
        return factory_coordination.enabled(request, write=True)
    if action in WORK_OPERATIONS:
        return is_manager(request, write=True)
    if action in ISSUE_OPERATIONS:
        return inspection.enabled(request, write=True)
    enabled = settings.ASSISTANT_FACTORY_WRITE_OPERATIONS
    if action not in enabled and '*' not in enabled:
        return False
    if action in LIGHT:
        return can_review(request)
    permission, _ = OPERATIONS[action]
    return has_permission(request, permission) and (action != 'sample-review' or can_review(request))


def definitions(request):
    readable = _visible_reads(request) if READ in request.auth.scopes else set()
    tools = []
    for action, spec, _ in catalog().values():
        allowed = action in readable if action in READS else _can_write(request, action)
        if allowed:
            tools.append(spec)
    return tools


def _identity(request):
    access = access_for(request)
    permissions = (brief.TASK, 'production_scheduling.view_productionschedule',
                   'material_issues.view_materialissue', brief.REPORT, 'outsourcing.view_outsourcingorder',
                   CREATE_PERMISSION, PLAN_CREATE, 'attendance.view_attendance', 'samples.review_sample_application')
    scopes = {}
    for code in permissions:
        grant = access['actions'].get(code, {})
        scopes[code] = {
            'allowed': has_permission(request, code), 'scopes': grant.get('scopes', []),
            'resources': [source for source in grant.get('sources', []) if source.get('resource_ids')],
        }
    return {'employee': request.employee.display_name, 'role': request.auth.role.role_code,
            'roles': access['roles'], 'scopes': request.auth.scopes, 'data_range': scopes}


def _result(data, warnings=(), links=None, *, status=200):
    return {'status': status, 'generated_at': timezone.now(), 'timezone': timezone.get_current_timezone_name(),
            'data': data, 'warnings': list(warnings), 'links': links or {}}


def _read(request, action, args):
    if action == 'me':
        return _result(_identity(request))
    if action in COORDINATION_READS:
        warnings = []
        data = available('厂长工作协调', warnings,
                         lambda: factory_coordination.read_coordination(request, action, args, warnings))
        return _result(data, warnings)
    if action in ANALYSIS_READS:
        data, warnings = factory_analysis.read_analysis(request, action, args)
        return _result(data, warnings)
    if action in ISSUE_READS:
        warnings = []
        data = available('厂长巡检', warnings, lambda: factory_issues.read_issue(request, action, args, warnings))
        return _result(data, warnings)
    if action in WORK_READS:
        return _result(read_work(request, action, args))
    pk = serializers.UUIDField().run_validation(args.pop('id')) if 'id' in args else None
    try:
        if action == 'daily-brief':
            data, warnings, links = brief.daily_brief(request)
        else:
            data, warnings, links = read_section(request, action, args, pk)
    except DatabaseError as exc:
        logger.warning('section=%s error=%s', action, type(exc).__name__)
        return _result(None, ['来源数据暂不可用。'])
    if (data is not None and action in ('daily-brief', 'overview', 'action-items')
            and not args.get('remind_only') and is_manager(request)):
        data['work_summary'] = available('厂长工作安排', warnings,
                                         lambda: work_summary(request, include_items=action != 'overview'))
        links.update(work_list='factory_work_list', work_detail='factory_work_detail')
    if data is not None and action == 'daily-brief' and inspection.enabled(request):
        data['inspection'] = available('厂长巡检', warnings, lambda: factory_issues.summary(request, warnings))
        links.update(inspection='factory_inspection', issues='factory_issue_list')
    if data is not None and action == 'daily-brief' and factory_coordination.enabled(request):
        data['coordination'] = available('厂长工作协调', warnings, lambda: factory_coordination.summary(request, warnings))
        links.update(coordination='factory_coordination_list', coordination_detail='factory_coordination_detail')
    return _result(data, warnings, links)


def _tube_create(request, args, key):
    if args.pop('phase') == 'preview':
        order = validated(orders.PlanInput, args['order'])
        return _result(orders.preview(request, order, key))
    form = validated(orders.ConfirmInput, args)
    order, created = orders.confirm(request, form, key)
    return _result({
        'order_number': order.public_order_number, 'id': str(order.pk), 'is_plan': True,
        'created': created, 'applied': True, 'replayed': not created,
    }, links={'order': f'/workshop/outsourcing/tube/{order.pk}'}, status=201 if created else 200)


def call_tool(request, name, arguments):
    if name not in catalog():
        raise NotFound('厂长工具不存在。')
    action, _, validator = catalog()[name]
    if action in READS:
        if READ not in request.auth.scopes or action not in _visible_reads(request):
            raise PermissionDenied('本人没有该查询权限。')
    elif not _can_write(request, action):
        raise PermissionDenied('该操作未开放，或本人没有相应的 ERP 操作权限。')

    error = next(validator.iter_errors(arguments), None)
    if error:
        path = '.'.join(map(str, error.absolute_path)) or 'arguments'
        if error.validator == 'required':
            missing = ', '.join(key for key in error.validator_value if key not in error.instance)
            raise ValidationError({path: f'缺少必填参数 {missing}。'})
        raise ValidationError({path: '请核对工具参数、格式和确认步骤。'})

    args = dict(arguments)
    if action in READS:
        return _read(request, action, args)
    key = args.pop('idempotency_key')
    if action == 'tube-create':
        return _tube_create(request, args, key)
    if action in ISSUE_OPERATIONS:
        return _result(factory_issues.perform_issue(request, action, args, key))
    if action in WORK_OPERATIONS or action == 'work-ask':
        return _result(perform_work(request, action, args, key))
    if action in COORDINATION_OPERATIONS:
        return _result(factory_coordination.perform_coordination(request, action, args, key))
    pk = serializers.UUIDField().run_validation(args.pop('id'))
    if action in LIGHT:
        form = validated(LightActionInput, args, context={'action': action})
        return _result(handle_action(request, pk, action, form, key))
    return _result(perform(request, action, pk, validated(WriteInput, args), key))
