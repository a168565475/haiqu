"""复盘只使用统计时点之前的业务事件，且再按当前厂长的可见范围过滤。"""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.models import AuditLog
from apps.workflow.factory_access import manager_work
from apps.workflow.models import TaskEvent
from . import inspection


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 1) if denominator else None


def interval(start, end, now):
    first = timezone.make_aware(datetime.combine(start, time.min))
    until = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    return first, min(until, now + timedelta(microseconds=1))


def work_review(request, start, end, now):
    first, until = interval(start, end, now)
    works = manager_work(request).filter(task__created_at__lt=until)
    # 已经改期的工作按当时有效的截止时间复盘。只取日期和状态，不读取反馈、姓名或说明。
    events = TaskEvent.objects.filter(business_task_id__in=works.values('pk'), occurred_at__lt=until).order_by(
        'business_task_id', 'occurred_at', 'id').values_list(
            'business_task_id', 'occurred_at', 'event_type', 'before_data__due_at', 'after_data__due_at',
            'after_data__status')
    last, delays = {}, Counter()
    for pk, at, kind, before, after, status in events:
        if after and status:
            last[pk] = (parse_datetime(after), status)
        if first <= at and kind in ('update', 'return') and before and after:
            if parse_datetime(after) > parse_datetime(before):
                delays[pk] += 1
    assigned = closed = completed = due = overdue = unknown = 0
    repeated = []
    for pk, number, task, created, done in works.values_list(
            'pk', 'task__task_number', 'production_task__task_number', 'task__created_at', 'task__completed_at'):
        if first <= created:
            assigned += 1
            closed += int(bool(done and done < until))
        if done and first <= done < until:
            completed += 1
        if delays[pk] >= 2:
            repeated.append({'number': number, 'task_number': task, 'extensions': delays[pk]})
        if pk not in last:
            if not done or done >= first:
                unknown += 1
            continue
        deadline, status = last[pk]
        if first <= deadline < until:
            due += 1
        if deadline < until and status not in ('SUBMITTED', 'COMPLETED'):
            overdue += 1
    repeated.sort(key=lambda row: (-row['extensions'], row['number']))
    return {'assigned': assigned, 'assigned_completed': closed, 'completion_rate': percent(closed, assigned),
            'all_completed_in_period': completed, 'due_in_period': due, 'overdue_unsubmitted_at_end': overdue,
            'deadline_unknown': unknown, 'repeated_extensions': len(repeated), 'examples': repeated[:10]}


def issue_review(request, start, end, now, warnings):
    first, until = interval(start, end, now)
    # 巡检仅保存最新一轮，不能用今天的状态或一次空扫描补写历史。
    issues = inspection.visible_issues(request)
    events = AuditLog.objects.filter(object_type=inspection.AUDIT_TYPE, object_id__in=issues.values('pk'),
                                     after_data__scope=inspection.scope_key(request), occurred_at__lt=until)
    # 每个历史问题只需期初最后一条和期内的状态变化。不要读取用户自由文本。
    carry = events.filter(occurred_at__lt=first).order_by('object_id', '-occurred_at', '-id').distinct('object_id')
    fields = ('object_id', 'occurred_at', 'action', 'after_data__rule', 'after_data__status',
              'after_data__task_number', 'after_data__evidence__stage', 'after_data__evidence__material_name')
    history = list(carry.values_list(*fields))
    history.extend(events.filter(occurred_at__gte=first).order_by('occurred_at', 'id').values_list(*fields))
    seen, closed, escalated, reopened = set(), set(), set(), set()
    materials, stages, rules, related = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set)
    for issue, when, action, rule, status, number, stage, material in history:
        if when < first and status == 'RESOLVED':
            continue
        seen.add(issue)
        rules[rule].add(issue)
        # 期初尚未结案的问题可列入观察，但之前的重开、升级不属于本期操作。
        if when >= first:
            if action == 'RESOLVE':
                closed.add(issue)
            elif action == 'ESCALATE':
                escalated.add(issue)
            elif action == 'REOPEN':
                reopened.add(issue)
        if material:
            materials[material].add(number)
        if rule == 'STAGE_DELAY' and stage:
            stages[stage].add(number)
        if number:
            related[number].add(rule)
    if not seen:
        warnings.append('该时段没有可用的巡检事件，无法判断是否发生过缺料或工序反复落后。')
        return None, {}
    def ranking(groups):
        return [{'name': name, 'tasks': len(tasks), 'task_numbers': sorted(tasks)[:5]}
                for name, tasks in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))[:10]]
    return {'observed': len(seen), 'resolved_during_period': len(closed), 'reopened': len(reopened),
            'escalated': len(escalated), 'by_rule': {k: len(v) for k, v in sorted(rules.items())},
            'material_signals': ranking(materials), 'delayed_stages': ranking(stages)}, related
