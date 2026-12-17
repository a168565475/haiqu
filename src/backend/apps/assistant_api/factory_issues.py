"""厂长异常看板和跟踪确认。读操作不触发扫描、不消耗提醒。"""
from datetime import timedelta

from django.conf import settings
from django.db.models import Case, Count, F, Q, When
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.core.api.exceptions import Conflict
from apps.workflow.factory_selectors import OPEN, get_work, local_time, work_state
from apps.workflow.models import FactoryInspection
from . import inspection
from .factory_work import Deadline, perform_confirmed
from .inspection_types import commitment, quantity_progress
from .orders import StrictInput
from .write_actions import validated


class IssueListInput(StrictInput):
    status = serializers.ChoiceField(choices=('NEW', 'TRACKING', 'RESOLVED', 'OPEN'), default='OPEN')
    domain = serializers.ChoiceField(choices=tuple(inspection.DOMAINS), required=False)
    severity = serializers.ChoiceField(choices=inspection.LEVELS, required=False)
    task_number = serializers.CharField(max_length=50, required=False)
    attention_only = serializers.BooleanField(default=False)
    since = Deadline(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)


class TrackingInput(StrictInput):
    note = serializers.CharField(max_length=500)
    due_at = Deadline(required=False)
    work_id = serializers.UUIDField(required=False)
    promised_quantity = serializers.DecimalField(max_digits=20, decimal_places=4, required=False)
    unit = serializers.CharField(max_length=50, required=False)


class ReviewInput(StrictInput):
    note = serializers.CharField(max_length=500, required=False, default='')


def _ordered(rows):
    return rows.order_by(Case(When(severity='URGENT', then=0), When(severity='IMPORTANT', then=1), default=2),
                         F('attention_at').desc(nulls_last=True), 'first_seen_at', 'id')


def _item(issue, *, compact=False):
    data = inspection.snapshot(issue)
    if compact:
        data = {k: data[k] for k in ('task_number', 'id', 'title', 'domain', 'rule', 'severity', 'status',
                                      'attention_at', 'escalated_at', 'due_at', 'work_id', 'work_status')}
    data['checked_at'] = local_time(issue.checked_at)
    return data


def last_scan(request, warnings):
    scan = FactoryInspection.objects.filter(manager=request.employee, scope=inspection.scope_key(request)).first()
    if not scan:
        warnings.append('当前权限范围尚无已完成巡检，不能据此认定无异常。')
        return None
    warnings.extend(scan.warnings)
    if timezone.now() - scan.checked_at > timedelta(seconds=settings.FACTORY_INSPECTION_INTERVAL * 2):
        warnings.append('最新巡检已超过两个检查周期，需复核来源。')
    return scan


def summary(request, warnings):
    scan = last_scan(request, warnings)
    if not scan:
        return None
    rows = inspection.visible_issues(request).exclude(status='RESOLVED')
    counts = rows.aggregate(open=Count('pk'), tracking=Count('pk', filter=Q(status='TRACKING')),
                            attention=Count('pk', filter=Q(attention_at__isnull=False)),
                            escalated=Count('pk', filter=Q(escalated_at__isnull=False)),
                            **{level.lower(): Count('pk', filter=Q(severity=level)) for level in inspection.LEVELS})
    items = _ordered(rows.filter(attention_at__isnull=False))[:10]
    return {'checked_at': local_time(scan.checked_at), **counts, 'last_changes': scan.counters.get('changes', {}),
            'items': [_item(i, compact=True) for i in items], 'more': counts['attention'] > 10}


def read_issue(request, action, args, warnings):
    if action == 'inspection':
        return summary(request, warnings)
    if action == 'issue-detail':
        issue = inspection.get_issue(request, serializers.UUIDField().run_validation(args['id']))
        events = AuditLog.objects.filter(object_type=inspection.AUDIT_TYPE, object_id=issue.pk,
                                         after_data__scope=issue.scope).order_by('-occurred_at', '-id')
        last_scan(request, warnings)
        return {**_item(issue), 'events': [
            {'at': local_time(e.occurred_at), 'action': e.action, 'note': e.after_data.get('note', ''),
             'status': e.after_data['status'], 'due_at': e.after_data.get('due_at'),
             'source': e.after_data['source']} for e in events[:30]]}
    params = validated(IssueListInput, args)
    status, page = params.pop('status'), params.pop('page')
    attention, since = params.pop('attention_only'), params.pop('since', None)
    rows = inspection.visible_issues(request).filter(**params)
    rows = rows.exclude(status='RESOLVED') if status == 'OPEN' else rows.filter(status=status)
    if attention:
        rows = rows.filter(attention_at__isnull=False)
    if since:
        rows = rows.filter(attention_at__gt=since)
    scan = last_scan(request, warnings)
    start = (page - 1) * 20
    items = list(_ordered(rows)[start:start + 21])
    return {'items': [_item(i) for i in items[:20]], 'page': page, 'more': len(items) > 20,
            'checked_at': local_time(scan.checked_at) if scan else None}


def _link(request, issue, data, execute):
    work_id = data.get('work_id', issue.work_id)
    if not work_id:
        return None
    work = get_work(request, work_id, lock=execute)
    if 'work_id' in data:
        if work_state(work) not in OPEN:
            raise ValidationError('请选择尚未提交、未完成的工作。')
        task_id = issue.evidence.get('task_id') or issue.evidence.get('production_task_id')
        if ((task_id and str(work.production_task_id) != str(task_id))
                or (issue.task_number and (not work.production_task or work.production_task.task_number != issue.task_number))):
            raise ValidationError('跟踪工作必须属于同一张生产任务。')
        if issue.domain == 'work' and str(work_id) != issue.key:
            raise ValidationError('工作异常只能关联原工作。')
    return work


def plan_issue(request, action, pk, data, *, execute=False):
    if not inspection.enabled(request, write=True):
        raise PermissionDenied('当前连接不能处理厂长异常。')
    if execute:
        inspection.lock_manager(request)
    issue = inspection.get_issue(request, pk, lock=execute)
    if issue.status == 'RESOLVED':
        raise Conflict('该异常已销项。')
    if (action == 'track' and issue.status != 'NEW') or (action == 'update' and issue.status != 'TRACKING'):
        raise Conflict('请重新查询当前跟踪状态。')
    now = timezone.localtime()
    before = inspection.snapshot(issue)
    work = _link(request, issue, data, execute)
    warnings = []
    previous = list(inspection.visible_issues(request).filter(domain=issue.domain).exclude(status='RESOLVED'))
    checks = inspection.observe(request, issue.domain, now, previous, warnings)
    observed = checks.get((issue.rule, issue.key))
    if not observed:
        raise Conflict('当前业务来源无法核实此项，原记录保留，请检查权限或稍后再试。')
    if not observed.active and action != 'review':
        raise Conflict('业务记录显示异常已解除，请改用复核工具确认销项。')
    change = inspection.reconcile(issue, observed, now, work)
    impact = '只复核本项业务证据，保留异常。' if observed.active else '按业务凭证核实销项，不验收关联工作。'
    if action != 'review':
        due = data.get('due_at')
        if due is None and 'work_id' in data:
            due = work.task.due_at
        if action == 'track' and not due:
            raise ValidationError('开始跟踪须指定承诺时间或有截止时间的关联工作。')
        if due is not None:
            if due <= now:
                raise ValidationError('承诺时间须在未来。')
            if due != issue.due_at:
                delayed = issue.due_at and due > issue.due_at
                if delayed:
                    issue.delay_count += 1
                issue.due_at = due
                issue.escalated_at = issue.attention_at = None
                issue.severity = 'URGENT' if issue.delay_count >= 2 else observed.severity
                if delayed and issue.delay_count >= 2:
                    issue.attention_at = now
        if 'promised_quantity' in data:
            values = quantity_progress(issue.rule, issue.evidence)
            target = data['promised_quantity']
            if not values or values[2] != data['unit'] or not values[0] < target <= values[1]:
                raise ValidationError('须有同单位的可核实数量，累计承诺量应高于当前进度且不超过需求总量。')
            if issue.due_at <= now:
                raise ValidationError('请为本次数量承诺提供未来的复核时间。')
            amount = format(target, 'f').rstrip('0').rstrip('.')
            issue.evidence['commitment'] = commitment(issue.rule, issue.evidence, amount, data['unit'])
        elif due and before['due_at'] != local_time(due):
            # 单纯延期不能抹掉原先承诺的累计量。已达成后另约时间，才结束该阶段目标。
            prior_target = issue.evidence.get('commitment')
            if prior_target and prior_target['met']:
                issue.evidence.pop('commitment')
        issue.status = 'TRACKING'
        issue.work = work
        issue.work_status = work_state(work) if work else ''
        change = action.upper()
        impact = '只更新异常跟踪。到承诺时间仍未解决将升级提醒，不修改业务单据或发送员工消息。'
    issue.version += 1
    after = inspection.snapshot(issue)
    # 与本次服务器时钟相关的时间戳只在回执中给出，签名涵盖状态、证据和版本。
    for field in ('resolved_at', 'attention_at', 'escalated_at'):
        if after[field] != before[field] and after[field]:
            after[field] = '执行时'
    proposal = {'before': before, 'after': after, 'impact': impact, 'note': data['note'],
                'work_version': work.task.business_version if work else None}
    if not execute:
        return proposal

    def apply():
        event = inspection.record(issue, ('REVIEW' if action == 'review' and change == 'REFRESH' else change),
                                  before, request=request, note=data['note'])
        return {**_item(issue), 'audit_id': str(event.pk), 'executed_at': local_time(event.occurred_at)}

    return proposal, apply


def perform_issue(request, action, args, key):
    return perform_confirmed(request, action, args, key, 'factory-mcp.issue.' + inspection.scope_key(request),
                             ReviewInput if action == 'issue-review' else TrackingInput,
                             plan_issue, inspection.get_issue)
