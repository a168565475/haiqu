"""厂长工作安排的 MCP 参数、只读预览和签名回执。员工反馈只能通过本人 ERP 登录态提交。"""
from django.core import signing
from django.db import connection, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from apps.core.api.exceptions import Conflict
from apps.workflow.factory_selectors import detail_work, get_work, list_work, search_assignees
from .models import ActionReceipt, AssistantToken
from .orders import StrictInput
from .write_actions import WriteInput, digest, preview_query, validated

SALT = 'factory-mcp.work'
PRIORITIES = ('NORMAL', 'HIGH', 'URGENT')


class Deadline(serializers.DateTimeField):
    def enforce_timezone(self, value):
        if timezone.is_naive(value):
            raise serializers.ValidationError('截止时间须含时区，例如 2027-01-08T17:00:00+08:00。')
        return super().enforce_timezone(value)


class CreateInput(StrictInput):
    title = serializers.CharField(max_length=250)
    description = serializers.CharField(max_length=1000, allow_blank=True, default='')
    assignee_id = serializers.UUIDField()
    task_number = serializers.CharField(max_length=50, default='')
    priority = serializers.ChoiceField(choices=PRIORITIES, default='NORMAL')
    due_at = Deadline()
    criteria = serializers.CharField(max_length=500)


class UpdateInput(StrictInput):
    assignee_id = serializers.UUIDField(required=False)
    priority = serializers.ChoiceField(choices=PRIORITIES, required=False)
    due_at = Deadline(required=False)
    reason = serializers.CharField(max_length=500)


class RemindInput(StrictInput):
    note = serializers.CharField(max_length=1000)


class VerifyInput(RemindInput):
    decision = serializers.ChoiceField(choices=('approve', 'return'))
    due_at = Deadline(required=False)


class ListInput(StrictInput):
    status = serializers.ChoiceField(choices=('OPEN', 'PENDING', 'IN_PROGRESS', 'BLOCKED', 'SUBMITTED', 'COMPLETED'),
                                     required=False)
    overdue = serializers.BooleanField(required=False)
    task_number = serializers.CharField(max_length=50, required=False)
    number = serializers.CharField(max_length=50, required=False)
    assignee_id = serializers.UUIDField(required=False)
    due_on = serializers.DateField(required=False)
    attention_only = serializers.BooleanField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100000, required=False)


INPUTS = {'work-create': CreateInput, 'work-update': UpdateInput, 'work-remind': RemindInput, 'work-verify': VerifyInput,
          'work-ask': RemindInput}


def read_work(request, action, args):
    if action == 'work-assignees':
        return search_assignees(request, serializers.CharField(max_length=100).run_validation(args['q']))
    if action == 'work-list':
        return list_work(request, **validated(ListInput, args))
    return detail_work(request, serializers.UUIDField().run_validation(args['id']))


def perform_work(request, action, args, key, credential=None):
    from apps.workflow.factory_services import plan_work

    return perform_confirmed(request, action, args, key, SALT, INPUTS[action], plan_work, get_work, credential)


@transaction.atomic
def perform_confirmed(request, action, args, key, salt, input_class, plan, check_access, credential=None):
    # 工作安排与异常操作复用签名、重放校验和员工凭据行锁，各自隔离签名用途。
    # credential 是 ERP 站内确认卡的凭证，不传就是外部连接的令牌。
    pk = serializers.UUIDField().run_validation(args.pop('id')) if 'id' in args else None
    key = serializers.CharField(max_length=128, trim_whitespace=False).run_validation(key)
    form = validated(WriteInput, args)
    data = validated(input_class, form['parameters'])
    issued_at = (credential or request.auth).issued_at
    identity = digest([request.employee.pk, issued_at.isoformat(), key, action, pk, form['parameters']])
    operation = action.split('-', 1)[1]
    if form['phase'] == 'preview':
        with connection.execute_wrapper(preview_query):
            proposal = plan(request, operation, pk, data)
        proof = signing.dumps([identity, digest(proposal)], salt=salt)
        return {**proposal, 'applied': False, 'confirmation': proof}

    # 与同用户其他 MCP 操作共用凭据行锁，按员工和幂等键串行保存回执。
    if credential:
        credential.lock()
    elif not AssistantToken.objects.select_for_update().filter(
            pk=request.auth.pk, digest=request.auth.digest, can_act=True, revoked_at=None).first():
        raise AuthenticationFailed('当前连接已失效。')
    try:
        claims = signing.loads(form['confirmation'], salt=salt)
    except signing.BadSignature as error:
        raise Conflict('确认凭据无效，请重新预览。') from error
    if claims[0] != identity:
        raise Conflict('人员、操作、参数、目标或幂等键发生变化，请重新预览。')
    saved = ActionReceipt.objects.filter(actor=request.employee, key=key).first()
    if saved:
        if saved.confirmation_hash != digest(claims):
            raise Conflict('该幂等键已用于其他操作。')
        # 原回执可能包含员工反馈，权限收窄后不再返回。
        check_access(request, saved.receipt['target_id'])
        return {**saved.receipt, 'replayed': True}
    try:
        signing.loads(form['confirmation'], salt=salt, max_age=900)
    except signing.SignatureExpired as error:
        raise Conflict('预览凭据已过期，请重新预览。') from error
    with connection.execute_wrapper(preview_query):
        proposal, apply = plan(request, operation, pk, data, execute=True)
    if claims[1] != digest(proposal):
        raise Conflict('记录版本或预览内容已变化，请重新确认。')
    result = apply()
    receipt = {'operation': action, 'target_id': result['id'], 'applied': True, 'replayed': False,
               'audit_id': result.pop('audit_id'), 'executed_at': result.pop('executed_at'), 'result': result}
    ActionReceipt.objects.create(actor=request.employee, key=key, confirmation_hash=digest(claims), receipt=receipt)
    return receipt
