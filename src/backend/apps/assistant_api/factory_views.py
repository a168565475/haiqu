from django.db import DatabaseError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from .factory_sections import logger, read_section
from .follow_up import LightActionInput, handle_action
from .models import ACT
from .views import FactoryView
from .write_actions import require_factory_operation


class SectionQuery(serializers.Serializer):
    days = serializers.IntegerField(min_value=0, max_value=365, required=False)
    remind_only = serializers.BooleanField(required=False)


class SectionView(FactoryView):
    section = ''

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk=None):
        allowed = {'delivery-risks': {'days'}, 'action-items': {'remind_only'}}.get(self.section, set())
        if set(request.query_params) - allowed:
            raise ValidationError('含本接口未开放的查询参数。')
        query = SectionQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        try:
            data, warnings, links = read_section(request, self.section, query.validated_data, pk)
        except DatabaseError as exc:
            logger.warning('section=%s error=%s', self.section, type(exc).__name__)
            data, warnings, links = None, ['来源数据暂不可用。'], {}
        return self.envelope(data, warnings=warnings, links=links)


@extend_schema_view(get=extend_schema(parameters=[OpenApiParameter('days', int, description='风险窗口天数，0 至 365。')]))
class DeliveryRiskView(SectionView):
    section = 'delivery-risks'


@extend_schema_view(get=extend_schema(parameters=[OpenApiParameter('remind_only', bool, description='仅列出当前本人应跟进的提醒。')]))
class ActionItemsView(SectionView):
    section = 'action-items'


class LightActionView(FactoryView):
    operation = ''
    required_scope = ACT

    @extend_schema(request=LightActionInput, responses=OpenApiTypes.OBJECT, parameters=[
        OpenApiParameter('Idempotency-Key', str, OpenApiParameter.HEADER, required=True)])
    def post(self, request, pk):
        require_factory_operation(self.operation)
        key = serializers.CharField(max_length=128, allow_blank=False).run_validation(request.headers.get('Idempotency-Key'))
        form = LightActionInput(data=request.data, context={'action': self.operation})
        form.is_valid(raise_exception=True)
        return self.envelope(handle_action(request, pk, self.operation, form.validated_data, key))
