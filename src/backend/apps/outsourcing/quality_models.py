from django.db import models
from django.db.models import F, Q

from apps.core.models import TimeStampedModel
from .quality_schema import protect_quality_source


class QualityReceiptSource(models.TextChoices):
    PLAN = 'PLAN', '委外总单回货'
    TUBE = 'TUBE', '管材回货'
    REGULAR = 'REGULAR', '普通外发回货'
    METAL_ORIGINAL = 'METAL_ORIGINAL', '金工原单回货'
    METAL_REWORK = 'METAL_REWORK', '金工返工回货'


class OutsourcingQualityReceipt(TimeStampedModel):
    source_kind = models.CharField(max_length=16, choices=QualityReceiptSource.choices)
    source_id = models.UUIDField()
    order_id = models.UUIDField()
    production_task = models.ForeignKey('production_tasks.ProductionTask', on_delete=protect_quality_source,
                                        related_name='+', null=True, blank=True)
    craft = models.ForeignKey('workshop_config.Craft', on_delete=protect_quality_source, related_name='+',
                              null=True, blank=True)
    craft_name = models.CharField(max_length=100)
    order_number = models.CharField(max_length=50)
    receipt_number = models.CharField(max_length=50)
    receipt_date = models.DateField()
    received_by = models.ForeignKey('organizations.Employee', on_delete=protect_quality_source, related_name='+',
                                    null=True, blank=True)
    status = models.CharField(max_length=8, default='PENDING',
                              choices=[('PENDING', '待检'), ('CHECKED', '已检验'), ('VOID', '已撤销')])
    checked_by = models.ForeignKey('organizations.Employee', on_delete=protect_quality_source, related_name='+',
                                   null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'outsourcing_quality_receipt'
        default_permissions = ('view',)
        permissions = [('confirm_outsourcingqualityreceipt', '确认外发回货品质')]
        ordering = ['-receipt_date', '-created_at', '-pk']
        indexes = [models.Index(fields=['status', '-receipt_date'], name='outs_quality_worklist_idx')]
        constraints = [
            models.UniqueConstraint(fields=['source_kind', 'source_id'], name='outs_quality_source_unique'),
            models.CheckConstraint(condition=Q(source_kind__in=QualityReceiptSource.values), name='outs_quality_source_kind'),
            models.CheckConstraint(condition=(
                Q(status='CHECKED', checked_by__isnull=False, checked_at__isnull=False)
                | Q(status__in=['PENDING', 'VOID'], checked_by__isnull=True, checked_at__isnull=True)
            ), name='outs_quality_checked_actor'),
        ]


class OutsourcingQualityLine(TimeStampedModel):
    receipt = models.ForeignKey(OutsourcingQualityReceipt, on_delete=models.CASCADE, related_name='lines')
    source_line_id = models.UUIDField()
    product_line = models.ForeignKey('production_tasks.ProductionTaskProduct', on_delete=protect_quality_source,
                                     related_name='+', null=True, blank=True)
    factory = models.ForeignKey('outsourcing.OutsourcingFactory', on_delete=protect_quality_source, related_name='+',
                                null=True, blank=True)
    factory_name = models.CharField(max_length=255, blank=True)
    product_name = models.CharField(max_length=255, blank=True)
    part_name = models.CharField(max_length=300)
    unit = models.CharField(max_length=80)
    zone = models.ForeignKey('inventory.WarehouseZone', on_delete=protect_quality_source, related_name='+',
                             null=True, blank=True)
    received_quantity = models.DecimalField(max_digits=18, decimal_places=4)
    initial_defective_quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    initial_defect_reason = models.TextField(blank=True)
    accepted_quantity = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    defective_quantity = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    defect_reason = models.TextField(blank=True)
    target_zone = models.ForeignKey('inventory.WarehouseZone', on_delete=protect_quality_source, related_name='+',
                                    null=True, blank=True)

    class Meta:
        db_table = 'outsourcing_quality_line'
        default_permissions = ()
        ordering = ['created_at', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['receipt', 'source_line_id'], name='outs_quality_source_line'),
            models.CheckConstraint(condition=Q(received_quantity__gt=0, initial_defective_quantity__gte=0,
                                               initial_defective_quantity__lte=F('received_quantity')),
                                   name='outs_quality_received_qty'),
            models.CheckConstraint(condition=(
                Q(accepted_quantity__isnull=True, defective_quantity__isnull=True)
                | Q(accepted_quantity__isnull=False, defective_quantity__isnull=False,
                    accepted_quantity__gte=0, defective_quantity__gte=0,
                    received_quantity=F('accepted_quantity') + F('defective_quantity'))
            ), name='outs_quality_checked_qty'),
        ]
