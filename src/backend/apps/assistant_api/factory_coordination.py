"""按单号跟进目标，沿用工作安排的授权、签名确认、幂等回执和审计。"""
from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.production_tasks.dashboard import source_permissions
from apps.workflow.factory_selectors import local_time, work_state
from apps.workflow.models import FactoryCoordination
from . import coordination_selectors as queries, inspection
from .coordination_evidence import delivery_evidence
from .factory_work import Deadline, RemindInput, perform_confirmed
from .orders import StrictInput
from .write_actions import digest, preview_query, validated


def enabled(request, *, write=False):
    return (settings.FACTORY_COORDINATION_ENABLED and inspection.enabled(request, write=write)
            and source_permissions(request)[0]['tasks'])


class ListInput(StrictInput):
    status = serializers.ChoiceField(choices=('ACTIVE', 'COMPLETED', 'STOPPED'), required=False)
    task_number = serializers.CharField(max_length=50, required=False)
    attention_only = serializers.BooleanField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, required=False)


class StartInput(StrictInput):
    task_number = serializers.CharField(max_length=50)
    goal = serializers.CharField(max_length=500)
    review_at = Deadline()


class UpdateInput(RemindInput):
    review_at = Deadline()


class CloseInput(RemindInput):
    decision = serializers.ChoiceField(choices=('complete', 'stop'))


INPUTS = {'coordination-start': StartInput, 'coordination-update': UpdateInput, 'coordination-close': CloseInput}


def read_coordination(request, action, args, warnings):
    with connection.execute_wrapper(preview_query):
        if action == 'coordination-list':
            return queries.agenda(request, warnings, **validated(ListInput, args))
        if action == 'coordination-plan':
            number = serializers.CharField(max_length=50).run_validation(args['task_number'])
            task = queries.task_by_number(request, number)
            return queries.task_plan(request, task, warnings)
        case = queries.get_case(request, serializers.UUIDField().run_validation(args['id']))
        return queries.task_plan(request, case.production_task, warnings, case=case)


def summary(request, warnings):
    return queries.agenda(request, warnings, attention_only=True, limit=10)


def _plan(request, operation, pk, data, *, execute=False):
    if execute:
        inspection.lock_manager(request)
    now = timezone.localtime()
    if 'review_at' in data and data['review_at'] <= now:
        raise ValidationError({'review_at': '下次复查时间须晚于当前时间。'})
    if operation == 'start':
        task = queries.task_by_number(request, data['task_number'], lock=execute)
        if task.status == 'CANCELLED':
            raise Conflict('生产任务已取消，不能新建跟进。')
        if queries.cases(request).filter(production_task=task, status='ACTIVE').exists():
            raise Conflict('你正在跟进这张单，请查看原记录。')
        before = {}
        case = FactoryCoordination(manager=request.employee, production_task=task, goal=data['goal'])
    else:
        case = queries.get_case(request, pk, lock=execute)
        if case.status != 'ACTIVE':
            raise Conflict('跟进记录已结束，请重新查看。')
        task = case.production_task
        before = queries.snapshot(case)
        case.version += 1

    works, issues = queries.related(request, [task], lock=execute)
    works, issues = works[task.pk], issues[task.task_number]
    case.review_at = data.get('review_at')
    pending = sum(work_state(work) != 'COMPLETED' for work in works)
    warnings = []
    delivery = delivery_evidence(request, task, now, warnings)
    case.baseline = queries.signals(task, works, issues, delivery, now)
    if operation == 'close':
        if data['decision'] == 'complete':
            if pending or issues:
                raise Conflict('请先验收关联工作、复核未结异常，再确认跟进完成。')
            if queries.outstanding(request, task):
                raise Conflict('当前可见范围不足以核实全部事项，无法确认完成。')
            if delivery['state'] != 'VERIFIED':
                raise Conflict('没有足量入库的完整凭证，不能确认完成。请核实入库，或明确选择停止跟进。')
            case.status = 'COMPLETED'
        else:
            case.status = 'STOPPED'
    note = data.get('note', '')
    evidence = {'open_work': pending, 'open_issues': len(issues), 'delivery_state': delivery['state']}
    proposal = {
        'before': before, 'after': queries.snapshot(case), 'note': note,
        **evidence, 'delivery': delivery, 'warnings': warnings, 'version': digest(case.baseline),
        'impact': '仅记录本人协调进展，不改生产任务、员工工作或异常，不发消息。停止跟进不代表交付完成。',
    }
    if not execute:
        return proposal

    def apply():
        case.save()
        result = queries.snapshot(case)
        audit = write_audit_log(
            object_type=queries.AUDIT_TYPE, object_id=case.pk, action='COORDINATION_' + operation.upper(),
            actor_employee=request.employee, request=request, before_data=before,
            after_data={**result, **evidence, 'note': note, 'source': 'factory_mcp'})
        return {**result, 'audit_id': str(audit.pk), 'executed_at': local_time(audit.occurred_at)}

    return proposal, apply


def perform_coordination(request, action, args, key):
    return perform_confirmed(request, action, args, key, 'factory-mcp.coordination', INPUTS[action], _plan,
                             queries.get_case)
