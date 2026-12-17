"""厂长巡检。业务来源只读，异常的建立、复核和升级独立于原单状态。"""
from collections import Counter, defaultdict
from datetime import timedelta
import json

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import CharField, Q
from django.db.models.functions import Cast
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control.sales_policy import access_for
from apps.core.audit import write_audit_log
from apps.workflow.factory_access import is_manager, manager_work, production_tasks
from apps.workflow.factory_selectors import local_time, work_state
from apps.workflow.models import FactoryInspection, FactoryIssue
from apps.workshop_reporting.selectors import allowed_workshop_ids
from .factory_sections import available
from .inspection_notices import notify_manager
from .inspection_types import commitment
from .write_actions import digest, preview_query

LEVELS = ('URGENT', 'IMPORTANT', 'NORMAL')
DOMAINS = {'production': '交期与生产', 'materials': '物料', 'outsourcing': '外发',
           'people': '人员报工与审批', 'work': '工作安排'}
AUDIT_TYPE = 'FACTORY_ISSUE'


def enabled(request, *, write=False):
    return (settings.FACTORY_INSPECTION_ENABLED and getattr(request, 'factory_connection', None) != 'reader'
            and is_manager(request, write=write))


def scope_key(request):
    if not hasattr(request, '_inspection_scope'):
        workshops = allowed_workshop_ids(request, for_work_reports=True, permission='workshop_reporting.view_workreport')
        request._inspection_scope = digest([request.user.pk, access_for(request)['version'],
                                            None if workshops is None else sorted(map(str, workshops))])
    return request._inspection_scope


def visible_issues(request):
    if not enabled(request):
        raise PermissionDenied('当前连接没有厂长巡检权限。')
    rows = FactoryIssue.objects.filter(manager=request.employee, scope=scope_key(request))
    works = manager_work(request).values('pk')
    tasks = production_tasks(request).values('task_number')
    rows = rows.filter(Q(work=None) | Q(work_id__in=works)).filter(Q(task_number='') | Q(task_number__in=tasks))
    return rows.filter(~Q(domain='work') | Q(key__in=works.annotate(code=Cast('pk', CharField())).values('code')))


def get_issue(request, pk, *, lock=False):
    rows = visible_issues(request)
    if lock:
        rows = rows.select_for_update()
    try:
        return rows.get(pk=pk)
    except FactoryIssue.DoesNotExist as exc:
        raise NotFound('异常不存在或已不在本人范围内。') from exc


def _detectors():
    from . import inspection_materials, inspection_people, inspection_production
    from .inspection_external import inspect_outsourcing, inspect_work
    return {'production': inspection_production.inspect, 'materials': inspection_materials.inspect,
            'people': inspection_people.inspect, 'outsourcing': inspect_outsourcing, 'work': inspect_work}


def observe(request, domain, now, previous, warnings):
    detector = _detectors()[domain]

    def read():
        with connection.execute_wrapper(preview_query):
            return detector(request, now, previous)

    result = available(DOMAINS[domain], warnings, read)
    if result is None:
        return {}
    observations, notes = result
    warnings.extend(notes)
    found = {}
    for item in observations:
        identity = (item.rule, item.key)
        if identity in found and item != found[identity]:
            raise ValueError(f'{domain} 巡检来源有重复且不一致的业务标识')
        found[identity] = item
    return found


def snapshot(issue):
    return {'id': str(issue.pk), 'domain': issue.domain, 'rule': issue.rule, 'title': issue.title,
            'task_number': issue.task_number, 'href': issue.href, 'severity': issue.severity,
            'status': issue.status, 'version': issue.version, 'evidence': issue.evidence,
            'first_seen_at': local_time(issue.first_seen_at), 'attention_at': local_time(issue.attention_at),
            'due_at': local_time(issue.due_at), 'resolved_at': local_time(issue.resolved_at),
            'escalated_at': local_time(issue.escalated_at), 'delay_count': issue.delay_count,
            'work_id': str(issue.work_id) if issue.work_id else None, 'work_status': issue.work_status}


def record(issue, action, before, *, request=None, note=''):
    issue.save()
    return write_audit_log(
        object_type=AUDIT_TYPE, object_id=issue.pk, action=action,
        actor_employee=request.employee if request else None, request=request, before_data=before,
        after_data={**snapshot(issue), 'scope': issue.scope, 'note': note,
                    'source': 'factory_mcp' if request else 'factory_inspection'})


def reconcile(issue, item, now, work=None):
    """只接收明确观测。对按时跟踪的项静默，超时或员工已提交而业务仍异常时重新提醒。"""
    fresh = issue._state.adding
    reopened = issue.status == 'RESOLVED' and item.active
    before_level = issue.severity
    promised = issue.evidence.get('commitment') if not (fresh or reopened) else None
    occurrences = issue.evidence.get('occurrences', 1)
    issue.checked_at = now
    issue.evidence = json.loads(json.dumps(item.evidence, cls=DjangoJSONEncoder))
    issue.title, issue.task_number, issue.href = item.title, item.task_number or '', item.href or ''
    issue.severity = item.severity
    if item.rule == 'STAGE_DELAY':
        issue.evidence['occurrences'] = occurrences + int(reopened)
        if item.active and issue.evidence['occurrences'] >= 2:
            issue.title = '同一工序再次落后 · ' + item.title
            issue.severity = 'URGENT'
    if promised:
        issue.evidence['commitment'] = commitment(issue.rule, issue.evidence, promised['target'], promised['unit'])
    if not item.active:
        issue.status, issue.resolved_at, issue.attention_at = 'RESOLVED', now, None
        return 'RESOLVE'
    if fresh or reopened:
        issue.status, issue.first_seen_at, issue.attention_at = 'NEW', now, now
        issue.work, issue.work_status, issue.delay_count = None, '', 0
        issue.due_at = issue.resolved_at = issue.escalated_at = None
        return 'REOPEN' if reopened else 'DETECT'
    mismatch = False
    if work:
        status = work_state(work)
        mismatch = status in ('SUBMITTED', 'COMPLETED') and issue.work_status not in ('SUBMITTED', 'COMPLETED')
        issue.work_status = status
    cutoff = issue.due_at or issue.first_seen_at + timedelta(hours=settings.FACTORY_INSPECTION_ESCALATE_HOURS)
    if promised and issue.evidence['commitment']['met'] and issue.due_at and now >= issue.due_at:
        # 一阶段累计量已达标仍须跟完整单。只提醒一次，等待厂长给出新的承诺。
        if not promised.get('reviewed'):
            issue.attention_at = now
            issue.escalated_at = None
            issue.evidence['commitment']['reviewed'] = True
            return 'TARGET_MET'
        issue.evidence['commitment']['reviewed'] = True
        cutoff = issue.due_at + timedelta(hours=settings.FACTORY_INSPECTION_ESCALATE_HOURS)
    if not issue.escalated_at and now >= cutoff:
        issue.escalated_at = issue.attention_at = now
        issue.severity = 'URGENT'
        return 'ESCALATE'
    if issue.escalated_at or issue.delay_count >= 2:
        issue.severity = 'URGENT'
    if mismatch:
        issue.attention_at = now
        return 'MISMATCH'
    if issue.status == 'NEW' and LEVELS.index(issue.severity) < LEVELS.index(before_level):
        issue.attention_at = now
        return 'RAISE'
    return 'REFRESH'


def _save_observations(request, observed, now, warnings):
    scope = scope_key(request)
    rows = FactoryIssue.objects.filter(manager=request.employee)
    existing = {(i.domain, i.rule, i.key): i for i in rows.filter(
        ~Q(status='RESOLVED') | Q(key__in=[k for _, _, k in observed]))}
    works = {w.pk: w for w in manager_work(request).filter(
        pk__in=[i.work_id for i in existing.values() if i.work_id]).select_related('task')}
    changes, unchanged = Counter(), []
    for (domain, rule, key), item in observed.items():
        issue = existing.get((domain, rule, key))
        if not item.active and (not issue or issue.status == 'RESOLVED'):
            continue
        if not issue:
            issue = FactoryIssue(manager=request.employee, domain=domain, rule=rule, key=key)
        new = issue._state.adding
        before = {} if new else snapshot(issue)
        scope_changed = issue.scope != scope
        if scope_changed and not new:
            if not item.active:
                continue
            # 权限范围变化后只展示新范围复核过的证据，不继承旧范围的关联和备注。
            issue.status = 'RESOLVED'
            issue.evidence = {}
        issue.scope = scope
        action = reconcile(issue, item, now, works.get(issue.work_id))
        if not new and not scope_changed and before == snapshot(issue):
            unchanged.append(issue.pk)
            continue
        if not new:
            issue.version += 1
        record(issue, action, before)
        changes[action] += 1
    if unchanged:
        rows.filter(pk__in=unchanged).update(checked_at=now)
    unchecked = visible_issues(request).exclude(status='RESOLVED').exclude(checked_at=now).count()
    if unchecked:
        warnings.append(f'{unchecked} 项历史异常本轮缺少核实依据，仍保留待复核。')
    return dict(changes)


def lock_manager(request):
    # 巡检与人工操作按厂长串行，避免旧的复查结果覆盖刚确认的承诺。
    type(request.employee).objects.select_for_update().get(pk=request.employee.pk)


@transaction.atomic
def inspect_manager(request, *, dry_run=False, now=None):
    if not enabled(request):
        raise PermissionDenied('当前员工无厂长巡检权限。')
    if not dry_run:
        lock_manager(request)
    now = timezone.localtime(now)
    previous = defaultdict(list)
    for issue in visible_issues(request).exclude(status='RESOLVED'):
        previous[issue.domain].append(issue)
    observed, warnings = {}, []
    for domain in DOMAINS:
        items = observe(request, domain, now, previous[domain], warnings)
        tracked = {(i.rule, i.key) for i in previous[domain]}
        observed.update({(domain, rule, key): item for (rule, key), item in items.items()
                         if item.active or (rule, key) in tracked})
    active = [item for item in observed.values() if item.active]
    counters = {'rules': dict(Counter(item.rule for item in active)), 'detected': len(active)}
    if not dry_run:
        counters['changes'] = _save_observations(request, observed, now, warnings)
        if not settings.FACTORY_INSPECTION_SILENT:
            notify_manager(request, now)
        FactoryInspection.objects.update_or_create(manager=request.employee, defaults={
            'scope': scope_key(request), 'checked_at': now, 'warnings': warnings, 'counters': counters})
    return {'checked_at': local_time(now), 'dry_run': dry_run, 'counters': counters, 'warnings': warnings}
