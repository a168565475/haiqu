from copy import deepcopy
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.access_control.resource_scopes import has_resource_grant
from apps.access_control.workshop_scopes import filter_task_products
from apps.core.api.exceptions import Conflict
from apps.production_tasks.models import ProductionTaskProduct
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workshop_reporting.approval import can_decide, final_approver
from apps.workshop_reporting.api.serializers import CommentSerializer, WageSchemeApprovalSerializer, WageSchemeWriteSerializer
from apps.workshop_reporting.api.views import _ensure_workshop_scope
from apps.workshop_reporting.models import WAITING_SCHEME_STATUSES, WageSchemeStatus
from apps.workshop_reporting.selectors import accessible_wage_schemes
from apps.workshop_reporting.services import EDITABLE_SCHEME_STATUSES, approve_scheme, create_scheme, return_scheme, submit_scheme, withdraw_scheme
from apps.workshop_reporting.task_wages import apply_wage_action, group_versions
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


DECIDE, HAND_IN = 'workshop_reporting.approve_wagescheme', 'workshop_reporting.submit_wagescheme'
# 工价方案页上的四个按钮，站内智能体的卡上点的就是它们；外部连接没有这几项
SITE_WAGE_ACTIONS = {'wage-decide':(DECIDE, ('APPROVE', 'RETURN')), 'wage-hand-in':(HAND_IN, ('SUBMIT',)), 'wage-withdraw':(HAND_IN, ('WITHDRAW',))}
SERVICES = {'APPROVE':approve_scheme, 'RETURN':return_scheme, 'SUBMIT':submit_scheme, 'WITHDRAW':withdraw_scheme}
PREVIEWED = ('APPROVE', 'SUBMIT')  # 现有服务能只读预览的


def _submission(scheme):
    return scheme.events.filter(action='SUBMITTED').select_related('actor_employee').order_by('-scheme_revision', '-created_at', '-pk').first()


def _his_turn(request, action, scheme):
    if action == 'wage-decide':
        return can_decide(request, scheme)
    if action == 'wage-hand-in':
        return scheme.status in EDITABLE_SCHEME_STATUSES
    submitted = _submission(scheme)
    return scheme.status in WAITING_SCHEME_STATUSES and submitted is not None and submitted.actor_employee_id == request.employee.pk


def _after(scheme, decision):
    status = {'RETURN':WageSchemeStatus.RETURNED, 'SUBMIT':WageSchemeStatus.PENDING_APPROVAL, 'WITHDRAW':WageSchemeStatus.DRAFT}.get(decision)
    if status:
        return {'status': str(status)}
    approver = final_approver()
    if approver and scheme.status == WageSchemeStatus.PENDING_APPROVAL:
        return {'status': str(WageSchemeStatus.PENDING_FINAL), 'next_approver': approver.display_name}
    return {'status': str(WageSchemeStatus.APPROVED), 'effective_from': str(timezone.localdate())}


def bind_site_wage(request, action, pk, params, request_id):
    """批准、退回、交审批、撤回一份工价，和工价方案页上的按钮同一套规则：两级审批、改价的版本、整单几款一起办。

    ``decision`` 不填是先看是哪一份；``seen`` 是本人在卡上看到的那一版。
    """
    permission, decisions = SITE_WAGE_ACTIONS[action]
    fields(params, ['decision', 'comment', 'seen'])
    decision = params.get('decision')
    if decision and decision not in decisions:
        raise ValidationError('这张卡上没有这个按钮。')
    scheme = locked(accessible_wage_schemes(request, permission=permission), pk)
    if not _his_turn(request, action, scheme):
        raise Conflict(f'这份工价现在不能办这一步：{scheme.get_status_display()}。')
    if decision and params.get('seen') != str(scheme.revision):
        raise Conflict('这份工价刚改过，请看过新的再办。')
    comment = validated(CommentSerializer, {'comment': params.get('comment', '')})['comment'].strip()
    if decision == 'RETURN' and len(''.join(comment.split())) < 2:
        raise ValidationError('退回要写原因，至少 2 个字。')
    scoped = versioned(request, scheme)
    after = _after(scheme, decision) if decision else {}

    def run(*, preview):
        if decision and (not preview or decision in PREVIEWED):
            apply_wage_action(SERVICES[decision], scheme_id=pk, actor=request.employee, request=scoped,
                              **({} if decision == 'WITHDRAW' else {'comment': comment}), **({'preview': True} if preview else {}))
        return after

    submitted, versions = _submission(scheme), group_versions(scheme)
    returned = scheme.events.filter(action='RETURNED').order_by('-scheme_revision', '-created_at', '-pk').first() if scheme.status == WageSchemeStatus.RETURNED else None
    before = {'task_number': scheme.product_line.production_task.task_number, 'status': scheme.status, 'revision': scheme.revision,
              'products': list(dict.fromkeys(row.product_name_snapshot for row in versions)), 'lines': len(versions),
              'workshop': scheme.workshop.name, 'craft': scheme.scope_craft.name, 'change': bool(scheme.parent_scheme_id),
              'by': submitted.actor_employee.display_name if submitted else scheme.created_by_employee.display_name,
              'returned': returned.comment if returned else ''}
    return BoundAction(scoped.headers['If-Match'], before, run, '工价方案页上的同一个按钮。')
