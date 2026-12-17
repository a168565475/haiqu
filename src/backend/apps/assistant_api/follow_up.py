from types import SimpleNamespace

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.samples.models import SampleRequest
from apps.samples.selectors import accessible_sample_requests
from .models import ActionReceipt, AssistantToken, SampleFollowUp
from .orders import StrictInput

REVIEW = 'samples.review_sample_application'
SALT = 'factory-mcp.sample-follow-up'
UNAVAILABLE = {'material_return': '来源未提供：ERP 退料确认时直接入库。',
               'schedule': '来源未提供：ERP 排产保存后直接生效。'}


class LightActionInput(StrictInput):
    phase = serializers.ChoiceField(choices=['preview', 'execute'])
    confirmed = serializers.BooleanField(required=False)
    confirmation = serializers.CharField(required=False, max_length=2048)
    remind_at = serializers.DateTimeField(required=False)
    assignee_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        action = self.context['action']
        for name, needed in [('remind_at', action == 'snooze'), ('assignee_id', action == 'assign')]:
            if (name in attrs) != needed:
                raise ValidationError({name: '此操作需要该参数。' if needed else '此操作不接受该参数。'})
        if attrs['phase'] == 'execute':
            if self.initial_data.get('confirmed') is not True or not attrs.get('confirmation'):
                raise ValidationError('请先预览，再明确确认本次操作。')
        elif 'confirmed' in attrs or 'confirmation' in attrs:
            raise ValidationError('预览仅接受拟变更参数。')
        return attrs


def can_review(request):
    return request.user.has_perm(REVIEW) and has_permission(request, REVIEW)


def visible_samples(request):
    return accessible_sample_requests(request, 'review_sample_application').filter(
        archived_at=None, customer_account__archived_at__isnull=True)


def state(sample):
    follow = getattr(sample, 'muse_follow_up', None)
    if follow is None or follow.source_updated_at != sample.updated_at:
        return {'revision': 0, 'assignee_id': None, 'acknowledged_by': None, 'acknowledged_at': None, 'remind_at': None}
    return {'revision': follow.revision, 'assignee_id': str(follow.assignee_id) if follow.assignee_id else None,
            'acknowledged_by': str(follow.acknowledged_by_id) if follow.acknowledged_by_id else None,
            'acknowledged_at': follow.acknowledged_at.isoformat() if follow.acknowledged_at else None,
            'remind_at': follow.remind_at.isoformat() if follow.remind_at else None}


def item_list(request, *, remind_only=False):
    allowed = can_review(request)
    rows = []
    if allowed:
        now = timezone.now()
        samples = visible_samples(request).filter(status='DIRECTOR_REVIEW').select_related('muse_follow_up').prefetch_related('products__details')
        for sample in samples.order_by('updated_at', 'pk'):
            current = state(sample)
            due = (current['assignee_id'] in (None, str(request.employee.pk)) and not current['acknowledged_at']
                   and (not current['remind_at'] or sample.muse_follow_up.remind_at <= now))
            if remind_only and not due:
                continue
            rows.append({'id': str(sample.pk), 'kind': 'sample', 'number': sample.request_number,
                         'needs_confirmation': '核对样品申请中的产品及要求，在 ERP 厂长审核页确认。',
                         'products': [{'name': p.product_name, 'details': [{'color': d.color_name_snapshot,
                             'quantity': d.sample_quantity} for d in p.details.all()]} for p in sample.products.all()],
                         'requested_due_at': sample.requested_due_at, 'sample_due_date': sample.sample_due_date, 'waiting_since': sample.updated_at,
                         'href': f'/samples/{sample.pk}/director-review', 'follow_up': current, 'remind_now': due})
    sources = {'sample': '可读取' if allowed else '当前员工无样品确认权限', **UNAVAILABLE}
    warnings = list(UNAVAILABLE.values())
    if not allowed:
        warnings.append(sources['sample'])
    return {'items': rows, 'count': len(rows), 'sources': sources}, warnings


def proposal(request, sample, action, args):
    changes = {}
    if action == 'snooze':
        if args['remind_at'] <= timezone.now():
            raise ValidationError({'remind_at': '提醒时间必须晚于当前时间。'})
        changes = {'remind_at': args['remind_at'].isoformat(), 'acknowledged_by': None, 'acknowledged_at': None}
    elif action == 'assign':
        target = Employee.objects.select_related('user').filter(pk=args['assignee_id'], status='ACTIVE',
            archived_at=None, user__is_active=True).first()
        if target is None:
            raise ValidationError({'assignee_id': '需要具有该样品处理权限的在职员工。'})
        access = SimpleNamespace(user=target.user, employee=target, parser_context={}, method='GET')
        if not can_review(access) or not visible_samples(access).filter(pk=sample.pk).exists():
            raise ValidationError({'assignee_id': '需要具有该样品处理权限的在职员工。'})
        changes = {'assignee_id': str(target.pk), 'acknowledged_by': None, 'acknowledged_at': None, 'remind_at': None}
    else:
        changes = {'acknowledged_by': str(request.employee.pk), 'acknowledged_at': '执行时间', 'remind_at': None}
    return {'item_id': str(sample.pk), 'number': sample.request_number, 'operation': action,
            'before': state(sample), 'changes': changes, 'href': f'/samples/{sample.pk}/director-review',
            **({'assignee_name': target.display_name} if action == 'assign' else {})}


def handle_action(request, pk, action, args, key):
    if not can_review(request):
        raise PermissionDenied('当前员工没有样品确认权限。')
    normalized = {k: str(args[k]) for k in ('assignee_id', 'remind_at') if k in args}
    identity = [str(request.employee.pk), request.auth.issued_at.isoformat(), str(pk), action, key, normalized]
    query = SampleRequest.objects.filter(pk__in=visible_samples(request).values('pk'))
    if args['phase'] == 'preview':
        sample = get_object_or_404(query.select_related('muse_follow_up'), pk=pk)
        if sample.status != 'DIRECTOR_REVIEW':
            raise Conflict('该样品已不在厂长确认环节。')
        plan = proposal(request, sample, action, args)
        proof = signing.dumps([identity, sample.updated_at.isoformat(), plan['before']['revision']], salt=SALT)
        return {**plan, 'confirmation': proof, 'applied': False}
    try:
        claims = signing.loads(args['confirmation'], salt=SALT)
    except signing.BadSignature as error:
        raise Conflict('预览确认凭据无效。') from error
    if claims[0] != identity:
        raise Conflict('人员、目标、参数或幂等键已变化，请重新预览。')
    fingerprint = salted_hmac(SALT, signing.JSONSerializer().dumps(claims), algorithm='sha256').hexdigest()
    with transaction.atomic():
        # 同一员工的执行先串行化，避免同键并发用于不同事项。
        get_object_or_404(AssistantToken.objects.select_for_update(), pk=request.auth.pk, digest=request.auth.digest,
                          can_act=True, revoked_at=None)
        sample = get_object_or_404(query.select_for_update(of=('self',)), pk=pk)
        saved = ActionReceipt.objects.filter(actor=request.employee, key=key).first()
        if saved:
            if saved.confirmation_hash != fingerprint:
                raise Conflict('该幂等键已用于其他预览。')
            return {**saved.receipt, 'replayed': True}
        try:
            signing.loads(args['confirmation'], salt=SALT, max_age=900)
        except signing.SignatureExpired as error:
            raise Conflict('预览已过期，请重新预览。') from error
        if sample.status != 'DIRECTOR_REVIEW' or claims[1:] != [sample.updated_at.isoformat(), state(sample)['revision']]:
            raise Conflict('样品或跟进记录已变化，请重新预览。')
        plan = proposal(request, sample, action, args)
        before = plan['before']
        follow = getattr(sample, 'muse_follow_up', None) or SampleFollowUp(sample=sample)
        changes = {**before, **plan['changes']}
        follow.source_updated_at = sample.updated_at
        follow.revision = before['revision'] + 1
        follow.assignee_id = changes['assignee_id']
        follow.acknowledged_by_id = changes['acknowledged_by']
        follow.acknowledged_at = timezone.now() if action == 'ack' else None
        follow.remind_at = args.get('remind_at')
        follow.save()
        sample.muse_follow_up = follow
        after = state(sample)
        log = write_audit_log(object_type='MUSE_SAMPLE_FOLLOW_UP', object_id=pk,
            action='ASSISTANT_' + action.upper(), actor_employee=request.employee, request=request,
            before_data=before, after_data={**after, 'source': 'factory_mcp', 'item_number': sample.request_number})
        receipt = {'item_id': str(pk), 'operation': action, 'applied': True, 'replayed': False,
                   'state': after, 'audit_id': str(log.pk), 'executed_at': log.occurred_at.isoformat()}
        ActionReceipt.objects.create(actor=request.employee, key=key, confirmation_hash=fingerprint, receipt=receipt)
        return receipt
