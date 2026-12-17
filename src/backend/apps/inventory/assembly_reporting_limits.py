"""装配报工只提供可收货额度；实际库存仍由仓库入库单产生。"""
from collections import defaultdict
from decimal import Decimal, ROUND_FLOOR

from django.db.models import Prefetch, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_reporting.models import WageScheme, WageSchemeLine, WorkReportLine, task_wage_columns_available
from .models import FinishedGoodsReceipt, FinishedGoodsReceiptStatus


def _operation_limits(schemes, has_task_columns, confirmed_only, confirming):
    # 整单报工只写一次。用当版工价组和行号确定共用范围，按稳定工项累计历次报工。
    members = defaultdict(dict)
    for scheme in schemes:
        group = scheme.task_group_id if has_task_columns else None
        for line in scheme.lines.all():
            number = line.task_line_number if group else None
            key = (group, scheme.scope_craft_id, number) if number is not None else line.work_item_id
            members[key][line.work_item_id] = scheme.product_line_id

    work_items = [item for group in members.values() for item in group]
    totals = dict(WorkReportLine.objects.filter(work_item_id__in=work_items)
                  .values('work_item_id').annotate(total=Sum('quantity')).values_list('work_item_id', 'total'))
    shared_products = {pid for group in members.values() if len(group) > 1 for pid in group.values()}
    receipts = FinishedGoodsReceipt.objects.filter(production_task_product_id__in=shared_products)
    if confirmed_only:
        receipts = receipts.filter(status=FinishedGoodsReceiptStatus.CONFIRMED)
    if confirmed_only or confirming:
        # 确认原装配单、维护报工时，只按需要报工依据的入库核对共用额度。
        # 新增装配申请时则仍扣除全部实收，补报工不能把同批成品再入一次。
        receipts = receipts.exclude(assembly_source__snapshot__contains={'warehouse_direct': True})
    received = dict(receipts.values('production_task_product_id').annotate(total=Sum('received_quantity'))
                    .values_list('production_task_product_id', 'total'))

    reported, limits = {}, {}
    for group in members.values():
        quantity = sum((totals.get(item, 0) for item in group), Decimal(0))
        occupied = sum(received.get(pid, 0) for pid in set(group.values()))
        for item, pid in group.items():
            # 本色的累计入库由调用方扣除，确认时还会排除正在确认的单据。
            reported[item] = quantity
            limits[item] = quantity - (occupied - received.get(pid, 0))
    return reported, limits


def assembly_reporting_limits(product_lines, *, confirmed_only=False, confirming=False):
    # 额度按订单产品共用，包含其有效装配计划的全部应做工序。
    product_ids = [line.pk for line in product_lines]
    scopes = {key: set() for key in product_ids}
    for product_id, craft_id in ProductionScheduleProductCraft.objects.filter(
        schedule_product__product_line_id__in=product_ids,
        schedule_product__removed_at__isnull=True,
        schedule_product__schedule__record_status='ACTIVE', removed_at__isnull=True,
        craft_type_snapshot='INTERNAL', plan_category='ASSEMBLY',
    ).values_list('schedule_product__product_line_id', 'craft_id'):
        scopes[product_id].add(craft_id)
    craft_ids = set().union(*scopes.values()) if scopes else set()
    today = timezone.localdate()
    active = WageScheme.objects.filter(
        scope_craft_id__in=craft_ids, status='APPROVED', effective_from__lte=today,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
    has_task_columns = task_wage_columns_available()
    schemes = active.filter(product_line_id__in=product_ids)
    lines = WageSchemeLine.objects.filter(status='ACTIVE')
    if has_task_columns:
        # 仓库可只打开一个款色，其他成员仍参与额度计算。
        group_ids = schemes.filter(task_column__group_id__isnull=False).values('task_column__group_id')
        schemes = active.filter(Q(product_line_id__in=product_ids) | Q(task_column__group_id__in=group_ids))
        schemes = schemes.select_related('task_column')
        lines = lines.select_related('task_column')
    schemes = list(schemes.prefetch_related(Prefetch('lines', queryset=lines)))
    by_craft = {}
    for scheme in schemes:
        by_craft.setdefault((scheme.product_line_id, scheme.scope_craft_id), []).append(scheme)
    totals, limits = _operation_limits(schemes, has_task_columns, confirmed_only, confirming)
    result = {}
    for product_id, crafts in scopes.items():
        missing = not crafts
        required = {}
        for craft_id in crafts:
            matches = by_craft.get((product_id, craft_id), [])
            if len(matches) != 1:
                missing = True
                continue
            lines = matches[0].lines.all()
            if not lines:
                missing = True
            for line in lines:
                if line.counting_mode != 'ORDER' or not line.required_quantity_snapshot or line.required_quantity_snapshot <= 0:
                    missing = True
                required[line.work_item_id] = line
        operations = [dict(work_item_id=str(key), operation=line.operation_name_snapshot,
            reported_quantity=str(totals[key])) for key, line in sorted(required.items(), key=lambda row: str(row[0]))]

        def minimum(amounts):
            value = min((amounts[key] for key in required), default=Decimal(0))
            return 0 if missing else max(0, int(value.to_integral_value(rounding=ROUND_FLOOR)))

        result[product_id] = {'reported_minimum': minimum(totals), 'receipt_limit': minimum(limits),
            'reporting_basis_ready': not missing, 'reporting_operations': operations}
    return result


def assembly_reporting_limit(product_line, *, confirmed_only=False, confirming=False):
    return assembly_reporting_limits([product_line], confirmed_only=confirmed_only, confirming=confirming)[product_line.pk]


def is_assembly_report(report):
    # 按排产时的工艺快照判断，后续改工艺分类或车间名称不能绕过保护。
    return ProductionScheduleProductCraft.objects.filter(
        schedule_product_id=report.schedule_product_id,
        craft_id=report.scheme.scope_craft_id, plan_category='ASSEMBLY',
        craft_type_snapshot='INTERNAL',
    ).exists()


def assert_reports_cover_receipts(product_line):
    """调用者已持有订单产品锁；编辑/删除失败时整个报工事务回滚。"""
    received = FinishedGoodsReceipt.objects.filter(
        production_task_product_id=product_line.pk,
        status=FinishedGoodsReceiptStatus.CONFIRMED,
    ).exclude(assembly_source__snapshot__contains={'warehouse_direct': True}).aggregate(
        total=Sum('received_quantity'))['total'] or 0
    if not received:
        return
    limit = assembly_reporting_limit(product_line, confirmed_only=True)
    if limit['receipt_limit'] < received:
        if limit['receipt_limit'] < limit['reported_minimum']:
            raise ValidationError({'lines': f"本款已累计入库 {received}，扣除其他款色已入库数量后，修改后的装配报工只够本款入库 {limit['receipt_limit']}；原记录未修改。"})
        raise ValidationError({'lines': f"已累计入库 {received}，修改后的装配工序最低报工量为 {limit['reported_minimum']}，不能低于已入库数量；原记录未修改。"})
