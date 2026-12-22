from decimal import Decimal

from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field, extend_schema_serializer
from django.db import transaction
from django.db.models import Count, Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.access_control.module_operations import ACTION_OVERRIDES
from apps.access_control.sales_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import DatabaseMigrationRequired
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.outsourcing.models import OutsourcingFactory
from .outsource_payable_models import OutsourcePayable, outsource_payable_enabled, outsource_settlement_enabled
from .payment_status_helper import PAYMENT_STATUS_VALUES, annotate_payable_payment_progress
from .purchase_payable_models import PurchasePayableStatus
from .purchase_payable_serializers import PurchasePayablePageMetaSerializer
from .services import carry_etag


class PayableQuery(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200, allow_blank=True)
    status = serializers.ChoiceField(choices=PAYMENT_STATUS_VALUES, required=False)
    source_kind = serializers.ChoiceField(choices=['QUALITY', 'DIRECT'], required=False)
    month = serializers.RegexField(r'^(?!0000)[0-9]{4}-(0[1-9]|1[0-2])$', required=False)


class ManualDecision(serializers.Serializer):
    id = serializers.UUIDField()
    manual_etag = serializers.CharField(max_length=150)
    decision = serializers.ChoiceField(choices=['COVER', 'INDEPENDENT'])
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal(0), required=False)
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=Decimal(0), required=False)

    def validate(self, attrs):
        if attrs['decision'] == 'COVER' and (not attrs.get('quantity') or attrs.get('amount') is None):
            raise serializers.ValidationError('请填写同一笔覆盖的数量和金额。')
        if 'quantity' in attrs and attrs['quantity'] != attrs['quantity'].to_integral_value():
            raise serializers.ValidationError('重合数量须按原加工件的整数数量填写。')
        if attrs['decision'] == 'INDEPENDENT' and (attrs.get('quantity') or attrs.get('amount')):
            raise serializers.ValidationError('不同业务的重合量和金额须为零。')
        return attrs


class ReviewInput(serializers.Serializer):
    manual_reviews = ManualDecision(many=True, allow_empty=False)

    def validate_manual_reviews(self, entries):
        if len({entry['id'] for entry in entries}) != len(entries):
            raise serializers.ValidationError('同一笔手录行请只提交一次。')
        return entries


class PriceInput(ReviewInput):
    manual_reviews = ManualDecision(many=True, required=False)
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal(0))
    factory_id = serializers.UUIDField(required=False)
    unit_area_sqm = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal('0.0001'), required=False)
    coverage_reference = serializers.CharField(max_length=200, allow_blank=True, required=False)
    coverage_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal(0), required=False)
    coverage_amount = serializers.DecimalField(max_digits=22, decimal_places=2, min_value=Decimal(0), required=False)
    confirm = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if self.initial_data.keys() - self.fields.keys():
            raise serializers.ValidationError('核价只允许提交单价、待补加工厂或面积及旧账核对信息。')
        coverage = {'coverage_reference', 'coverage_quantity', 'coverage_amount'}
        if attrs.keys() & coverage:
            if not coverage <= attrs.keys():
                raise serializers.ValidationError('请一起填写旧账凭证、覆盖数量和金额。')
            if attrs['coverage_reference'] and not attrs['coverage_quantity']:
                raise serializers.ValidationError('旧账覆盖数量须大于零。')
            if attrs['coverage_quantity'] != attrs['coverage_quantity'].to_integral_value():
                raise serializers.ValidationError('旧账覆盖数量须按原加工件的整数数量填写。')
            if not attrs['coverage_reference'] and (attrs['coverage_quantity'] or attrs['coverage_amount']):
                raise serializers.ValidationError('请填写可查的原账凭证及行号。')
        return attrs


class PayableRow(serializers.ModelSerializer):
    factory_id = serializers.UUIDField(allow_null=True)
    adjustment_of_id = serializers.UUIDField(allow_null=True)
    business_month = serializers.DateField(format='%Y-%m')
    due_month = serializers.DateField(format='%Y-%m', allow_null=True)
    confirmed_by_name = serializers.CharField(source='confirmed_by_employee.display_name', default='')
    priced_by_name = serializers.CharField(source='pricing_by_employee.display_name', default='')
    coverage_difference = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, allow_null=True)
    paper_coverage_difference = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, allow_null=True)
    manual_coverage_difference = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, allow_null=True)
    paid_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal('0.00'))
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, read_only=True, default=Decimal('0.00'))
    payment_status = serializers.CharField(read_only=True, default='')
    etag = serializers.SerializerMethodField()

    def get_etag(self, obj) -> str:
        return etag_for_instance(obj)

    class Meta:
        model = OutsourcePayable
        fields = ['id','number','source_kind','source_id','source_line_id','source_number','order_id','order_number',
                  'production_task_id','production_task_number','product_name','part_name','craft_name','factory_id',
                  'factory_name','quantity','unit','business_date','business_month','payment_term_months','due_month',
                  'price_unit','unit_area_sqm','reference_unit_price','unit_price','amount','paid_amount',
                  'remaining_amount','status','payment_status','source_snapshot',
                  'coverage_reference','coverage_quantity','coverage_amount','coverage_difference','adjustment_of_id',
                  'paper_coverage_difference','manual_coverage_difference',
                  'manual_coverage_quantity','manual_coverage_amount','prior_quantity','prior_amount',
                  'confirmed_by_name','confirmed_at','priced_by_name','priced_at','etag']


@extend_schema_serializer(many=False)
class PayablePage(serializers.Serializer):
    data = PayableRow(many=True)
    meta = PurchasePayablePageMetaSerializer()


class ManualCandidate(serializers.Serializer):
    id = serializers.UUIDField()
    etag = serializers.CharField()
    number = serializers.CharField()
    line_number = serializers.IntegerField()
    item_name = serializers.CharField()
    unit = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True)
    status = serializers.CharField()
    editable = serializers.BooleanField()
    decision = serializers.CharField(allow_blank=True)
    covered_quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    covered_amount = serializers.DecimalField(max_digits=22, decimal_places=2)


class PayableDetail(PayableRow):
    offset_amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True, default=None)
    remaining_amount = serializers.DecimalField(max_digits=22, decimal_places=2, allow_null=True, default=None)
    manual_candidates = serializers.SerializerMethodField()

    @extend_schema_field(ManualCandidate(many=True))
    def get_manual_candidates(self, obj):
        from .outsource_payable_matching import manual_candidates
        return ManualCandidate(manual_candidates(obj), many=True).data

    class Meta(PayableRow.Meta):
        fields = [*PayableRow.Meta.fields, 'manual_candidates', 'offset_amount', 'remaining_amount']


class PayableResponse(serializers.Serializer):
    data = PayableDetail()


class FactoryOption(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class FactoryOptions(serializers.Serializer):
    data = FactoryOption(many=True)


class FactoryQuery(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200, allow_blank=True)
    craft_id = serializers.UUIDField(required=False)


class OutsourcePayableViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
    action_permission_map = ACTION_OVERRIDES['OutsourcePayableViewSet']
    serializer_class = PayableRow
    queryset = OutsourcePayable.objects.select_related('pricing_by_employee', 'confirmed_by_employee')
    lookup_value_regex = '[0-9a-fA-F-]{36}'

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not outsource_payable_enabled():
            raise DatabaseMigrationRequired('外发应付尚未启用，请完成外发应付数据库迁移。')

    @extend_schema(parameters=[PayableQuery], responses=PayablePage)
    def list(self, request):
        query = PayableQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        base_rows = annotate_payable_payment_progress(
            self.get_queryset(), fk_field='origin_link__outsource_payable_id',
        )
        if 'source_kind' in filters:
            base_rows = base_rows.filter(source_kind=filters['source_kind'])
        if 'month' in filters:
            base_rows = base_rows.filter(business_month=filters['month'] + '-01')
        if term := filters.get('q'):
            base_rows = base_rows.filter(Q(production_task_number__icontains=term) | Q(factory_name__icontains=term)
                                         | Q(number__icontains=term) | Q(order_number__icontains=term)
                                         | Q(source_number__icontains=term))
        counts = dict.fromkeys(PAYMENT_STATUS_VALUES, 0)
        for row in base_rows.order_by().values('payment_status').annotate(total=Count('pk')):
            counts[row['payment_status']] = row['total']
        rows = base_rows.filter(payment_status=filters['status']) if 'status' in filters else base_rows
        page = self.paginate_queryset(rows)
        response = self.get_paginated_response(PayableRow(page, many=True).data)
        response.data['status_counts'] = counts
        return response

    def payable_response(self, row):
        if row.confirmed_at and outsource_settlement_enabled():
            from .supplier_settlement_selectors import outsource_payable_balances
            row.offset_amount, row.remaining_amount = outsource_payable_balances(row.factory_id).values_list(
                'allocated_amount', 'available_amount').get(pk=row.pk)
            row.paid_amount = row.offset_amount
        else:
            row.paid_amount = Decimal('0.00')
            row.remaining_amount = row.amount if (row.confirmed_at and row.amount and row.amount > 0) else Decimal('0.00')
        from .payment_status_helper import compute_payment_status
        row.payment_status = compute_payment_status(row.status, row.amount, row.paid_amount)
        return Response({'data': PayableDetail(row).data}, headers={'ETag': etag_for_instance(row)})

    @extend_schema(responses=PayableResponse)
    def retrieve(self, request, pk=None):
        return self.payable_response(self.get_object())

    @extend_schema(parameters=[FactoryQuery], responses=FactoryOptions)
    @action(detail=False, methods=['get'], url_path='factory-options')
    def factory_options(self, request):
        query = FactoryQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = OutsourcingFactory.objects.filter(status='ACTIVE')
        if craft := query.validated_data.get('craft_id'):
            rows = rows.filter(craft_links__craft_id=craft)
        if term := query.validated_data.get('q'):
            rows = rows.filter(Q(name__icontains=term) | Q(factory_number__icontains=term))
        return Response({'data': list(rows.order_by('name', 'factory_number').values('id', 'name'))})

    @extend_schema(request=PriceInput, responses=PayableResponse,
                   parameters=[OpenApiParameter('If-Match', str, OpenApiParameter.HEADER, required=True)])
    @action(detail=True, methods=['patch'])
    @transaction.atomic
    def pricing(self, request, pk=None):
        from .outsource_payable_services import confirm_payable, update_pricing
        payload = PriceInput(data=request.data)
        payload.is_valid(raise_exception=True)
        data = dict(payload.validated_data)
        should_confirm = data.pop('confirm', False)
        if should_confirm and not has_permission(request, 'finance.confirm_outsourcepayable'):
            raise PermissionDenied('没有确认外发应付权限。')
        row = update_pricing(request, pk, data)
        if should_confirm and row.status == PurchasePayableStatus.WAITING_FINANCE_CONFIRM:
            carry_etag(request, row)
            row = confirm_payable(request, row.pk)
        return self.payable_response(row)

    @extend_schema(request=ReviewInput, responses=PayableResponse,
                   parameters=[OpenApiParameter('If-Match', str, OpenApiParameter.HEADER, required=True)])
    @action(detail=True, methods=['patch'], url_path='manual-review')
    def manual_review(self, request, pk=None):
        from .outsource_payable_matching import review_posted
        payload = ReviewInput(data=request.data)
        payload.is_valid(raise_exception=True)
        return self.payable_response(review_posted(request, pk, payload.validated_data['manual_reviews']))

    @extend_schema(request=None, responses=PayableResponse,
                   parameters=[OpenApiParameter('If-Match', str, OpenApiParameter.HEADER, required=True)])
    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        from .outsource_payable_services import confirm_payable
        return self.payable_response(confirm_payable(request, pk))
