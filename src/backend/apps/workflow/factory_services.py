"""厂长工作安排。厂长通过 MCP 确认，员工仅通过本人 ERP 会话反馈。"""
from hashlib import sha256

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .factory_access import assignees, is_manager, production_tasks
from .factory_notifications import notify_work
from .factory_selectors import (
    OPEN, get_work, local_time, present, question_pending, snapshot, work_state,
)
from .models import FACTORY_WORK_ORIGIN, BusinessTask, FactoryWork, TaskEvent, TaskReminder
from .services import _close_scheduled_reminders

IMPACT = {
    'create': '新建一项工作并通知负责人接单，到期未提交时提醒负责人和厂长。',
    'update': '通知负责人安排已变更。改派须由新负责人重新接单，改期按新时间催办。',
    'remind': '向当前负责人发送一次催办，保留截止时间及到期提醒。',
    'ask': '只向当前负责人发送站内提醒。问题显示在工作处理记录中，保留工作状态、截止时间和到期提醒。',
    'return': '退回原负责人补充结果，重新按新截止时间催办。',
    'verify': '确认该工作已完成并通知负责人，停止催办。不会更改生产任务或库存。',
}


def _record(request, work, action, before, note, *, feedback_key=''):
    after = snapshot(work)
    # ERP 站内确认卡会带上自己的来源和卡的编号；没带的是外部连接。
    trace = {'source': 'erp'} if feedback_key else getattr(request, 'action_trace', None) or {'source': 'factory_mcp'}
    after.update(**trace, note=note,
                 completed_at=local_time(work.task.completed_at))
    event = TaskEvent.objects.create(
        business_task=work.task, event_type=action, actor_employee=request.employee,
        note=note, before_data=before, after_data={**after, 'feedback_key': feedback_key},
    )
    audit = write_audit_log(
        object_type=FACTORY_WORK_ORIGIN, object_id=work.pk, action=action.upper(),
        actor_employee=request.employee, before_data=before, after_data=after, request=request,
    )
    notify_work(work, action, version=work.task.business_version)
    return {'audit_id': str(audit.pk), 'executed_at': local_time(event.occurred_at)}


def _new_work(request, data):
    production = None
    if data['task_number']:
        production = production_tasks(request).filter(task_number=data['task_number'].upper()).first()
        if not production:
            raise ValidationError({'task_number': '未找到该生产任务或无权查看。'})
    task = BusinessTask(created_by_employee=request.employee, origin_code=FACTORY_WORK_ORIGIN,
                        title=data['title'], description=data['description'], priority=data['priority'],
                        due_at=data['due_at'])
    return FactoryWork(task=task, production_task=production, criteria=data['criteria'])


def _assign(request, task, employee_id, *, lock):
    choices = assignees(request)
    if lock:
        choices = choices.select_for_update(of=('self',))
    employee = choices.filter(pk=employee_id).first()
    if not employee:
        raise PermissionDenied('请选择有有效 ERP 账号且在本人生产管理范围内的在职员工。')
    task.assignee_employee = employee


def _update(work, data, before):
    task = work.task
    if 'priority' in data:
        task.priority = data['priority']
    if 'due_at' in data and data['due_at'] != task.due_at:
        task.due_at = data['due_at']
        task.reschedule_count += 1
    if str(task.assignee_employee_id) != before['assignee_id']:
        task.status, task.work_state, task.work_state_reason = 'PENDING', 'NORMAL', ''
        work.submitted_at, task.completion_result = None, ''
    if snapshot(work) == before:
        raise ValidationError('负责人、截止时间和优先级均未变化。')


def _verification(work, data):
    task = work.task
    if work_state(work) != 'SUBMITTED' or not task.completion_result:
        raise Conflict('须由负责人提交执行结果后，厂长才能验收。')
    if data['decision'] == 'approve':
        if 'due_at' in data:
            raise ValidationError({'due_at': '确认完成时不允许修改截止时间。'})
        task.status = 'COMPLETED'
        return 'verify'
    if 'due_at' not in data:
        raise ValidationError({'due_at': '退回时请给出新的截止时间。'})
    work.submitted_at = None
    task.completion_result = ''
    task.due_at = data['due_at']
    task.reschedule_count += 1
    return 'return'


def plan_work(request, action, pk, data, *, execute=False):
    """预览与加锁复查共用计算过程，只有校验签名后的 apply 才分配编号、写库和通知。"""
    if not is_manager(request, write=True):
        raise PermissionDenied('当前岗位不能安排生产工作。')
    if 'due_at' in data and data['due_at'] <= timezone.now():
        raise ValidationError({'due_at': '截止时间必须在未来。'})
    if action == 'create':
        work, before = _new_work(request, data), {}
    else:
        work = get_work(request, pk, lock=execute)
        before = snapshot(work)
        # 离职后无法再接收退回通知，保留原提交记录并允许厂长指定接替人员。
        replacing_inactive = (
            action == 'update' and before['status'] == 'SUBMITTED' and 'assignee_id' in data
            and not assignees(request).filter(pk=work.task.assignee_employee_id).exists()
        )
        if action != 'verify' and before['status'] not in OPEN and not replacing_inactive:
            raise Conflict('工作已提交验收或已完成，不能再调整、催办或追问。')
    task = work.task
    _assign(request, task, data.get('assignee_id', task.assignee_employee_id), lock=execute)
    if action == 'update':
        _update(work, data, before)
    elif action == 'verify':
        action = _verification(work, data)
    elif action == 'ask' and question_pending(work, data['note']):
        raise Conflict('相同问题已发给当前负责人，尚未收到反馈。')
    if before:
        task.business_version += 1
    note = data.get('note', data.get('reason', ''))
    after = snapshot(work)
    channels = ['站内消息']
    if action != 'ask' and settings.FACTORY_WORK_WECOM_ENABLED:
        channels.append('企业微信（排队投递）')
    proposal = {'action': action, 'before': before, 'after': after, 'note': note, 'impact': IMPACT[action],
                'channels': channels}
    if action == 'update' and before['status'] == 'SUBMITTED':
        proposal['impact'] = '原负责人已不能接收工作。保留此前提交记录，改派后由新负责人接单并重新提交结果。'
    if not execute:
        return proposal

    def apply():
        if action == 'verify':
            task.completed_at = timezone.now()
        if action == 'ask':
            task.save(update_fields=['business_version', 'updated_at'])
        else:
            task.save()
            work.save()
        if action in ('create', 'return') or (action == 'update' and (
                before['assignee_id'] != after['assignee_id'] or before['due_at'] != after['due_at'])):
            if before:
                _close_scheduled_reminders(task, '已调整负责人或截止时间')
            TaskReminder.objects.create(business_task=task, remind_at=task.due_at)
        elif action == 'verify':
            _close_scheduled_reminders(task, '厂长已验收')
        receipt = _record(request, work, action, before, note)
        return {**present(work, viewer=request.employee, detail=True, manager=True), **receipt}

    return proposal, apply


@transaction.atomic
def feedback(request, pk, action, note, key):
    work = get_work(request, pk, personal=True, lock=True)
    task = work.task
    if task.assignee_employee_id != request.employee.pk:
        raise PermissionDenied('只有当前负责人本人可反馈。')
    key_hash = sha256(key.encode()).hexdigest()
    previous = task.events.filter(actor_employee=request.employee, after_data__feedback_key=key_hash).first()
    if previous:
        if (previous.event_type, previous.note) != (action, note):
            raise Conflict('这个提交标识已使用，请刷新后重新提交。')
        if previous.after_data['version'] != task.business_version:
            raise Conflict('上次反馈已登记，此后工作状态有变化，请刷新查看最新记录。')
        return work
    require_matching_etag(request, task)
    before = snapshot(work)
    if action == 'accept':
        if before['status'] != 'PENDING':
            raise Conflict('工作已经接单或结束，请刷新。')
        task.status = 'IN_PROGRESS'
    else:
        if before['status'] not in ('IN_PROGRESS', 'BLOCKED'):
            raise Conflict('请先接单，已提交验收或已完成的工作不能再次反馈。')
        task.work_state = 'BLOCKED' if action == 'blocked' else 'NORMAL'
        task.work_state_reason = note[:500] if action == 'blocked' else ''
        if action == 'submit':
            task.completion_result = note
            work.submitted_at = timezone.now()
            work.save(update_fields=['submitted_at'])
            _close_scheduled_reminders(task, '负责人已提交结果，待厂长验收')
    task.business_version += 1
    task.save(update_fields=['status', 'work_state', 'work_state_reason', 'completion_result',
                             'business_version', 'updated_at'])
    _record(request, work, action, before, note, feedback_key=key_hash)
    return work
