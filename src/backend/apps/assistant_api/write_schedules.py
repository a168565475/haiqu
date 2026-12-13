from copy import copy
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.access_control.workshop_scopes import require_schedule_write
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.production_scheduling import services
from apps.production_scheduling.api.completion_serializers import ScheduleCompleteSerializer
from apps.production_scheduling.api.serializers import ScheduleCreateSerializer, ScheduleUpdateSerializer, ScheduleProductWriteSerializer, ScheduleVoidSerializer
from apps.production_scheduling.api.views import ProductionScheduleViewSet
from apps.production_scheduling.completion import complete_schedule, _authorized_schedule
from apps.production_scheduling.models import ProductionSchedule
from apps.production_scheduling.selectors import accessible_production_schedules
from apps.production_tasks.selectors import accessible_production_tasks
from apps.production_tasks.services import start_waiver
from apps.production_tasks.workflow import schedulable_task_statuses
from .write_actions import BoundAction, fields, locked, validated, versioned

SCHEDULE_PERMISSIONS = {'schedule-create': 'production_scheduling.add_productionschedule',
    'schedule-update': 'production_scheduling.change_productionschedule', 'schedule-void': 'production_scheduling.void_productionschedule',
    'schedule-complete': 'access_control.finish_productiontask'}


def bind_schedule(request, action, pk, params, request_id):
    creating = action == 'schedule-create'
    scoped = copy(request)
    view = ProductionScheduleViewSet()
    view.action = {'schedule-create':'create', 'schedule-update':'partial_update','schedule-void':'void','schedule-complete':'complete'}[action]
    scoped.parser_context = {**(request.parser_context or {}), 'view': view}
    view.request = scoped
    if creating:
        task = locked(accessible_production_tasks(scoped).filter(archived_at=None), pk)
        schedule = None
    else:
        schedule = (_authorized_schedule(scoped, pk) if action == 'schedule-complete'
                    else locked(accessible_production_schedules(scoped), pk))
        task = schedule.production_task
    target = task if creating else schedule
    scoped = versioned(scoped, target)
    permission = SCHEDULE_PERMISSIONS[action]
    before = {'task_number': task.task_number, 'task_status': task.status}
    if schedule:
        before.update(number=schedule.schedule_number, status=schedule.record_status)
    if action in ('schedule-create', 'schedule-update'):
        allowed = ['items','planned_start_date','planned_end_date']
        fields(params, allowed + (['waiver_reason'] if creating else []))
        payload = {k:v for k,v in params.items() if k in allowed}
        revision = services.source_revision(task, list(task.products.all()))
        payload['source_revision_hash'] = revision
        if creating:
            payload.update(production_task_id=pk, client_request_id=request_id)
        data = validated(ScheduleCreateSerializer if creating else ScheduleUpdateSerializer, payload)
        for row in params['items']:
            fields(row, ScheduleProductWriteSerializer().fields)
        waiver = params.get('waiver_reason', '')
        if not isinstance(waiver, str) or len(waiver)>1000:
            raise ValidationError({'waiver_reason':'须填写不超过 1000 字的文字。'})
        if schedule:
            snapshot = services.schedule_audit_snapshot(schedule)
            before['products'] = snapshot['products']
        craft_ids = {cid for i in data['items'] for cid in i['craft_ids']}
        require_schedule_write(scoped, permission, craft_ids, schedule, task_id=task.pk)
        def run(*, preview):
            statuses = None if creating else {*schedulable_task_statuses(), 'IN_PRODUCTION'}
            current, line_map, rev, _ = services._validated_source(task.pk, data['items'], revision, statuses, all_boms=creating)
            if creating and ProductionSchedule.objects.filter(production_task=current, record_status='ACTIVE').exists():
                raise Conflict('本任务已有有效排产。')
            if schedule and schedule.record_status != 'ACTIVE':
                raise Conflict('已作废排产不能编辑。')
            if creating:
                start_waiver(current, waiver)
            services._validated_crafts(data['items'])
            services._set_task_plan_dates(current, data)
            for item in data['items']:
                if item['planned_quantity'] > line_map[item['product_line_id']].quantity:
                    raise ValidationError({'items':'排产数量不能超过任务产品数量。'})
            result = {'task_status':'IN_PRODUCTION' if creating else current.status, 'source_version':rev}
            if preview:
                return result
            if creating:
                saved = services.create_schedule(validated_data=data, actor_employee=request.employee, request=scoped)
                if waiver.strip():
                    current.start_waiver_reason = waiver.strip()
                    current.start_waiver_by_employee = request.employee
                    current.start_waiver_at = timezone.now()
                    current.save(update_fields=['start_waiver_reason','start_waiver_by_employee','start_waiver_at'])
            else:
                saved = services.update_schedule(schedule_id=pk, validated_data=data, actor_employee=request.employee, request=scoped)
            return {**result, 'schedule_id': str(saved.pk), 'schedule_number':saved.schedule_number}
        effect = '保存整张排产。新建有效排产同时将任务置为生产中，已有排产可按 ERP 作废规则处理。'
    elif action == 'schedule-void':
        require_schedule_write(scoped, permission, set(), schedule)
        data = validated(ScheduleVoidSerializer, params)
        def run(*, preview):
            result = services.void_schedule(schedule_id=pk, actor_employee=request.employee, request=scoped, preview=preview, **data)
            if preview:
                changed, task_status = result
            else:
                changed = result
                task.refresh_from_db(fields=['status'])
                task_status = task.status
            return {'schedule_id':str(pk), 'status':changed.record_status, 'task_status':task_status}
        effect = '作废排产并按原服务恢复关联任务状态；无撤销入口。'
    else:
        fields(params,['reason'])
        data = validated(ScheduleCompleteSerializer,{**params,'task_etag':etag_for_instance(task)})
        def run(*, preview):
            _, result = complete_schedule(schedule_id=pk, validated_data=data, request=scoped, preview=preview)
            return {'schedule_id':str(pk), 'task_status':result['production_task_status'], 'progress':result['progress'], 'task_version':data['task_etag']}
        effect = '四项进度均达 100% 后完结关联生产任务。此次仅确认生产状态，无撤销入口。'
    return BoundAction(scoped.headers['If-Match'], before, run, effect)
