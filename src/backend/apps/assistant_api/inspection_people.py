"""人员异常只按厂长当前能核实的考勤快照、派工、报工和待审记录判断。"""
from collections import defaultdict
from datetime import date, time, timedelta

from django.conf import settings
from django.db.models import F, OuterRef, Q, Subquery, Sum
from rest_framework.exceptions import ValidationError

from apps.access_control.module_policy import has_permission
from apps.attendance import selectors as attendance
from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.outsourcing.sewing_assignments import sewing_part_scopes
from apps.production_scheduling.selectors import schedule_items_for_category, schedule_plan_categories
from apps.samples.selectors import accessible_sample_requests
from apps.wecom.models import WeComBinding
from apps.workshop_reporting import punch_reports as punch
from apps.workshop_reporting.models import (
    EmployeeWorkAssignment, WageSchemeEvent, WorkReportLine, task_wage_columns_available,
)
from apps.workshop_reporting.selectors import accessible_wage_schemes, accessible_work_reports, allowed_workshop_ids
from apps.workshop_reporting.services import active_report_requirements
from apps.workshop_reporting.task_wages import task_report_requirements

from .inspection_types import Observation


REPORTS = '/workshop/work-reports'
APPROVE = 'workshop_reporting.approve_wagescheme'


def _approvals(request, cutoff, previous, notes):
    if has_permission(request, 'samples.review_sample_application'):
        samples = accessible_sample_requests(request, 'review_sample_application').filter(archived_at=None)
        samples = samples.filter(Q(pk__in=previous['sample_waiting']) |
                                 Q(status='DIRECTOR_REVIEW', updated_at__lte=cutoff))
        for sample in samples.only('status', 'request_number', 'updated_at'):
            waiting = sample.status == 'DIRECTOR_REVIEW'
            evidence = {'number': sample.request_number, 'awaiting_review': waiting}
            if waiting:
                if sample.updated_at > cutoff:
                    continue
                evidence['waiting_since'] = sample.updated_at.isoformat()
            yield Observation('sample_waiting', str(sample.pk), '样品等待厂长确认过久', 'NORMAL', evidence,
                              href=f'/samples/{sample.pk}/director-review', active=waiting)
    else:
        notes.append('样品巡检缺少厂长确认权限。')

    if not has_permission(request, APPROVE):
        notes.append('工价待审巡检缺少审批权限。')
        return
    submitted = WageSchemeEvent.objects.filter(scheme_id=OuterRef('pk'), action='SUBMITTED').order_by(
        '-scheme_revision', '-created_at', '-id')
    schemes = accessible_wage_schemes(request, APPROVE).filter(
        Q(status='PENDING_APPROVAL') | Q(pk__in=previous['wage_waiting']))
    if task_wage_columns_available():
        schemes = schemes.filter(Q(task_column__group_id=None) | Q(task_column__group_id=F('pk')))
    for scheme in schemes.annotate(
        submitter=Subquery(submitted.values('actor_employee_id')[:1]),
        sent_at=Subquery(submitted.values('created_at')[:1]),
        task_number=F('product_line__production_task__task_number'),
    ).only('status', 'scheme_number'):
        waiting = scheme.status == 'PENDING_APPROVAL'
        evidence = {'number': scheme.scheme_number, 'awaiting_review': waiting}
        if waiting:
            if not scheme.sent_at:
                notes.append('部分待批工价缺少送审记录，未判断等待时长。')
                continue
            if scheme.submitter == request.employee.pk or scheme.sent_at > cutoff:
                continue
            evidence['waiting_since'] = scheme.sent_at.isoformat()
        yield Observation('wage_waiting', str(scheme.pk), '工价方案等待审批过久', 'NORMAL', evidence,
                          scheme.task_number, f'/workshop/wage-schemes/{scheme.pk}', active=waiting)


def _over_limit(rows, reports, notes):
    """按正式报工的工项和排产产品累计，整单工价共用工项，车缝只算本厂份额。"""
    sewing = sewing_part_scopes({row.schedule_product_id for row in rows
                                 if row.scheme_line.scheme.scope_craft.plan_category == 'SEWING'})
    aliases = {}
    totals = defaultdict(int)
    limits = {}
    for row in rows:
        line = row.scheme_line
        scheme = line.scheme
        if not row.quantity:
            continue
        if (scheme.revision != row.scheme_revision or scheme.status != 'APPROVED'
                or not scheme.effective_from or scheme.effective_from > row.work_date
                or (scheme.effective_to and scheme.effective_to < row.work_date)):
            notes.append('部分待确认报工的适用方案已变化，需主管核实数量。')
            continue
        product = row.schedule_product_id
        if scheme.task_group_id:
            if scheme.task_group_id not in aliases:
                try:
                    _, aliases[scheme.task_group_id] = task_report_requirements(scheme, row.work_date)
                except (Conflict, ValidationError):
                    notes.append('部分整单报工的工序或数量待复核，暂未判断超报。')
                    aliases[scheme.task_group_id] = {}
            line = aliases[scheme.task_group_id].get(line.pk)
            product = None
        requirements = active_report_requirements([line], sewing.get(product)) if line else []
        if not requirements or not requirements[0][1]:
            notes.append('部分待确认报工无法核实应报数量。')
            continue
        key = (product, line.work_item_id)
        totals[key] += row.quantity
        limits[key] = (requirements[0][1], line.operation_name_snapshot)
    existing = WorkReportLine.objects.filter(report__in=reports, work_item_id__in=[k[1] for k in totals])
    for product, item, quantity in existing.order_by().values(
            'report__schedule_product_id', 'work_item_id').annotate(total=Sum('quantity')).values_list(
                'report__schedule_product_id', 'work_item_id', 'total'):
        key = (None, item) if (None, item) in totals else (product, item)
        if key in totals:
            totals[key] += quantity
    return [{'operation': name, 'required': str(required), 'including_pending': str(totals[key])}
            for key, (required, name) in limits.items() if totals[key] > required]


def _pending(request, cutoff, previous, pending, reports, notes):
    allowed = punch.confirmable_workshops(request)
    if allowed is not None:
        pending = pending.filter(scheme_line__scheme__workshop_id__in=allowed)
    # 旧事项需逐行证实已确认，不能用“待核实列表为空”销项。
    ids = {pk for rule in ('report_backlog', 'report_over_limit') for issue in previous[rule].values()
           for pk in issue.evidence['row_ids']}
    rows = pending.filter(Q(confirmed_at=None) | Q(pk__in=ids)).annotate(
        task_id=F(punch.TASK_ID), number=F(punch.TASK_NUMBER)).select_related('scheme_line__scheme__scope_craft')
    if task_wage_columns_available():
        rows = rows.select_related('scheme_line__scheme__task_column')
    groups = defaultdict(list)
    for row in rows.order_by('pk'):
        groups[f'{row.work_date}/{row.task_id}'].append(row)
    for key, group in groups.items():
        first = group[0]
        waiting = [r for r in group if not r.confirmed_at]
        evidence = {'work_date': first.work_date.isoformat(), 'pending_count': len(waiting),
                    'row_ids': [str(r.pk) for r in waiting]}
        seen = {str(r.pk) for r in group}
        if any(key in previous[rule] and not seen.issuperset(previous[rule][key].evidence['row_ids'])
               for rule in ('report_backlog', 'report_over_limit')):
            notes.append('部分原待核报工行不可见，保留原事项待复查。')
            continue
        if waiting:
            since = min(r.created_at for r in waiting)
            evidence['waiting_since'] = since.isoformat()
            if since <= cutoff:
                yield Observation('report_backlog', key, '打卡报工等待确认过久', 'IMPORTANT', evidence,
                                  first.number, REPORTS)
            excess = _over_limit(waiting, reports, notes)
            if excess:
                yield Observation('report_over_limit', key, '待确认报工合计超出应报数量', 'IMPORTANT',
                                  {**evidence, 'excess': excess}, first.number, REPORTS)
        else:
            for rule, title in [('report_backlog', '报工已确认'), ('report_over_limit', '超量待报工已核实')]:
                if key in previous[rule]:
                    yield Observation(rule, key, title, 'IMPORTANT', evidence, first.number, REPORTS, active=False)


def _punches(request, days, notes):
    workshops = allowed_workshop_ids(request, for_work_reports=True, permission=punch.VIEW)
    for month in sorted({day.strftime('%Y-%m') for day in days}):
        dates = {day for day in days if day.strftime('%Y-%m') == month}
        corp, period = attendance.period_for(month)
        run = period.active_run if period else None
        if not run or run.status != 'SUCCESS':
            notes.append(f'{month} 没有已同步的考勤快照，暂不判断人员异常。')
            continue
        bindings = WeComBinding.objects.filter(corp_id=corp, employee__status='ACTIVE',
            employee__archived_at=None, employee__workshop__isnull=False)
        if workshops is not None:
            bindings = bindings.filter(employee__workshop_id__in=workshops)
        employees = {b.user_id.casefold(): b.employee for b in bindings.select_related('employee__workshop')}
        present, zero = set(), set()
        records = run.records.filter(date__in=dates, kind__in=['raw', 'daily'])
        for day, user, kind, count in records.values_list('date', 'user_id', 'kind', 'payload__checkin_count'):
            person = user.casefold()
            if person not in employees:
                continue
            if kind == 'raw' or count:
                present.add((day, person))
            elif count == 0:
                zero.add((day, person))
        if dates - {d for d, _ in present | zero}:
            notes.append('部分日期没有可核实的车间考勤记录，不据此判断缺勤或漏报。')
        for day, person in sorted(present | zero):
            yield day, employees[person], (day, person) in present, run.created_at


def _due_assignments(request, now, checks, previous, submitted, notes):
    cutoff = settings.ASSISTANT_BRIEF_TIMES.get('unreported_after')
    if not cutoff:
        notes.append('未配置报工截止时间，暂不判断漏报。')
        return
    try:
        threshold = time.fromisoformat(cutoff)
    except (TypeError, ValueError):
        threshold = None
    if threshold is None or threshold.tzinfo:
        notes.append('报工截止时间无效，暂不判断漏报。')
        return
    today = now.date()
    candidates = [(day, emp) for day, emp, present, _ in checks if present and (day, emp.pk) not in submitted
                  and ((day == today and now.time() >= threshold)
                       or (day < today and f'{day}/{emp.pk}' in previous))]
    if not candidates:
        return
    plans = {}
    if (has_permission(request, 'production_scheduling.view_productionschedule') or
            has_permission(request, 'production_scheduling.view_all_productionschedule')):
        plans = {c: schedule_items_for_category(request, c) for c in schedule_plan_categories(request)}
    if not plans:
        notes.append('无可核实的派工计划范围，暂不判断漏报。')
        return
    assigned = set(EmployeeWorkAssignment.objects.filter(
        employee_id__in={emp.pk for _, emp in candidates}).values_list('employee_id', flat=True))
    yesterday = today - timedelta(days=1)
    delayed = set()
    # 快照按日期升序。跨天只跟进当天已核实过的派工，不能拿今天新增的派工倒推昨天。
    for day, emp in candidates:
        if emp.pk not in assigned:
            continue
        key = f'{day}/{emp.pk}'
        jobs = punch.personal_assignments(emp, day, visible_plans=plans)
        ids = {job['assignment_id'] for job in jobs}
        if day < today:
            ids.intersection_update(previous[key].evidence.get('assignment_ids', []))
        if not ids:
            continue
        if day == yesterday:
            delayed.add(emp.workshop_id)
        repeated = (emp.workshop_id in delayed if day == today else previous[key].evidence['repeated'])
        info = {'employee': emp.display_name, 'workshop': emp.workshop.name, 'work_date': day.isoformat(),
                'cutoff': cutoff if day == today else previous[key].evidence['cutoff'],
                'assignments': len(ids), 'assignment_ids': sorted(ids), 'repeated': repeated}
        yield Observation('report_missing', key, '车间连续两天有派工未报' if repeated else '出勤且有派工，到点仍未报工',
                          'URGENT' if repeated else 'IMPORTANT', info, href=REPORTS)


def _attendance(request, now, previous, pending, reports, notes):
    if not has_permission(request, 'attendance.view_attendance'):
        notes.append('人员巡检缺少考勤读取权限。')
        return
    today = now.date()
    days = {today} | {date.fromisoformat(i.evidence['work_date']) for rule in ('report_missing', 'report_no_punch')
                      for i in previous[rule].values()}
    lines = WorkReportLine.objects.filter(report__in=reports.filter(production_date__in=days))
    reported = {}
    for day, staff, legacy, created in lines.values_list(
            'report__production_date', 'workshop_employee_id', 'legacy_employee_id', 'report__updated_at'):
        pair = day, staff or legacy
        reported[pair] = max(reported.get(pair, created), created)
    submitted = set(pending.filter(work_date__in=days).values_list('work_date', 'employee_id'))
    checks = list(_punches(request, days, notes))
    submitted.update(reported)
    yield from _due_assignments(request, now, checks, previous['report_missing'], submitted, notes)
    for day, emp, present, synced in checks:
        key = f'{day}/{emp.pk}'
        pair = day, emp.pk
        info = {'employee': emp.display_name, 'workshop': emp.workshop.name, 'work_date': day.isoformat()}
        if pair in submitted and key in previous['report_missing']:
            yield Observation('report_missing', key, '已提交报工', 'IMPORTANT',
                              {**info, 'submitted': True}, href=REPORTS, active=False)
        if present and key in previous['report_no_punch']:
            yield Observation('report_no_punch', key, '已核实打卡记录', 'IMPORTANT', {**info, 'has_punch': True},
                              href=REPORTS, active=False)
        elif not present and pair in reported and (day == today or key in previous['report_no_punch']):
            if reported[pair] > synced:
                notes.append('考勤快照早于报工记录，需重新同步后核实零打卡情况。')
                continue
            yield Observation('report_no_punch', key, '已有报工但考勤快照显示零打卡，需核对', 'IMPORTANT',
                              {**info, 'has_punch': False}, href=REPORTS)


def inspect(request, now, previous):
    prior = defaultdict(dict)
    for issue in previous:
        prior[issue.rule][issue.key] = issue
    cutoff = now - timedelta(days=settings.FACTORY_INSPECTION_STALE_DAYS)
    notes = []
    items = list(_approvals(request, cutoff, prior, notes))
    if has_permission(request, punch.VIEW):
        reports = accessible_work_reports(request, permission=punch.VIEW)
        try:
            pending = punch.visible_pending(request)
        except DatabaseMigrationRequired:
            notes.append('打卡报工待核实数据尚不可用，暂不判断人员报工异常。')
        else:
            items.extend(_pending(request, cutoff, prior, pending, reports, notes))
            items.extend(_attendance(request, now, prior, pending, reports, notes))
    else:
        notes.append('人员巡检缺少报工读取权限。')
    return items, list(dict.fromkeys(notes))
