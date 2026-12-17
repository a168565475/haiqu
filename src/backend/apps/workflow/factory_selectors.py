from datetime import timedelta

from django.db.models import Case, CharField, Count, Q, Value, When
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control.selectors import employees_with_directory_context
from .factory_access import assignees, is_manager, manager_work, personal_work
from .factory_notifications import delivery_summary
from .models import BusinessTask, TaskStatus, TaskWorkState

LABELS = {
    'create': '安排工作', 'update': '调整安排', 'remind': '厂长催办', 'due': '到期催办',
    'accept': '员工接单', 'progress': '反馈进度', 'blocked': '反馈阻碍', 'submit': '提交结果',
    'return': '退回补充', 'verify': '验收完成', 'ask': '厂长追问',
    'reassign_needed': '负责人无法接收，请改派',
}
OPEN = ('PENDING', 'IN_PROGRESS', 'BLOCKED')
BRIEF_LIMIT = 10


def search_assignees(request, q):
    if not is_manager(request):
        raise PermissionDenied('仅限当前厂长查询可指派的员工。')
    matches = assignees(request).filter(display_name__icontains=q).select_related('workshop')
    items = []
    for row in employees_with_directory_context(matches).order_by('display_name', 'pk')[:21]:
        department = next((d.organization_unit.unit_name for d in row._directory_departments if d.is_primary), '')
        items.append({'id': str(row.pk), 'name': row.display_name,
                      'department': row.workshop.name if row.workshop_id else department})
    return {'items': items[:20], 'more': len(items) > 20}


def _with_context(rows):
    return rows.select_related('task__created_by_employee', 'task__assignee_employee', 'production_task')


def get_work(request, pk, *, personal=False, lock=False):
    rows = personal_work(request) if personal else manager_work(request)
    if lock:
        # 同时锁住版本来源，等待并发事务结束后重新读取验收状态和责任人。
        if not BusinessTask.objects.select_for_update().filter(pk=pk, pk__in=rows.values('pk')).first():
            raise NotFound('工作不存在或已不在本人范围内。')
    try:
        return _with_context(rows).get(pk=pk)
    except rows.model.DoesNotExist as exc:
        raise NotFound('工作不存在或已不在本人范围内。') from exc


def work_state(work):
    if work.task.status == TaskStatus.COMPLETED:
        return 'COMPLETED'
    if work.submitted_at:
        return 'SUBMITTED'
    if work.task.work_state == TaskWorkState.BLOCKED:
        return 'BLOCKED'
    return work.task.status


def local_time(value):
    return timezone.localtime(value).isoformat() if value else None


def _questions(work):
    """只认本轮指派的追问和负责人本人随后提交的反馈。改派回来也要重新计。"""
    task = work.task
    question = reply = None
    pending = set()
    # 同一时间写入的事件按业务版本排序。允许协调清单预取 task__events。
    for event in sorted(task.events.all(), key=lambda e: (e.occurred_at, e.after_data.get('version', 0))):
        if event.event_type == 'update' and event.before_data['assignee_id'] != event.after_data['assignee_id']:
            question = reply = None
            pending.clear()
        elif event.event_type == 'ask' and event.after_data['assignee_id'] == str(task.assignee_employee_id):
            question, reply = event, None
            pending.add(event.note)
        elif (question and event.actor_employee_id == task.assignee_employee_id
              and event.event_type in ('progress', 'blocked', 'submit')):
            reply = event
            pending.clear()
    return question, reply, pending


def question_state(work):
    question, reply, _ = _questions(work)
    if not question:
        return None
    return {'question': question.note, 'asked_at': local_time(question.occurred_at),
            'answered_at': local_time(reply.occurred_at) if reply else None,
            'reply': reply.note if reply else '', 'reply_action': reply.event_type if reply else ''}


def question_pending(work, note):
    _, _, pending = _questions(work)
    return note in pending


def snapshot(work):
    task = work.task
    return {
        'id': str(task.pk) if task.task_number else None, 'number': task.task_number,
        'production_task_id': str(work.production_task_id) if work.production_task_id else None,
        'task_number': work.production_task.task_number if work.production_task_id else '',
        'title': task.title, 'description': task.description, 'criteria': work.criteria,
        'manager': task.created_by_employee.display_name, 'assignee': task.assignee_employee.display_name,
        'assignee_id': str(task.assignee_employee_id), 'priority': task.priority, 'status': work_state(work),
        'due_at': local_time(task.due_at), 'version': task.business_version, 'result': task.completion_result,
        'blocker': task.work_state_reason, 'submitted_at': local_time(work.submitted_at),
    }


def _event_data(event, manager):
    row = {'action': event.event_type, 'label': LABELS[event.event_type],
           'actor': event.actor_employee.display_name if event.actor_employee_id else '系统',
           'note': event.note, 'at': local_time(event.occurred_at)}
    if manager and event.event_type in ('update', 'return'):
        row['changes'] = {
            field: {'before': event.before_data[field], 'after': event.after_data[field]}
            for field in ('assignee', 'assignee_id', 'due_at', 'priority')
            if event.before_data.get(field) != event.after_data.get(field)
        }
    return row


def present(work, *, viewer, detail=False, manager=False, now=None):
    task = work.task
    row = snapshot(work)
    row.update(created_at=local_time(task.created_at), completed_at=local_time(task.completed_at),
               overdue=row['status'] in OPEN and task.due_at <= (now or timezone.now()),
               can_feedback=viewer.pk == task.assignee_employee_id and row['status'] in OPEN)
    if detail:
        # 详情读取期间可能已改派，旧负责人不能从时间线读到下一任的反馈。
        events = task.events.filter(business_task__business_version=task.business_version)
        if task.created_by_employee_id != viewer.pk:
            # 改派后的接任人需要工作交接记录，不接收只向前任提出的问题。
            events = events.filter(business_task__assignee_employee_id=viewer.pk).filter(
                ~Q(event_type='ask') | Q(after_data__assignee_id=str(viewer.pk)))
        row['events'] = [
            _event_data(event, manager)
            for event in events.select_related('actor_employee').order_by('occurred_at', 'id')
        ]
        if manager:
            row['delivery'] = delivery_summary(work)
    return row


def detail_work(request, pk):
    work = get_work(request, pk)
    row = present(work, viewer=request.employee, detail=True, manager=True)
    row['assignee_available'] = assignees(request).filter(pk=work.task.assignee_employee_id).exists()
    return row


def _ordered(rows):
    return _with_context(rows).order_by(
        Case(When(task__status='COMPLETED', then=2), When(submitted_at__isnull=False, then=0), default=1),
        'task__due_at', 'pk')


def _tracking_rows(request):
    rows = manager_work(request)
    # 一次批量核对清单上的负责人，避免在每个计数条件和排序中重复执行岗位范围查询。
    employees = rows.order_by().values_list('task__assignee_employee_id', flat=True).distinct()
    eligible = list(assignees(request).filter(pk__in=list(employees)).values_list('pk', flat=True))
    return rows.annotate(
        stage=Case(
            When(task__status='COMPLETED', then=Value('COMPLETED')),
            When(submitted_at__isnull=False, then=Value('SUBMITTED')),
            When(task__work_state='BLOCKED', then=Value('BLOCKED')),
            default='task__status', output_field=CharField()),
        assignee_available=Case(When(task__assignee_employee_id__in=eligible, then=True), default=False),
    )


def _attention(now):
    # 一件工作可同时受阻和逾期，按工作去重。待验收不再逾期催办。
    return ~Q(stage='COMPLETED') & (
        Q(assignee_available=False) | Q(stage__in=('PENDING', 'BLOCKED', 'SUBMITTED'))
        | Q(task__due_at__lte=now) | Q(task__due_at__date=timezone.localdate(now)))


def work_summary(request, *, include_items=True):
    now = timezone.now()
    today = timezone.localdate(now)
    rows = _tracking_rows(request)
    active = Q(stage__in=OPEN)
    late = active & Q(task__due_at__lte=now)
    focus = _attention(now)
    summary = rows.aggregate(
        open=Count('pk', filter=~Q(stage='COMPLETED')),
        pending=Count('pk', filter=Q(stage='PENDING')),
        in_progress=Count('pk', filter=Q(stage='IN_PROGRESS')),
        blocked=Count('pk', filter=Q(stage='BLOCKED')),
        submitted=Count('pk', filter=Q(stage='SUBMITTED')),
        ready_for_review=Count('pk', filter=Q(stage='SUBMITTED', assignee_available=True)),
        reassign_needed=Count('pk', filter=~Q(stage='COMPLETED') & Q(assignee_available=False)),
        overdue=Count('pk', filter=late),
        due_today=Count('pk', filter=active & Q(task__due_at__date=today)),
        due_tomorrow=Count('pk', filter=active & Q(task__due_at__date=today + timedelta(days=1))),
        completed_today=Count('pk', filter=Q(stage='COMPLETED', task__completed_at__date=today)),
        attention=Count('pk', filter=focus),
    )
    if not include_items:
        return summary
    # 自动简报不带员工的反馈原文、验收结果或历史快照。按工作 ID 查详情。
    priority = Case(When(assignee_available=False, then=0), When(stage='SUBMITTED', then=1),
                    When(stage='BLOCKED', then=2), When(late, then=3), default=4)
    items = rows.filter(focus).order_by(priority, 'task__due_at', 'pk').values(
        'pk', 'task__task_number', 'production_task__task_number', 'task__title',
        'task__assignee_employee__display_name', 'task__due_at', 'stage', 'assignee_available')[:BRIEF_LIMIT]
    summary['items'] = [
        {'id': str(r['pk']), 'number': r['task__task_number'], 'task_number': r['production_task__task_number'] or '',
         'title': r['task__title'], 'assignee': r['task__assignee_employee__display_name'],
         'due_at': local_time(r['task__due_at']), 'status': r['stage'],
         'overdue': r['stage'] in OPEN and r['task__due_at'] <= now,
         'assignee_available': r['assignee_available'], 'href': f"/factory-work/{r['pk']}"}
        for r in items
    ]
    summary['more'] = summary['attention'] > len(summary['items'])
    return summary


def list_work(request, *, status=None, overdue=None, task_number='', number='', assignee_id=None,
              due_on=None, attention_only=False, page=1):
    now = timezone.now()
    rows = _tracking_rows(request)
    if status:
        rows = rows.exclude(stage='COMPLETED') if status == 'OPEN' else rows.filter(stage=status)
    if overdue is not None:
        late = Q(stage__in=OPEN, task__due_at__lte=now)
        rows = rows.filter(late if overdue else ~late)
    if task_number:
        rows = rows.filter(production_task__task_number=task_number.upper())
    if number:
        rows = rows.filter(task__task_number=number.upper())
    if assignee_id:
        rows = rows.filter(task__assignee_employee_id=assignee_id)
    if due_on:
        rows = rows.filter(task__due_at__date=due_on)
    if attention_only:
        rows = rows.filter(_attention(now))
    start = (page - 1) * 30
    rows = _ordered(rows)
    return {'count': rows.count(), 'page': page, 'page_size': 30,
            'items': [{**present(work, viewer=request.employee, now=now), 'assignee_available': work.assignee_available}
                      for work in rows[start:start + 30]]}


def personal_list(request):
    return {'items': [present(work, viewer=request.employee) for work in _ordered(personal_work(request))]}
