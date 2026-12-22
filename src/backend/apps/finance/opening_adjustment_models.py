from datetime import date

from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class OpeningBalancePayable(TimeStampedModel):
    """按切账日落入 ERP 的一户一笔期初欠款或期初预付。"""

    class Direction(models.TextChoices):
        PAYABLE = "PAYABLE", "期初欠款"
        PREPAYMENT = "PREPAYMENT", "期初预付"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "有效"
        VOID = "VOID", "已作废"

    number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(
        "procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="opening_payables",
    )
    factory = models.ForeignKey(
        "outsourcing.OutsourcingFactory", null=True, blank=True, on_delete=models.PROTECT, related_name="opening_payables",
    )
    party_name = models.CharField(max_length=255)
    direction = models.CharField(max_length=16, choices=Direction.choices, default=Direction.PAYABLE)
    cut_off_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=22, decimal_places=2)
    source_code = models.CharField(max_length=32, blank=True)
    note = models.CharField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    recorded_by = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")
    recorded_by_name = models.CharField(max_length=200)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    void_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "finance_opening_payable"
        default_permissions = ()
        ordering = ["-cut_off_date", "number", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(supplier__isnull=False, factory__isnull=True)
                | Q(supplier__isnull=True, factory__isnull=False),
                name="opening_payable_one_party",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0) & Q(direction__in=["PAYABLE", "PREPAYMENT"]),
                name="opening_payable_positive_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="ACTIVE", voided_at__isnull=True, voided_by__isnull=True, void_reason="")
                    | (Q(status="VOID", voided_at__isnull=False, voided_by__isnull=False) & ~Q(void_reason=""))
                ),
                name="opening_payable_lifecycle",
            ),
            models.UniqueConstraint(
                fields=["supplier", "cut_off_date", "direction"],
                condition=Q(supplier__isnull=False, status="ACTIVE"),
                name="opening_payable_supplier_active_unique",
            ),
            models.UniqueConstraint(
                fields=["factory", "cut_off_date", "direction"],
                condition=Q(factory__isnull=False, status="ACTIVE"),
                name="opening_payable_factory_active_unique",
            ),
        ]

    @property
    def party_type(self):
        return "SUPPLIER" if self.supplier_id else "FACTORY"

    @property
    def business_date(self):
        return self.cut_off_date

    @property
    def due_month(self):
        return date(self.cut_off_date.year, self.cut_off_date.month, 1)

    @property
    def payment_term_months(self):
        return None

    @property
    def confirmed_at(self):
        return self.created_at


class PayableAdjustment(TimeStampedModel):
    """月结扣款、质量扣损、抹零或补差调账单。"""

    class ReasonKind(models.TextChoices):
        DEDUCTION = "DEDUCTION", "质量/损耗扣款"
        ROUNDING = "ROUNDING", "抹零/让利"
        PRICE_DIFF = "PRICE_DIFF", "补差"
        OTHER = "OTHER", "其他调账"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "有效"
        VOID = "VOID", "已作废"

    number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(
        "procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="payable_adjustments",
    )
    factory = models.ForeignKey(
        "outsourcing.OutsourcingFactory", null=True, blank=True, on_delete=models.PROTECT, related_name="payable_adjustments",
    )
    party_name = models.CharField(max_length=255)
    business_date = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=22, decimal_places=2)
    reason_kind = models.CharField(max_length=20, choices=ReasonKind.choices, default=ReasonKind.DEDUCTION)
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    recorded_by = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")
    recorded_by_name = models.CharField(max_length=200)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    void_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "finance_payable_adjustment"
        default_permissions = ()
        ordering = ["-business_date", "-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(supplier__isnull=False, factory__isnull=True)
                | Q(supplier__isnull=True, factory__isnull=False),
                name="payable_adjustment_one_party",
            ),
            models.CheckConstraint(
                condition=~Q(amount=0) & ~Q(reason=""),
                name="payable_adjustment_nonzero_reason",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="ACTIVE", voided_at__isnull=True, voided_by__isnull=True, void_reason="")
                    | (Q(status="VOID", voided_at__isnull=False, voided_by__isnull=False) & ~Q(void_reason=""))
                ),
                name="payable_adjustment_lifecycle",
            ),
        ]

    @property
    def party_type(self):
        return "SUPPLIER" if self.supplier_id else "FACTORY"
