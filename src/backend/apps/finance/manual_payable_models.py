from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class ManualPayable(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "待财务确认"
        CONFIRMED = "CONFIRMED", "已确认"

    number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey("procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT)
    factory = models.ForeignKey("outsourcing.OutsourcingFactory", null=True, blank=True, on_delete=models.PROTECT)
    party_name = models.CharField(max_length=255)
    business_date = models.DateField(db_index=True)
    document_number = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=1000, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    amount = models.DecimalField(max_digits=22, decimal_places=2, null=True)
    payment_term_months = models.PositiveSmallIntegerField(null=True)
    due_month = models.DateField(null=True)
    request_key = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    recorded_by = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")
    recorded_by_name = models.CharField(max_length=200)
    confirmed_by = models.ForeignKey("organizations.Employee", null=True, on_delete=models.PROTECT, related_name="+")
    confirmed_by_name = models.CharField(max_length=200, blank=True)
    confirmed_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "finance_manual_payable"
        default_permissions = ()
        ordering = ["-business_date", "-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=Q(supplier__isnull=False, factory__isnull=True)
                                   | Q(supplier__isnull=True, factory__isnull=False), name="manual_payable_one_party"),
            models.UniqueConstraint(fields=["recorded_by", "request_key"], name="manual_payable_request_unique"),
            models.CheckConstraint(condition=Q(status="DRAFT", confirmed_at__isnull=True, confirmed_by__isnull=True)
                                   | Q(status="CONFIRMED", amount__isnull=False, confirmed_at__isnull=False,
                                       confirmed_by__isnull=False), name="manual_payable_confirm_state"),
        ]

    @property
    def party_type(self):
        return "SUPPLIER" if self.supplier_id else "FACTORY"

    @property
    def source_type(self):
        return "MANUAL"


class ManualPayableLine(TimeStampedModel):
    payable = models.ForeignKey(ManualPayable, on_delete=models.PROTECT, related_name="lines")
    line_number = models.PositiveIntegerField()
    task_number = models.CharField(max_length=100, blank=True)
    item_name = models.CharField(max_length=255)
    specification = models.CharField(max_length=500, blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True)
    amount = models.DecimalField(max_digits=22, decimal_places=2, null=True)

    class Meta:
        db_table = "finance_manual_payable_line"
        default_permissions = ()
        ordering = ["line_number"]
        constraints = [
            models.UniqueConstraint(fields=["payable", "line_number"], name="manual_payable_line_number_unique"),
            models.CheckConstraint(condition=Q(line_number__gt=0, quantity__gt=0)
                                   & (Q(unit_price__isnull=True) | Q(unit_price__gte=0))
                                   & (Q(amount__isnull=True) | Q(amount__gte=0)), name="manual_payable_line_values"),
        ]


class ManualPayableCoverage(TimeStampedModel):
    class Decision(models.TextChoices):
        COVER = "COVER", "同一笔"
        INDEPENDENT = "INDEPENDENT", "不同业务"

    manual_line = models.ForeignKey(ManualPayableLine, on_delete=models.PROTECT, related_name="coverages")
    warehouse_line = models.ForeignKey("finance.PurchasePayableLine", on_delete=models.PROTECT, related_name="manual_coverages")
    warehouse_snapshot = models.JSONField(default=dict, blank=True)
    decision = models.CharField(max_length=12, choices=Decision.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    amount = models.DecimalField(max_digits=22, decimal_places=2, null=True)
    decided_by_employee = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "finance_manual_payable_coverage"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["manual_line", "warehouse_line"], name="manual_payable_cover_pair"),
            models.CheckConstraint(condition=(Q(decision="COVER", quantity__gt=0)
                                              & (Q(amount__isnull=True) | Q(amount__gte=0)))
                                   | Q(decision="INDEPENDENT", quantity=0, amount=0, amount__isnull=False),
                                   name="manual_payable_cover_values"),
        ]
