from copy import deepcopy
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from apps.access_control.resource_scopes import has_resource_grant
from apps.access_control.workshop_scopes import filter_task_products
from apps.core.api.exceptions import Conflict
from apps.production_tasks.models import ProductionTaskProduct
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workshop_reporting.api.serializers import CommentSerializer, WageSchemeApprovalSerializer, WageSchemeWriteSerializer
from apps.workshop_reporting.api.views import _ensure_workshop_scope
from apps.workshop_reporting.selectors import accessible_wage_schemes
from apps.workshop_reporting.services import approve_scheme, create_scheme, submit_scheme
from .write_actions import BoundAction, fields, locked, validated, versioned

WAGE_PERMISSIONS = {'wage-create':'workshop_reporting.add_wagescheme', 'wage-submit':'workshop_reporting.submit_wagescheme',
                    'wage-approve':'workshop_reporting.approve_wagescheme'}


def bind_wage(request, action, pk, params, request_id):
    permission = WAGE_PERMISSIONS[action]
    if action == 'wage-create':
        fields(params, ['workshop_id','schedule_product_id','craft_ids','operation_product_name','remark','lines'])
        data = validated(WageSchemeWriteSerializer, {**params, 'product_line_id':pk})
        for row in params['lines']:
            fields(row, ['craft_id','operation_id','bom_line_id','bom_line_ids','display_name','counting_mode',
                         'production_description','declared_price','status','note'])
        _ensure_workshop_scope(request, data['workshop_id'], permission=permission)
        products = ProductionTaskProduct.objects.all()
        if has_resource_grant(request, permission, 'WORKSHOP'):
            products = filter_task_products(products, request, permission)
        else:
            products = products.filter(production_task__in=accessible_production_tasks(request, 'production_tasks.view_productiontask'))
        product = locked(products, pk)
        scoped = versioned(request, product)
        def run(*, preview):
            created = create_scheme(data=deepcopy(data), actor=request.employee, request=scoped, preview=preview)
            if preview:
                scheme, lines = created
            else:
                scheme, lines = created, created.lines.order_by('line_number')
            result = {'status': scheme.status, 'lines': [
                {'number': line.line_number, 'work_item': line.display_name_snapshot,
                 'operation': line.operation_name_snapshot, 'unit': line.unit_name_snapshot,
                 'counting_mode': line.counting_mode, 'required_quantity': (format(line.required_quantity_snapshot, '.4f')
                    if line.required_quantity_snapshot is not None else None)}
                for line in lines]}
            if not preview:
                result.update(id=str(scheme.pk), number=scheme.scheme_number)
            return result
        before = {'product':product.product_name_snapshot, 'task_number':product.production_task.task_number}
        effect = '新建一份单产品工价草稿，填入本次申报工价。'
    else:
        scheme = locked(accessible_wage_schemes(request, permission=permission), pk)
        _ensure_workshop_scope(request, scheme.workshop_id, permission=permission)
        scoped = versioned(request, scheme)
        data = validated(CommentSerializer if action=='wage-submit' else WageSchemeApprovalSerializer, params)
        if scheme.parent_scheme_id:
            raise Conflict('现有工价的变更版本须通过 ERP 原流程办理。')
        if action == 'wage-approve':
            data.setdefault('effective_from', timezone.localdate())
        if getattr(scheme, "task_group_id", None):
            raise Conflict('整单工价涉及多份方案，本入口仅办理单份方案。')
        def run(*, preview):
            if action=='wage-approve':
                submitter = scheme.events.filter(action='SUBMITTED').order_by('-scheme_revision','-created_at','-pk').first()
                if request.employee.pk in (scheme.created_by_employee_id, submitter.actor_employee_id if submitter else None):
                    raise PermissionDenied('不能批准本人创建或送审的工价方案。')
            service = submit_scheme if action=='wage-submit' else approve_scheme
            changed = service(scheme_id=pk, actor=request.employee, request=scoped, preview=preview, **data)
            result = {'id': str(pk), 'number': scheme.scheme_number, 'status': changed.status}
            if action == 'wage-approve' and changed.status == 'APPROVED':  # 还要总经理批的，这时没有生效日期
                result.update(effective_from=str(changed.effective_from), effective_to=str(changed.effective_to) if changed.effective_to else None)
            return result
        before = {'number': scheme.scheme_number, 'status': scheme.status, 'revision': scheme.revision,
                  'workshop': scheme.workshop.name, 'product': scheme.product_name_snapshot,
                  'lines': list(scheme.lines.order_by('line_number').values('line_number', 'display_name_snapshot',
                                'operation_name_snapshot', 'unit_name_snapshot', 'status'))}
        effect = '按 ERP 流程送审或批准工价方案；本接口不提供撤销。'
    return BoundAction(scoped.headers['If-Match'], before, run, effect)
