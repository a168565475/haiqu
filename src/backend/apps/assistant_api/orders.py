from uuid import NAMESPACE_URL, UUID, uuid5

from django.core import signing
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.outsourcing.api.tube_serializers import TubeCreateLineSerializer, TubeOrderWriteSerializer
from apps.outsourcing.material_flow import lock_request
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.plan_services import create_plan, plan_source_context, preview_tube_plan
from apps.outsourcing.services import _json_hash
from apps.outsourcing.tube_selectors import (
    CREATE_PERMISSION, require_saved_order_access, source_factories, source_product, visible_products,
)
from apps.outsourcing.tube_services import _json
from .models import AssistantToken, PLAN_CREATE


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - self.fields.keys():
            raise serializers.ValidationError('请求含未开放的字段。')
        return super().to_internal_value(data)


class FactoryLine(StrictInput):
    component_identity = serializers.UUIDField(required=False)
    part_name = serializers.CharField(max_length=200, required=False)
    factory_id = serializers.UUIDField(required=False)
    factory_name = serializers.CharField(max_length=200, required=False)
    quantity = serializers.IntegerField(min_value=1)
    unit_price = TubeCreateLineSerializer().fields['unit_price']
    price_unit = TubeCreateLineSerializer().fields['price_unit']
    expected_return_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if ('factory_id' in attrs) == ('factory_name' in attrs) or ('component_identity' in attrs) == ('part_name' in attrs):
            raise serializers.ValidationError('请分别用名称或 ID 指定一个加工厂和一个部位。')
        if attrs.get('unit_price') is None:
            raise serializers.ValidationError('请填写本次加工单价。')
        return attrs


class PlanInput(StrictInput):
    task_number = serializers.CharField(max_length=80)
    schedule_product_id = serializers.UUIDField(required=False)
    planned_dispatch_date = serializers.DateField()
    expected_return_date = serializers.DateField()
    lines = FactoryLine(many=True, allow_empty=False, max_length=500)
    remark = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')


class ConfirmInput(StrictInput):
    order = PlanInput()
    confirmation = serializers.CharField(max_length=2048)
    confirmed = serializers.BooleanField()

    def validate_confirmed(self, value):
        if self.initial_data.get('confirmed') is not True:
            raise serializers.ValidationError('请先由厂长确认预览。')
        return value


def only_match(values, field, message):
    values = list(values[:2])
    if len(values) != 1:
        raise serializers.ValidationError({field: message})
    return values[0]


def resolved_order(request, order, request_id, permission):
    products = visible_products(request, permission).filter(schedule__production_task__task_number=order['task_number'])
    if 'schedule_product_id' in order:
        products = products.filter(pk=order['schedule_product_id'])
    product = only_match(products, 'schedule_product_id', '请提供该任务下唯一可办理喷塑的排产产品 ID。')
    product, craft = source_product(request, product.pk, permission, source_kind='METAL')
    factories = source_factories(request, craft, permission)
    rows = []
    if any('part_name' in row for row in order['lines']):
        rows = plan_source_context(schedule_product=product, source_kind='METAL', zone=None, craft=craft, for_plan=True)['rows']
    lines = []
    for line in order['lines']:
        line = dict(line)
        if 'part_name' in line:
            name = line.pop('part_name')
            line['component_identity'] = only_match([r['component_identity'] for r in rows if r['part_name'] == name],
                'part_name', '部位名称未唯一匹配当前 BOM，请核对名称或使用部位 ID。')
        if 'factory_name' in line:
            line['factory_id'] = only_match(factories.filter(name=line.pop('factory_name')).values_list('pk', flat=True),
                'factory_name', '未找到唯一的可用喷塑加工厂，请核对名称或使用加工厂 ID。')
        lines.append(line)
    serializer = TubeOrderWriteSerializer(data={**order, 'lines': lines, 'is_plan': True,
        'schedule_product_id': product.pk, 'source_kind': 'METAL', 'source_revision': '0' * 64,
        'client_request_id': request_id})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


SALT = 'factory-mcp.tube-plan'


def create_permission(request):
    for permission in (CREATE_PERMISSION, PLAN_CREATE):
        if has_permission(request, permission):
            return permission
    raise PermissionDenied('当前员工没有新建管材喷塑总单权限。')


def plan_preview(request, order, request_id, permission):
    data = resolved_order(request, order, request_id, permission)
    product, craft, revision, lines = preview_tube_plan(data=data, request=request, permission=permission)
    dates = [line.expected_return_date or data['expected_return_date'] for line in lines]
    projection = _json({
        'task_number': order['task_number'], 'schedule_product_id': product.pk, 'product': product.product_line.product_name_snapshot,
        'craft': craft.name, 'planned_dispatch_date': data['planned_dispatch_date'], 'expected_return_date': max(dates),
        'remark': data['remark'], 'reserves_inventory': False,
        'lines': [{'part_name': line.snapshot['part_name'], 'component_identity': line.component_identity,
            'factory': line.snapshot['factory_name'], 'factory_id': line.factory_id, 'quantity': line.quantity, 'unit': '支',
            'spray_color': line.snapshot['spray_color'], 'unit_area_sqm': line.unit_area_sqm,
            'price_unit': line.price_unit, 'unit_price': line.unit_price, 'expected_return_date': day}
            for line, day in zip(lines, dates)],
    })
    data['source_revision'] = revision
    return data, projection


def signature_data(request, order, key, credential=None):
    # credential 是 ERP 站内确认卡的凭证，不传就是外部连接的令牌。
    return [str(request.employee.pk), str((credential or request.auth).issued_at), _json_hash([key, _json(order)])]


def preview(request, order, key, credential=None):
    permission = create_permission(request)
    data, projection = plan_preview(request, order, UUID(int=0), permission)
    claims = [*signature_data(request, order, key, credential), data['source_revision'], _json_hash(projection)]
    return {**projection, 'applied': False, 'confirmation': signing.dumps(claims, salt=SALT),
            'effect': '仅建立总单，不预留库存。实际发货另行办理；本接口不提供撤销。'}


@transaction.atomic
def confirm(request, validated, key, credential=None):
    permission = create_permission(request)
    if credential:
        credential.lock()
    elif not AssistantToken.objects.select_for_update().filter(
            pk=request.auth.pk, digest=request.auth.digest, can_act=True, revoked_at=None).first():
        raise PermissionDenied('当前连接已失效。')
    order = validated['order']
    try:
        claims = signing.loads(validated['confirmation'], salt=SALT)
    except signing.BadSignature as exc:
        raise Conflict('预览确认凭据无效，请重新预览。') from exc
    if claims[:3] != signature_data(request, order, key, credential):
        raise Conflict('人员、幂等键或单据内容已变化，请重新预览。')
    request_id = uuid5(NAMESPACE_URL, f'haiqu/assistant/tube/{request.employee.pk}/{key}')
    from apps.inventory.public_stock_cutover import require_business_stock_write
    require_business_stock_write()
    lock_request('tube-create', request_id)
    saved = TubeOutsourcingOrder.objects.filter(client_request_id=request_id).first()
    if saved:
        require_saved_order_access(request, saved, permission)
        if saved.source_snapshot.get('assistant_confirmation') != claims[2:]:
            raise Conflict('此幂等键已用于其他预览。')
        return saved, False
    try:
        signing.loads(validated['confirmation'], salt=SALT, max_age=900)
    except signing.SignatureExpired as exc:
        raise Conflict('预览已过期，请重新确认。') from exc
    data, projection = plan_preview(request, order, request_id, permission)
    if claims[3:] != [data['source_revision'], _json_hash(projection)]:
        raise Conflict('预览后的 BOM、工艺或部位资料已变化，请重新确认。')
    saved, created = create_plan(data=data, request=request, permission=permission)
    saved.source_snapshot = {**saved.source_snapshot, 'assistant_confirmation': claims[2:]}
    saved.save(update_fields=['source_snapshot'])
    write_audit_log(object_type='TUBE_OUTSOURCING_ORDER', object_id=saved.pk, action='ASSISTANT_PLAN_CREATED',
        actor_employee=request.employee, before_data={}, after_data={**projection, 'order_number': saved.order_number,
        **({'source': credential.source, **credential.trace} if credential else {'source': 'factory_mcp'})}, request=request)
    return saved, created
