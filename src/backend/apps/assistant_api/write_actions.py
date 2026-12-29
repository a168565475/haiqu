"""第三期单对象写操作的确认、幂等回执和执行审计。"""
from copy import copy
from dataclasses import dataclass
from collections.abc import Callable
import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from .models import ActionReceipt, AssistantToken
from .orders import StrictInput

SALT = 'factory-mcp.operation'


class WriteInput(StrictInput):
    phase = serializers.ChoiceField(choices=['preview', 'execute'])
    parameters = serializers.DictField(default=dict)
    confirmed = serializers.BooleanField(required=False)
    confirmation = serializers.CharField(max_length=2048, required=False)

    def validate(self, attrs):
        if attrs['phase'] == 'execute':
            if self.initial_data.get('confirmed') is not True or not attrs.get('confirmation'):
                raise ValidationError('执行前须先预览并明确确认。')
        elif 'confirmed' in attrs or 'confirmation' in attrs:
            raise ValidationError('预览只需填写操作参数。')
        return attrs


def fields(data, allowed):
    if not isinstance(data, dict) or set(data) - set(allowed):
        raise ValidationError('含本操作未开放的字段。')


def validated(form, data, **kwargs):
    serializer = form(data=data, **kwargs)
    fields(data, serializer.fields)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, cls=DjangoJSONEncoder, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass
class BoundAction:
    version: str
    before: dict
    run: Callable[..., dict]
    effect: str


def versioned(request, instance):
    scoped = copy(request)
    scoped.headers = {**request.headers, 'If-Match': etag_for_instance(instance)}
    return scoped


def locked(query, pk):
    visible_ids = query.filter(pk=pk).order_by().values('pk')
    return get_object_or_404(query.model.objects.select_for_update(), pk=pk, pk__in=visible_ids)


def preview_query(execute, sql, params, many, context):
    # 预览可使用原服务的行锁与保存点；拒绝实际写入和取序号。
    command = sql.lstrip().split(None, 1)[0].upper()
    if command not in {'SELECT', 'SAVEPOINT', 'RELEASE', 'ROLLBACK'} or 'nextval(' in sql.lower():
        raise Conflict('来源服务的这项操作缺少只读预览，无法确认。')
    return execute(sql, params, many, context)


class TokenCredential:
    """外部连接的凭证：开放名单看环境变量，执行时锁住并核对访问令牌。ERP 站内的见 apps/assistant/proposals.py。"""
    source = 'factory_mcp'
    trace = {}

    def __init__(self, request):
        self.request, self.issued_at = request, request.auth.issued_at

    def require_open(self, action):
        enabled = settings.ASSISTANT_FACTORY_WRITE_OPERATIONS
        if '*' not in enabled and action not in enabled:
            raise PermissionDenied('本环境尚未开放该操作。')

    def lock(self):
        if not AssistantToken.objects.select_for_update().filter(
                pk=self.request.auth.pk, digest=self.request.auth.digest, revoked_at=None, can_act=True).first():
            raise AuthenticationFailed('凭据已失效。')


@transaction.atomic
def perform(request, action, pk, form, key, credential=None):
    from .write_catalog import OPERATIONS, SITE_ONLY
    credential = credential or TokenCredential(request)
    credential.require_open(action)
    permission, bind = SITE_ONLY[action] if action in SITE_ONLY and credential.source == 'erp_assistant' else OPERATIONS[action]
    if not has_permission(request, permission):
        raise PermissionDenied('本人没有该 ERP 操作权限。')
    executing = form['phase'] == 'execute'
    if executing:
        credential.lock()
    params = form['parameters']
    identity = digest([str(request.employee.pk), credential.issued_at.isoformat(), key, action, str(pk), params])
    request_id = uuid5(NAMESPACE_URL, SALT + identity)
    with connection.execute_wrapper(preview_query):
        entry = bind(request, action, pk, params, request_id)
    if executing:
        try:
            claims = signing.loads(form['confirmation'], salt=SALT)
        except signing.BadSignature as error:
            raise Conflict('确认凭据无效，请重新预览。') from error
        if claims['request'] != identity:
            raise Conflict('人员、参数、目标或幂等键发生变化。')
        saved = ActionReceipt.objects.filter(actor=request.employee, key=key).first()
        if saved:
            if saved.confirmation_hash != digest(claims):
                raise Conflict('该幂等键已用于其他操作。')
            return {**saved.receipt, 'replayed': True}
        try:
            signing.loads(form['confirmation'], salt=SALT, max_age=900)
        except signing.SignatureExpired as error:
            raise Conflict('确认已过期，请重新预览。') from error
        if claims['version'] != entry.version:
            raise Conflict('业务资料已有更新，请重新预览。')
    with connection.execute_wrapper(preview_query):
        changes = entry.run(preview=True)
    summary = {'operation': action, 'target_id': str(pk), 'before': entry.before,
               'parameters': params, 'after': changes, 'effect': entry.effect}
    proof = {'request': identity, 'version': entry.version, 'proposal': digest(summary)}
    if not executing:
        return {**summary, 'applied': False, 'confirmation': signing.dumps(proof, salt=SALT)}
    if claims != proof:
        raise Conflict('预览内容已变化，请重新确认。')
    outcome = entry.run(preview=False)
    log = write_audit_log(object_type='MUSE_FACTORY_OPERATION', object_id=pk, action=action,
        actor_employee=request.employee, before_data=entry.before,
        after_data={'source': credential.source, 'parameters': params, 'result': outcome, **credential.trace}, request=request)
    receipt = {'operation': action, 'target_id': str(pk), 'applied': True, 'replayed': False,
               'audit_id': str(log.pk), 'executed_at': log.occurred_at.isoformat(), 'result': outcome}
    ActionReceipt.objects.create(actor=request.employee, key=key, confirmation_hash=digest(proof), receipt=receipt)
    return receipt
