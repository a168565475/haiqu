"""D2管材外发保存与预留；与旧外发写入模型分开。"""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class TubeSourceKind(models.TextChoices):
    RAW_PIPE = 'RAW_PIPE', '公共原管材'
    PUBLIC_SEMI = 'PUBLIC_SEMI', '公共未喷塑半成品'
    METAL = 'METAL', '厂内已加工件'
    PUBLIC_CUTTING = 'PUBLIC_CUTTING', '已入库裁片半成品'
    SEWING = 'SEWING', '未入库车缝完成件'
    CUTTING = 'CUTTING', '车间裁片直发'
    PUBLIC_PIECE = 'PUBLIC_PIECE', '裁片库存'
    PUBLIC_PART = 'PUBLIC_PART', '部位半成品库存'
    PROCESSOR = 'PROCESSOR', '加工点发出'


class PriceUnit(models.TextChoices):
    PIECE = 'PIECE', '按支'
    SQUARE_METER = 'SQUARE_METER', '按平方米'


class TubeOutsourcingOrder(TimeStampedModel):
    order_number = models.CharField(max_length=50, unique=True)
    is_plan = models.BooleanField(default=False)
    plan = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='dispatch_batches')
    sewing_group = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='sewing_members')
    stock_mode = models.CharField(max_length=16, default='PUBLIC_V2')
    schedule_product = models.ForeignKey('production_scheduling.ProductionScheduleProduct', null=True, blank=True, on_delete=models.PROTECT,
                                         related_name='tube_outsourcing_orders')
    product_line = models.ForeignKey('production_tasks.ProductionTaskProduct', on_delete=models.PROTECT,
                                     related_name='tube_outsourcing_orders')
    bom = models.ForeignKey('boms.Bom', on_delete=models.PROTECT, related_name='tube_outsourcing_orders')
    craft = models.ForeignKey('workshop_config.Craft', on_delete=models.PROTECT, related_name='tube_outsourcing_orders')
    source_kind = models.CharField(max_length=16, choices=TubeSourceKind.choices)
    zone = models.ForeignKey('inventory.WarehouseZone', null=True, blank=True, on_delete=models.PROTECT,
                             related_name='tube_outsourcing_orders')
    planned_dispatch_date = models.DateField()
    expected_return_date = models.DateField()
    status = models.CharField(max_length=24, default='PENDING_DISPATCH')
    remark = models.TextField(blank=True)
    client_request_id = models.UUIDField(unique=True)
    request_payload_hash = models.CharField(max_length=64)
    source_revision_hash = models.CharField(max_length=64)
    source_snapshot = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    created_by_employee = models.ForeignKey('organizations.Employee', on_delete=models.PROTECT,
                                            related_name='created_tube_outsourcing_orders')
    updated_by_employee = models.ForeignKey('organizations.Employee', on_delete=models.PROTECT,
                                            related_name='updated_tube_outsourcing_orders')

    class Meta:
        db_table = 'tube_outsourcing_order'
        default_permissions = ()
        # 旧通用外发单退役后，外发单权限码原样挂在管材外发单上，已授权角色不受影响。
        permissions = [
            ('view_outsourcingorder', '可查看外发单'),
            ('add_outsourcingorder', '可新建外发单'),
            ('change_outsourcingorder', '可修改外发单'),
            ('cancel_outsourcingorder', '可取消外发单'),
            ('confirm_dispatch_outsourcingorder', '可确认委外发料'),
            ('confirm_return_outsourcingorder', '可确认委外回厂'),
            ('manage_cutpieceprinting', '办理本人跟进任务的裁片丝印外发'),
        ]
        ordering = ['-created_at', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(schedule_product__isnull=False) | Q(source_snapshot__contains={'screen_print_pieces': True}),
                                   name='tube_schedule_or_piece_print'),
            models.CheckConstraint(condition=Q(is_plan=False) | Q(plan__isnull=True), name='tube_plan_not_nested'),
            models.CheckConstraint(condition=Q(sewing_group__isnull=True) | Q(is_plan=True), name='tube_sewing_group_plan'),
            models.UniqueConstraint(fields=['product_line', 'craft'], condition=Q(is_plan=True) & ~Q(status='CANCELLED'), name='tube_active_plan_unique'),
            models.CheckConstraint(condition=Q(stock_mode='PUBLIC_V2'), name='tube_order_public_mode'),
            models.CheckConstraint(condition=Q(source_kind__in=TubeSourceKind.values), name='tube_order_source_valid'),
            models.CheckConstraint(condition=Q(status__in=['PENDING_DISPATCH', 'PROCESSING', 'COMPLETED', 'CANCELLED']),
                                   name='tube_order_saved_status'),
            models.CheckConstraint(condition=Q(version__gt=0), name='tube_order_version_positive'),
            models.CheckConstraint(condition=(Q(source_kind__in=['METAL', 'SEWING', 'CUTTING', 'PROCESSOR'], zone__isnull=True)
                | Q(source_kind__in=['RAW_PIPE', 'PUBLIC_SEMI', 'PUBLIC_CUTTING', 'PUBLIC_PIECE', 'PUBLIC_PART'], zone__isnull=False)), name='tube_order_zone_shape'),
        ]
        indexes = [models.Index(fields=['product_line', 'source_kind', 'status'], name='tube_order_quota_idx')]

    @property
    def public_order_number(self):
        return self.sewing_group.order_number if self.sewing_group_id else self.order_number

    @property
    def audit_context(self):
        if self.schedule_product_id:
            return {'context_type': 'PRODUCTION_SCHEDULE', 'context_id': self.schedule_product.schedule_id}
        return {'context_type': 'PRODUCTION_TASK', 'context_id': self.product_line.production_task_id}

    def delete(self, *args, **kwargs):
        raise ValidationError('已保存管材外发单须保留，不支持直接删除。')


class TubeOutsourcingLine(TimeStampedModel):
    order = models.ForeignKey(TubeOutsourcingOrder, on_delete=models.PROTECT, related_name='lines')
    bom_line = models.ForeignKey('boms.BomLine', on_delete=models.PROTECT, related_name='tube_outsourcing_lines')
    component_identity = models.UUIDField()
    factory = models.ForeignKey('outsourcing.OutsourcingFactory', on_delete=models.PROTECT,
                                related_name='tube_outsourcing_lines')
    quantity = models.PositiveBigIntegerField()
    expected_return_date = models.DateField(null=True, blank=True)
    price_unit = models.CharField(
        max_length=20,
        choices=PriceUnit.choices,
        default=PriceUnit.PIECE,
        db_default=PriceUnit.PIECE,
    )
    unit_area_sqm = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    stock_quantity = models.PositiveBigIntegerField(null=True, blank=True)
    input_identity = models.JSONField(default=dict, blank=True)
    input_material_catalog = models.ForeignKey('material_catalog.MaterialCatalog', null=True, blank=True,
        on_delete=models.PROTECT, related_name='outsourcing_input_lines')
    output_material_catalog = models.ForeignKey('material_catalog.MaterialCatalog', null=True, blank=True,
        on_delete=models.PROTECT, related_name='outsourcing_output_lines')
    input_material_selection_snapshot = models.JSONField(default=dict, blank=True)
    output_material_selection_snapshot = models.JSONField(default=dict, blank=True)
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_line'
        default_permissions = ()
        ordering = ['order', 'created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['order', 'component_identity'], name='tube_order_component_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0, quantity__lte=99999999999999), name='tube_line_quantity_valid'),
            models.CheckConstraint(condition=Q(stock_quantity__isnull=True) | Q(stock_quantity__gt=0),
                                   name='tube_line_stock_positive'),
            models.CheckConstraint(condition=Q(unit_price__isnull=True) | Q(unit_price__gte=0),
                                   name='tube_line_price_nonnegative'),
            models.CheckConstraint(condition=Q(price_unit__in=PriceUnit.values),
                                   name='tube_line_price_unit_valid'),
            models.CheckConstraint(condition=Q(unit_area_sqm__isnull=True) | Q(unit_area_sqm__gte=0),
                                   name='tube_line_area_nonnegative'),
        ]
        indexes = [models.Index(fields=['component_identity', 'order'], name='tube_line_component_idx')]

    def delete(self, *args, **kwargs):
        raise ValidationError('已保存管材外发明细须保留，不支持直接删除。')


class TubeOutsourcingInput(TimeStampedModel):
    """一次车缝外发实际投入的裁片；数量不换算为产出部位。"""
    order = models.ForeignKey(TubeOutsourcingOrder, on_delete=models.PROTECT, related_name='inputs')
    parent_line = models.ForeignKey(TubeOutsourcingLine, on_delete=models.PROTECT, related_name='dispatch_inputs')
    bom_line = models.ForeignKey('boms.BomLine', on_delete=models.PROTECT, related_name='outsourcing_inputs')
    component_identity = models.UUIDField()
    quantity = models.PositiveBigIntegerField()
    source_kind = models.CharField(max_length=16, choices=[('CUTTING', '车间裁片直发'), ('PUBLIC_PIECE', '裁片库存'), ('PROCESSOR', '加工点发出')])
    print_order_line = models.ForeignKey(TubeOutsourcingLine, null=True, blank=True,
        on_delete=models.PROTECT, related_name='printing_transfers')
    factory = models.ForeignKey('outsourcing.OutsourcingFactory', on_delete=models.PROTECT, related_name='piece_inputs')
    stock_quantity = models.PositiveBigIntegerField(null=True, blank=True)
    input_identity = models.JSONField(default=dict)
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_input'
        default_permissions = ()
        ordering = ['order', 'created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['order', 'component_identity'], name='tube_input_component_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0, quantity__lte=99999999999999), name='tube_input_quantity_valid'),
            models.CheckConstraint(condition=(
                Q(source_kind='CUTTING', stock_quantity__isnull=True, print_order_line__isnull=True)
                | Q(source_kind='PUBLIC_PIECE', stock_quantity__isnull=False, stock_quantity=models.F('quantity'), print_order_line__isnull=True)
                | Q(source_kind='PROCESSOR', stock_quantity__isnull=True, print_order_line__isnull=False)), name='tube_input_source_shape'),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError('已保存裁片投入须保留，请更正或作废原外发记录。')


class TubeOutsourcingAction(TimeStampedModel):
    """每次已成功的整单动作及原请求凭证；失败请求不留下业务记录。"""
    order = models.ForeignKey(TubeOutsourcingOrder, on_delete=models.PROTECT, related_name='actions')
    kind = models.CharField(max_length=12, choices=[('DISPATCH', '实际发出'), ('CANCEL', '待发取消')])
    client_request_id = models.UUIDField(unique=True)
    request_payload_hash = models.CharField(max_length=64)
    actual_dispatch_date = models.DateField(null=True, blank=True)
    remark = models.TextField(blank=True)
    actor_employee = models.ForeignKey('organizations.Employee', on_delete=models.PROTECT,
                                       related_name='tube_outsourcing_actions')
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_action'
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=['order', 'kind'], name='tube_action_order_kind_unique'),
            models.CheckConstraint(condition=Q(kind__in=['DISPATCH', 'CANCEL']), name='tube_action_kind_valid'),
            models.CheckConstraint(condition=(Q(kind='DISPATCH', actual_dispatch_date__isnull=False)
                | Q(kind='CANCEL', actual_dispatch_date__isnull=True)), name='tube_action_date_shape'),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError('管材外发操作凭证须保留，不支持直接删除。')


class TubeOutsourcingMaterial(TimeStampedModel):
    """同单直接分配给加工厂的五金；旧部位关联仅保留历史依据。"""
    order = models.ForeignKey(TubeOutsourcingOrder, on_delete=models.PROTECT, related_name='materials')
    order_line = models.ForeignKey(TubeOutsourcingLine, null=True, blank=True, on_delete=models.PROTECT,
                                  related_name='materials')
    factory = models.ForeignKey('outsourcing.OutsourcingFactory', on_delete=models.PROTECT,
                                related_name='tube_outsourcing_materials')
    bom_line = models.ForeignKey('boms.BomLine', on_delete=models.PROTECT, related_name='tube_outsourcing_materials')
    requirement = models.ForeignKey('material_issues.OrderMaterialRequirement', on_delete=models.PROTECT,
                                    related_name='tube_outsourcing_materials')
    raw_material = models.ForeignKey('products.RawMaterialInformation', null=True, blank=True, on_delete=models.PROTECT,
                                     related_name='tube_outsourcing_materials')
    material_catalog = models.ForeignKey('material_catalog.MaterialCatalog', null=True, blank=True,
        on_delete=models.PROTECT, related_name='outsourcing_auxiliary_materials')
    material_selection_snapshot = models.JSONField(default=dict, blank=True)
    unit = models.ForeignKey('reference_data.ProductionUnit', on_delete=models.PROTECT,
                             related_name='tube_outsourcing_materials')
    zone = models.ForeignKey('inventory.WarehouseZone', on_delete=models.PROTECT,
                             related_name='tube_outsourcing_materials')
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_material'
        default_permissions = ()
        ordering = ['order', 'created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['order_line', 'bom_line', 'zone'], name='tube_material_binding_unique'),
            models.UniqueConstraint(fields=['order', 'bom_line', 'factory', 'zone'],
                                    condition=Q(order_line__isnull=True), name='tube_material_factory_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='tube_material_qty_positive'),
            models.CheckConstraint(condition=(Q(raw_material__isnull=False, material_catalog__isnull=True)
                | Q(raw_material__isnull=True, material_catalog__isnull=False)), name='tube_material_source_valid'),
        ]
        indexes = [models.Index(fields=['raw_material', 'unit', 'zone'], name='tube_material_stock_idx')]

    def delete(self, *args, **kwargs):
        raise ValidationError('已保存附带五金须保留，不支持直接删除。')


class TubeOutsourcingReceipt(TimeStampedModel):
    """一单一次最终回货；全零也保留完整凭证。"""
    order = models.OneToOneField(TubeOutsourcingOrder, on_delete=models.PROTECT, related_name='final_receipt')
    receipt_number = models.CharField(max_length=50, unique=True)
    client_request_id = models.UUIDField(unique=True)
    request_payload_hash = models.CharField(max_length=64)
    receipt_date = models.DateField()
    warehouse = models.ForeignKey('inventory.Warehouse', null=True, blank=True, on_delete=models.PROTECT,
                                  related_name='tube_outsourcing_receipts')
    actor_employee = models.ForeignKey('organizations.Employee', on_delete=models.PROTECT,
                                       related_name='tube_outsourcing_receipts')
    remark = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_receipt'
        default_permissions = ()

    def delete(self, *args, **kwargs):
        raise ValidationError('管材最终回货凭证须保留，不支持直接删除。')


class TubeOutsourcingReceiptLine(TimeStampedModel):
    receipt = models.ForeignKey(TubeOutsourcingReceipt, on_delete=models.PROTECT, related_name='lines')
    order_line = models.OneToOneField(TubeOutsourcingLine, on_delete=models.PROTECT, related_name='receipt_line')
    dispatched_quantity = models.PositiveBigIntegerField()
    received_quantity = models.PositiveBigIntegerField()
    shortage_quantity = models.PositiveBigIntegerField()
    shortage_reason = models.TextField(blank=True)
    zone = models.ForeignKey('inventory.WarehouseZone', null=True, blank=True, on_delete=models.PROTECT,
                             related_name='tube_outsourcing_receipt_lines')
    stock_movement = models.OneToOneField('inventory.PublicStockMovement', null=True, blank=True,
                                         on_delete=models.PROTECT, related_name='tube_outsourcing_receipt_line')
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = 'tube_outsourcing_receipt_line'
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(dispatched_quantity__gt=0,
                dispatched_quantity__lte=99999999999999, received_quantity__gte=0,
                received_quantity__lte=99999999999999), name='tube_receipt_quantity_valid'),
            models.CheckConstraint(condition=(Q(received_quantity__gte=models.F('dispatched_quantity'), shortage_quantity=0)
                | Q(received_quantity__lt=models.F('dispatched_quantity'),
                    shortage_quantity=models.F('dispatched_quantity') - models.F('received_quantity'))), name='tube_receipt_shortage_valid'),
            models.CheckConstraint(condition=Q(shortage_quantity=0) | ~Q(shortage_reason=''),
                                   name='tube_receipt_shortage_reason'),
            models.CheckConstraint(condition=(Q(received_quantity=0, zone__isnull=True, stock_movement__isnull=True)
                | Q(received_quantity__gt=0, zone__isnull=False, stock_movement__isnull=False)),
                name='tube_receipt_stock_shape'),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError('管材最终回货明细须保留，不支持直接删除。')
