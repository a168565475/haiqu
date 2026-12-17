"""公共入账最后一道门禁：厂内与外发同部位同阶段共同使用订单产出额度。"""
from django.db.models import Sum
from apps.boms.models import Bom, BomLine
from apps.production_tasks.models import ProductionTaskProduct
from .models import InternalReceiptStatus, InternalSemiFinishedReceipt, InternalSemiFinishedReceiptLine, PublicStockMovement
from .internal_receipt_quantities import net_component_demand
from .stock_services import InventoryStockValidationError


def validate_combined_output(*, source, identity, quantity, quality):
    # 外发按实际回货记录，不再将计划、发出或订单需求作为回货上限。
    if source['source_type'] != 'INTERNAL_SEMI_RECEIPT':
        return
    if identity['identity_snapshot'].get('schema_version') == 3:
        from .part_flow_quantities import first_output_available
        line = BomLine.objects.select_related('parent_part', 'section__bom').get(pk=source['bom_line_id'])
        product = ProductionTaskProduct.objects.get(pk=source['product_line_id'])
        available = first_output_available(product.pk, line, product.quantity, exclude_receipt_id=source['source_id'])
        if quantity > available:
            raise InventoryStockValidationError({'detail': '已入库、车间直发及待发占用超过本次可登记的首次产出。'},
                code='PART_FLOW_OUTPUT_RESERVED')
        return
    types = ['INTERNAL_SEMI_RECEIPT','OUTSOURCING_RETURN','METAL_P4_EXTERNAL_RETURN']
    if source['source_type'] not in types or identity['stock_kind'] not in ('SEMI', 'CATALOG_SEMI') or quality != 'AVAILABLE':
        return
    line = BomLine.objects.filter(pk=source['bom_line_id']).first()
    product = ProductionTaskProduct.objects.filter(pk=source['product_line_id']).first()
    if not line or not product:
        return  # 来源完整性由公共记账服务处理。
    stage = identity['identity_snapshot']['completed_craft']['code']
    direct_committed = 0
    if stage == 'SEWING':
        # 公共记账已锁任务和产品；这里只读核对，不反向获取领料/排产锁。
        from .sewing_processing_services import sewing_output_usage
        usage = sewing_output_usage(product.pk).get(str(line.component_identity), {})
        direct_committed = usage.get('dispatched', 0) + usage.get('reserved', 0)
    if source['source_type'] == 'INTERNAL_SEMI_RECEIPT' and stage == 'METAL':
        from apps.outsourcing.models import TubeOutsourcingLine
        pending = TubeOutsourcingLine.objects.filter(order__product_line=product,
                order__source_kind='METAL', order__is_plan=False, order__status__in=['PENDING_DISPATCH', 'PROCESSING', 'COMPLETED']).exists()
        report_based = InternalSemiFinishedReceipt.objects.filter(lines__bom_line__section__bom__product_line=product,
            source_snapshot__quantity_basis='WORK_REPORT_MINIMUM').exists()
        if pending or report_based:
            # 这里已经持有父对象锁，仅只读复核，不能反向取得领料/计划锁。
            from .tube_processing_services import metal_component_limits, _basis_dates
            # 确认待入库原明细时，其预占已包含在usage内；仅排除当前原单，防止重复扣额度。
            exclude_receipt_id = InternalSemiFinishedReceiptLine.objects.filter(
                pk=source['source_line_id'], receipt_id=source['source_id'],
                receipt__status=InternalReceiptStatus.PENDING,
                bom_line__section__bom__product_line=product,
                bom_line=line, component_identity=line.component_identity,
                quantity=quantity, stock_movement__isnull=True,
            ).values_list('receipt_id', flat=True).first()
            current = metal_component_limits(product, exclude_receipt_id=exclude_receipt_id)
            basis = current['components'].get(str(line.component_identity))
            # 待确认明细的流水为空，按反向关联判断，避免 NOT IN 遇到 NULL 漏算。
            unmatched = PublicStockMovement.objects.filter(product_line=product,
                bom_line__component_identity=line.component_identity, direction='IN',
                source_type='INTERNAL_SEMI_RECEIPT', balance__quality='AVAILABLE',
                balance__identity_snapshot__completed_craft__code='METAL',
                internal_receipt_line__isnull=True).aggregate(total=Sum('quantity'))['total'] or 0
            remaining = max(basis['allowance']['remaining'] - unmatched, 0) if basis and basis['basis_ready'] else 0
            for day in _basis_dates(product.pk):
                if str(day) == current['as_of']:
                    continue
                future = metal_component_limits(product, as_of=day,
                    exclude_receipt_id=exclude_receipt_id)['components'].get(str(line.component_identity))
                allowed = max(future['allowance']['reported_minimum'] - future['allowance']['report_protected_usage'] - unmatched, 0) if future and future['basis_ready'] else 0
                remaining = min(remaining, allowed)
            if not basis or not basis['basis_ready'] or quantity > remaining:
                raise InventoryStockValidationError({'detail':'本次入库超过报工、有效投入和已处理预留共同支持的剩余额度，请刷新核对。'},
                    code='TUBE_OUTSOURCING_OUTPUT_RESERVED' if pending else 'TUBE_REPORT_OUTPUT_LIMIT')
    internal = InternalSemiFinishedReceiptLine.objects.filter(bom_line__section__bom__product_line=product,
        component_identity=line.component_identity,attribute_snapshot__completed_craft__code=stage)
    if source['source_type'] != 'INTERNAL_SEMI_RECEIPT' and not internal.exists() and not direct_committed:
        return  # 尚未使用厂内新流程的旧外发单继续原有数量门禁。
    latest = Bom.objects.filter(product_line=product,archived_at__isnull=True).order_by('-version_number','-id').first()
    targets = list(BomLine.objects.filter(section__bom=latest,component_identity=line.component_identity))
    if not latest or latest.status != 'VERIFIED' or latest.order_quantity != product.quantity or len(targets)!=1:
        raise InventoryStockValidationError({'detail':'厂内及外发共同入库需使用当前已确认的唯一 BOM 部位。'},code='INTERNAL_RECEIPT_BOM_CHANGED')
    target=targets[0]
    required=net_component_demand(product.quantity,target.pieces_per_product if stage=='METAL' else target.cutting_sets_per_product)
    total=PublicStockMovement.objects.filter(production_task_id=source['production_task_id'],product_line=product,
        bom_line__component_identity=line.component_identity,direction='IN',source_type__in=types,
        balance__quality='AVAILABLE',balance__identity_snapshot__completed_craft__code=stage).aggregate(total=Sum('quantity'))['total'] or 0
    if total + quantity + direct_committed > required:
        raise InventoryStockValidationError({'detail':'厂内及外发累计入库、直发及预留超过该部位 BOM 单个用量 × 订单数量。'},code='INTERNAL_RECEIPT_DEMAND_EXCEEDED')
