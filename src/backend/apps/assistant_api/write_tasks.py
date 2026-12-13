from apps.production_tasks import services
from apps.production_tasks.api.serializers import (
    ProductionTaskCompleteSerializer, ProductionTaskPmcDecisionSerializer, ProductionTaskReasonSerializer, ProductionTaskStartSerializer,
)
from apps.production_tasks.selectors import accessible_production_tasks
from apps.samples.api.application_serializers import SampleApplicationReviewSerializer
from apps.samples.application_services import review_application
from rest_framework.exceptions import PermissionDenied

from .follow_up import can_review, visible_samples
from .write_actions import BoundAction, fields, locked, validated, versioned

TASK_PERMISSIONS = {
    'task-submit': 'production_tasks.submit_productiontask', 'task-pmc': 'production_tasks.confirm_productiontask',
    'task-start': 'production_tasks.start_productiontask', 'task-pause': 'access_control.pause_productiontask',
    'task-resume': 'access_control.resume_productiontask', 'task-finish': 'access_control.finish_productiontask',
    'task-cancel': 'access_control.cancel_productiontask',
}


def bind_task(request, action, pk, params, request_id):
    task = locked(accessible_production_tasks(request, TASK_PERMISSIONS[action]).filter(archived_at=None), pk)
    scoped = versioned(request, task)
    kwargs = {'task': task, 'actor_employee': request.employee, 'request': scoped}
    if action == 'task-submit':
        fields(params, [])
        service = services.submit_production_task
    elif action == 'task-pmc':
        fields(params, ['follower_ids'])
        kwargs['validated_data'] = validated(ProductionTaskPmcDecisionSerializer,
            {**params, 'decision': 'CONFIRM'}, context={'current_task': task})
        service = services.decide_production_order_by_pmc
    elif action == 'task-start':
        fields(params, ['waiver_reason'])
        data = validated(ProductionTaskStartSerializer, {'start_waiver_reason': params.get('waiver_reason', '')})
        kwargs['waiver_reason'] = data.get('start_waiver_reason', '')
        service = services.start_production_order
    elif action == 'task-finish' and task.sales_order_id:
        fields(params, ['actual_quantity', 'actual_good_quantity', 'reason'])
        kwargs['validated_data'] = validated(ProductionTaskCompleteSerializer, params)
        service = services.complete_production_order
    else:
        kwargs.update(validated(ProductionTaskReasonSerializer, params))
        if action in ('task-pause', 'task-resume'):
            kwargs['paused'] = action == 'task-pause'
            service = services.set_production_task_paused
        else:
            kwargs['target_status'] = 'CANCELLED' if action == 'task-cancel' else 'COMPLETED'
            service = services.close_production_task

    def run(*, preview):
        updated = service(**kwargs, preview=preview)
        result = {'id': str(updated.pk), 'status': updated.status}
        if 'reason' in params:
            result['reason'] = updated.status_reason
        if action == 'task-start':
            result['waiver_reason'] = updated.start_waiver_reason
        if action == 'task-pmc':
            result['follower_ids'] = [str(employee.pk) for employee in kwargs['validated_data']['followers']]
        if action == 'task-finish' and updated.sales_order_id:
            result.update(actual_quantity=str(updated.actual_quantity), actual_good_quantity=str(updated.actual_good_quantity))
        return result

    before = {'task_number': task.task_number, 'status': task.status, 'reason': task.status_reason}
    if action == 'task-pmc':
        before['follower_ids'] = [str(pk) for pk in task.followers.order_by('pk').values_list('pk', flat=True)]
    if action == 'task-finish' and task.sales_order_id:
        before.update(actual_quantity=task.actual_quantity, actual_good_quantity=task.actual_good_quantity)
    if action == 'task-start':
        from apps.boms.models import Bom
        before['schedules'] = [str(pk) for pk in task.production_schedules.filter(record_status='ACTIVE').order_by('pk').values_list('pk', flat=True)]
        before['boms'] = [{'id': str(bom.pk), 'version': bom.version_number, 'status': bom.status}
                          for bom in Bom.objects.filter(production_task=task, archived_at=None)
                          .order_by('product_line_id', '-version_number', '-pk').distinct('product_line_id')]
    return BoundAction(scoped.headers['If-Match'], before, run,
                       '更新本张任务状态。完成及取消后无法通过本接口撤销。')


def bind_sample(request, action, pk, params, request_id):
    if not can_review(request):
        raise PermissionDenied('本人无样品审核权限。')
    sample = locked(visible_samples(request), pk)
    scoped = versioned(request, sample)
    data = validated(SampleApplicationReviewSerializer, params)

    def run(*, preview):
        updated = review_application(sample_id=pk, data=data, request=scoped, preview=preview)
        return {'id': str(pk), 'status': updated.status, 'note': updated.director_note}

    return BoundAction(scoped.headers['If-Match'], {'number': sample.request_number, 'status': sample.status, 'note': sample.director_note},
                       run, '审核结果写入原样品流程；本接口不提供撤销。')
