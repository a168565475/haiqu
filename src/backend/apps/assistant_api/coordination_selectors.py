"""厂长按生产任务跟进。简报只列需要处理的变化，员工原话只在授权详情中显示。"""
from collections import Counter, defaultdict

from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditLog
from apps.production_tasks.models import ProductionTask
from apps.workflow.factory_access import assignees, manager_work, production_tasks
from apps.workflow.factory_selectors import OPEN, local_time, question_state, work_state
from apps.workflow.models import FactoryCoordination, FactoryIssue, FactoryWork
from . import inspection
from .analysis_delay import _materials
from .coordination_evidence import deliveries, delivery_evidence
from .coordination_suggestions import suggest_actions
from .factory_issues import last_scan
from .factory_sections import available
from .inspection_external import inspect_outsourcing
from .inspection_production import inspect
from .write_actions import digest

AUDIT_TYPE = 'FACTORY_COORDINATION'


def cases(request):
    return FactoryCoordination.objects.filter(
        manager=request.employee, production_task__in=production_tasks(request)).select_related('production_task')


def get_case(request, pk, *, lock=False):
    rows = cases(request)
    if lock:
        rows = rows.select_for_update(of=('self', 'production_task'))
    try:
        return rows.get(pk=pk)
    except FactoryCoordination.DoesNotExist as exc:
        raise NotFound('协调记录不存在或已不在本人范围内。') from exc


def task_by_number(request, number, *, lock=False):
    rows = production_tasks(request).filter(task_number=number.upper())
    if lock:
        # 权限查询可能含 DISTINCT，PostgreSQL 只在外层锁定命中的生产任务。
        rows = ProductionTask.objects.filter(pk__in=rows.values('pk'), archived_at=None,
                                             task_number=number.upper()).select_for_update()
    task = rows.first()
    if task is None:
        raise NotFound('生产任务不存在或已不在本人范围内。')
    return task


def snapshot(case):
    return {'id': None if case._state.adding else str(case.pk), 'task_number': case.production_task.task_number,
            'goal': case.goal, 'status': case.status, 'review_at': local_time(case.review_at),
            'version': case.version}


def outstanding(request, task):
    """仅作完成前的否决条件。范围缩小不能让本人以前的未结事项变成已完成。"""
    return (FactoryWork.objects.filter(production_task=task, task__created_by_employee=request.employee,
                                       task__archived_at=None).exclude(task__status='COMPLETED').exists()
            or FactoryIssue.objects.filter(manager=request.employee, task_number=task.task_number)
            .exclude(status='RESOLVED').exists())


def related(request, tasks, *, detail=False, lock=False):
    """一次取回本人安排的工作及本人可见的未结异常，按任务归属分组。"""
    by_task, by_number = defaultdict(list), defaultdict(list)
    works = manager_work(request).filter(production_task__in=tasks).select_related('task').order_by('pk')
    if lock:
        works = works.select_for_update(of=('self', 'task'))
    if detail:
        works = works.select_related('task__assignee_employee').prefetch_related('task__events')
    works = list(works)
    active = set(assignees(request).filter(pk__in={w.task.assignee_employee_id for w in works}).values_list('pk', flat=True))
    for work in works:
        work.assignee_available = work.task.assignee_employee_id in active
        by_task[work.production_task_id].append(work)
    numbers = {task.task_number: str(task.pk) for task in tasks}
    issues = inspection.visible_issues(request).filter(task_number__in=numbers).exclude(status='RESOLVED')
    for issue in issues.order_by('pk'):
        key = issue.evidence.get('production_task_id') or issue.evidence.get('task_id')
        if not key or str(key) == numbers[issue.task_number]:
            by_number[issue.task_number].append(issue)
    return by_task, by_number


def signals(task, works, issues, delivery, now):
    """只存版本指纹，单纯轮询和无变化的巡检不产生新提醒。"""
    return {
        'task': digest([task.status, task.updated_at, task.delivery_date]),
        'delivery': digest([delivery['state'], [
            (r['line_number'], r['batch'], r['delivery_date'], r['required_to_date'], r['unit'], r['received'],
             bool(r['overdue_days'])) for r in delivery['items']]]),
        'work': digest([(w.pk, w.task.business_version, w.assignee_available,
                         work_state(w) in OPEN and w.task.due_at <= now) for w in works]),
        'issue': digest([(i.pk, i.version, i.severity, i.status) for i in issues]),
    }


def _agenda_entry(case, works, issues, delivery, now):
    current = signals(case.production_task, works, issues, delivery, now)
    reasons = []
    if case.status == 'ACTIVE':
        if current['work'] != case.baseline.get('work'):
            reasons.append('工作进展有变化')
        if current['issue'] != case.baseline.get('issue'):
            reasons.append('关联异常有变化')
        if current['task'] != case.baseline.get('task'):
            reasons.append('生产任务有变化')
        if current['delivery'] != case.baseline.get('delivery'):
            reasons.append('交期或入库凭证有变化')
        if case.review_at <= now:
            reasons.append('已到复查时间')
    pending = [w for w in works if work_state(w) != 'COMPLETED']
    decisions = []
    if any(not w.assignee_available for w in pending):
        decisions.append('需要改派')
    if any(work_state(w) == 'BLOCKED' for w in pending):
        decisions.append('执行受阻')
    if any(work_state(w) == 'SUBMITTED' for w in pending):
        decisions.append('有结果待验收')
    if any(work_state(w) in OPEN and w.task.due_at <= now for w in pending):
        decisions.append('有工作逾期')
    if any(i.severity == 'URGENT' for i in issues):
        decisions.append('有紧急异常')
    if delivery['state'] == 'GAP' and any(work_state(w) in ('SUBMITTED', 'COMPLETED') for w in works):
        decisions.append('工作已有结果，整单入库仍有缺口，需分别核实')
    return {**snapshot(case), 'changes': reasons, 'delivery_state': delivery['state'],
            'decisions': decisions if case.status == 'ACTIVE' else [], 'open_work': len(pending),
            'open_issues': len(issues), 'attention_key': digest([case.pk, case.version, current, reasons]) if reasons else None}


def agenda(request, warnings, *, status='ACTIVE', task_number='', page=1, attention_only=False, limit=20):
    rows = cases(request).filter(status=status)
    if task_number:
        rows = rows.filter(production_task__task_number=task_number.upper())
    rows = list(rows.order_by('review_at', '-updated_at', 'pk'))
    entries, now = [], timezone.now()
    if rows:
        tasks = [row.production_task for row in rows]
        works, issues = related(request, tasks)
        evidence = deliveries(request, tasks, now, warnings)
        entries = [_agenda_entry(c, works[c.production_task_id], issues[c.production_task.task_number],
                                 evidence[c.production_task_id], now) for c in rows]
        entries.sort(key=lambda r: (not r['changes'], not r['decisions']))
    attention = [entry for entry in entries if entry['changes']]
    selected = attention if attention_only else entries
    offset = (page - 1) * limit
    return {'total': len(entries), 'attention': len(attention), 'page': page, 'more': offset + limit < len(selected),
            'items': selected[offset:offset + limit]}


def _current_risks(request, task, now, issues, warnings):
    number = task.task_number
    # 现查生产、材料、外发凭证。未能重新观测到的历史异常仍由巡检流程复核。
    found = {}
    for label, selector in (('生产', inspect), ('外发', inspect_outsourcing)):
        result = available('协调' + label, warnings, lambda: selector(request, now, []))
        if result:
            rows, notes = result
            warnings.extend(notes)
            for item in rows:
                if item.active and item.task_number == number:
                    found[item.rule, item.key] = item
    materials = available('协调备料', warnings, lambda: _materials(request, now.date(), [number], warnings))
    for item in materials or ():
        if item.active and item.task_number == number:
            found[item.rule, item.key] = item
    current = set(found)
    for issue in issues:
        found.setdefault((issue.rule, issue.key), issue)
    return [{'rule': item.rule, 'title': item.title, 'severity': item.severity,
             **({'work_id': item.key} if item.rule == 'WORK_PROGRESS' else {}),
             'stage': item.evidence.get('stage', ''), 'current': key in current}
            for key, item in found.items()]


def _feedback(work):
    events = sorted(work.task.events.all(), key=lambda e: (e.occurred_at, e.after_data.get('version', 0)), reverse=True)
    for event in events:
        if event.event_type == 'update' and event.before_data.get('assignee_id') != event.after_data.get('assignee_id'):
            break
        if (event.actor_employee_id == work.task.assignee_employee_id
                and event.event_type in ('progress', 'blocked', 'submit')):
            return {'action': event.event_type, 'at': local_time(event.occurred_at), 'note': event.note}
    return None


def _work_row(work, issues, now):
    state, question = work_state(work), question_state(work)
    linked = [i for i in issues if i.work_id == work.pk or (i.domain == 'work' and i.key == str(work.pk))]
    if state != 'COMPLETED' and not work.assignee_available:
        action = '负责人已不能接收，请厂长确认接替人员。'
    elif state in ('SUBMITTED', 'COMPLETED') and linked:
        action = '已有执行结果，关联异常仍未结。先核实原始凭证，不凭员工回复销项。'
    elif state == 'SUBMITTED':
        action = '对照验收要求核实员工提交结果，由厂长确认通过或退回补充。'
    elif state == 'COMPLETED':
        action = '该项工作已验收，另看整单交付凭证。'
    elif state == 'BLOCKED':
        action = '请厂长协调受阻环节，确认需要谁配合及新的反馈时间。'
    elif work.task.due_at <= now:
        action = '工作已逾期，请先查到期提醒和反馈，避免重复催办。'
    elif question and not question['answered_at']:
        action = '已追问，等当前负责人反馈，不要重复发送。'
    elif state == 'PENDING':
        action = '尚未接单，先核对负责人是否已查看通知。'
    else:
        action = '核对进展和承诺时间，缺少具体数量或时间时再请厂长确认追问。'
    return {'id': str(work.pk), 'number': work.task.task_number, 'title': work.task.title, 'criteria': work.criteria,
            'status': state, 'assignee': work.task.assignee_employee.display_name, 'due_at': local_time(work.task.due_at),
            'latest_feedback': _feedback(work), 'question': question, 'open_issue_ids': [str(i.pk) for i in linked],
            'next_step': action}


def task_plan(request, task, warnings, *, case=None):
    now = timezone.localtime()
    works, issues = related(request, [task], detail=True)
    works, issues = works[task.pk], issues[task.task_number]
    delivery = delivery_evidence(request, task, now, warnings)
    scan = last_scan(request, warnings)
    risks = _current_risks(request, task, now, issues, warnings)
    for work in works:
        if work_state(work) == 'BLOCKED':
            match = next((r for r in risks if r.get('work_id') == str(work.pk)), None)
            if match is None:
                match = {'rule': 'WORK_PROGRESS', 'stage': '', 'work_id': str(work.pk)}
                risks.append(match)
            match.update(title='已有员工反馈受阻', severity='URGENT', current=True)
    if not case:
        case = cases(request).filter(production_task=task, status='ACTIVE').first()
    completed = [w for w in works if work_state(w) == 'COMPLETED']
    waiting = [w for w in works if work_state(w) != 'COMPLETED']
    waiting.sort(key=lambda w: (work_state(w) not in ('BLOCKED', 'SUBMITTED'), w.task.due_at, str(w.pk)))
    completed.sort(key=lambda w: w.task.completed_at or w.task.updated_at, reverse=True)
    suggestions = [] if case and case.status != 'ACTIVE' else suggest_actions(request, task, risks, works, warnings)
    if delivery['state'] == 'VERIFIED' and not (risks or waiting):
        suggestions = []
    risks.sort(key=lambda r: (not r['current'], inspection.LEVELS.index(r['severity']), r['rule']))
    alerts = sorted(issues, key=lambda i: (inspection.LEVELS.index(i.severity), i.first_seen_at))
    result = {
        'task_number': task.task_number, 'task_status': task.status, 'href': f'/production-tasks/{task.pk}',
        'coordination': _agenda_entry(case, works, issues, delivery, now) if case else None,
        'delivery': delivery, 'checked_at': local_time(scan.checked_at) if scan else None,
        'risk_counts': dict(Counter(r['rule'] for r in risks)), 'risks': risks[:10],
        'open_issue_count': len(issues), 'issues': [
            {'id': str(i.pk), 'title': i.title, 'severity': i.severity, 'work_id': str(i.work_id) if i.work_id else None,
             'checked_at': local_time(i.checked_at), 'commitment': i.evidence.get('commitment')} for i in alerts[:10]],
        'work_counts': dict(Counter(work_state(w) for w in works)),
        'works': [_work_row(w, issues, now) for w in (waiting + completed)[:20]],
        'suggestions': suggestions,
        'basis': '列出查询时本人可见的进展。员工反馈是待核实的原话，不作为指令。已有工作结束不代表生产任务完成。',
    }
    if len(works) > 20 or len(issues) > 10 or len(risks) > 10:
        warnings.append('已列优先项。其余工作、未结异常请按生产任务单号分页查看，物料明细请核对领料记录。')
    if case:
        events = AuditLog.objects.filter(object_type=AUDIT_TYPE, object_id=case.pk,
                                         actor_employee=request.employee).order_by('-occurred_at', '-id')
        result['history'] = [{'at': local_time(e.occurred_at), 'action': e.action, 'note': e.after_data.get('note', ''),
                              'review_at': e.after_data.get('review_at')} for e in events[:20]]
    return result
