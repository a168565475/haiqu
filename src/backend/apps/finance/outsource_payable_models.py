from decimal import Decimal, ROUND_HALF_UP, localcontext

from django.db import DEFAULT_DB_ALIAS, connections, models
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Q

from apps.core.models import TimeStampedModel
from .purchase_payable_models import PurchasePayableStatus


LEDGER_MIGRATION = "0020_ledger_and_payables"


def _finance_migration(using):
    return MigrationRecorder(connections[using]).migration_qs.filter(app='finance', name=LEDGER_MIGRATION)


def outsource_payable_enabled(created_at=None, using=DEFAULT_DB_ALIAS):
    applied = _finance_migration(using)
    if created_at is not None:
        applied = applied.filter(applied__lte=created_at)
    return applied.exists()


def outsource_settlement_enabled(using=DEFAULT_DB_ALIAS):
    return _finance_migration(using).exists()


def protect_outsource_settlement(collector, field, rows, using):
    if outsource_settlement_enabled(using) and rows:
        models.PROTECT(collector, field, rows, using)


protect_outsource_settlement.lazy_sub_objs = True


def protect_outsource_payable(collector, field, rows, using):
    if _finance_migration(using).exists() and rows:
        models.PROTECT(collector, field, rows, using)


protect_outsource_payable.lazy_sub_objs = True


class OutsourcePayable(TimeStampedModel):
    """每条有效来源单独核价。财务确认后的变动另列调整，原账永久保留。"""
    number = models.CharField(max_length=50, unique=True)
    source_kind = models.CharField(max_length=10, choices=[('QUALITY','回仓质检'), ('DIRECT','厂间直送')])
    source_id = models.UUIDField(db_index=True)
    source_line_id = models.UUIDField()
    source_number = models.CharField(max_length=80)
    order_id = models.UUIDField()
    order_number = models.CharField(max_length=80)
    production_task_id = models.UUIDField(null=True, blank=True)
    production_task_number = models.CharField(max_length=100, blank=True)
    product_name = models.CharField(max_length=255, blank=True)
    craft_name = models.CharField(max_length=100, blank=True)
    part_name = models.CharField(max_length=300, blank=True)
    factory = models.ForeignKey('outsourcing.OutsourcingFactory', on_delete=protect_outsource_payable,
                                null=True, blank=True, related_name='+')
    factory_name = models.CharField(max_length=255, blank=True)
    business_date = models.DateField()
    business_month = models.DateField(db_index=True)
    payment_term_months = models.PositiveSmallIntegerField(null=True, blank=True)
    due_month = models.DateField(null=True, blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=80)
    price_unit = models.CharField(max_length=15, choices=[('PIECE','按原单位'),('SQUARE_METER','按平方米')])
    unit_area_sqm = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    reference_unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    amount = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    source_snapshot = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=40, choices=PurchasePayableStatus.choices, default=PurchasePayableStatus.WAITING_PRICE)
    pricing_by_employee = models.ForeignKey('organizations.Employee', on_delete=protect_outsource_payable,
                                            null=True, blank=True, related_name='+')
    priced_at = models.DateTimeField(null=True, blank=True)
    confirmed_by_employee = models.ForeignKey('organizations.Employee', on_delete=protect_outsource_payable,
                                              null=True, blank=True, related_name='+')
    confirmed_at = models.DateTimeField(null=True, blank=True)

    coverage_reference = models.CharField(max_length=200, blank=True)
    coverage_quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    coverage_amount = models.DecimalField(max_digits=22, decimal_places=2, default=0)
    manual_coverage_quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    manual_coverage_amount = models.DecimalField(max_digits=22, decimal_places=2, default=0)
    adjustment_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='adjustments')
    revision = models.PositiveIntegerField(default=0)
    # 调整单按同厂、同月、同计价口径冻结已确认数量和净额，用来冲回到分的实际金额。
    prior_quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    prior_amount = models.DecimalField(max_digits=22, decimal_places=2, default=0)

    @property
    def settlement_quantity(self):
        if self.price_unit == 'SQUARE_METER':
            return self.quantity * self.unit_area_sqm if self.unit_area_sqm else None
        return self.quantity

    def value_at_price(self, quantity):
        if self.unit_price is None or self.price_unit == 'SQUARE_METER' and not self.unit_area_sqm:
            return None
        factor = self.unit_area_sqm if self.price_unit == 'SQUARE_METER' else 1
        with localcontext() as ctx:
            ctx.prec = 64
            return (quantity * factor * self.unit_price).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

    @property
    def paper_coverage_difference(self):
        expected = self.value_at_price(self.coverage_quantity)
        return self.coverage_amount - expected if self.coverage_reference and expected is not None else None

    @property
    def manual_coverage_difference(self):
        expected = self.value_at_price(self.manual_coverage_quantity)
        return self.manual_coverage_amount - expected if self.manual_coverage_quantity and expected is not None else None

    @property
    def coverage_difference(self):
        differences = [v for v in (self.paper_coverage_difference, self.manual_coverage_difference) if v is not None]
        return sum(differences) if differences else None

    class Meta:
        db_table = 'finance_outsource_payable'
        ordering = ['-business_date','-created_at','-id']
        default_permissions = ('view', 'change')
        permissions = [('confirm_outsourcepayable','确认外发应付')]
        constraints = [
            models.UniqueConstraint(fields=['source_kind','source_line_id','revision'],name='out_ap_source_revision'),
            models.CheckConstraint(condition=Q(status__in=PurchasePayableStatus.values),name='out_ap_status'),
            models.CheckConstraint(condition=(Q(revision=0, adjustment_of__isnull=True, quantity__gte=0)
                                              | Q(revision__gt=0, adjustment_of__isnull=False)),name='out_ap_revision'),
            models.CheckConstraint(condition=Q(coverage_quantity__gte=0, coverage_amount__gte=0,
                                                      manual_coverage_quantity__gte=0, manual_coverage_amount__gte=0),name='out_ap_coverage_positive'),
        ]


class OutsourceCoverageClaim(models.Model):
    """同一旧账凭证的同一明细，只能归属于一个实际来源。"""
    reference = models.CharField(max_length=200, primary_key=True)
    origin = models.ForeignKey(OutsourcePayable, on_delete=models.PROTECT, related_name='+')

    class Meta:
        db_table = 'finance_outsource_coverage_claim'
        default_permissions = ()
