from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class SupplierInvoice(TimeStampedModel):
    """供应商/加工厂收票登记与期初欠票余额记录。"""

    class RecordKind(models.TextChoices):
        INVOICE = "INVOICE", "收票登记"
        OPENING_PENDING = "OPENING_PENDING", "期初欠票"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "有效"
        VOID = "VOID", "已作废"

    number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(
        "procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_invoices",
    )
    factory = models.ForeignKey(
        "outsourcing.OutsourcingFactory", null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_invoices",
    )
    party_name = models.CharField(max_length=255)
    record_kind = models.CharField(max_length=20, choices=RecordKind.choices, default=RecordKind.INVOICE)
    invoice_date = models.DateField(db_index=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=22, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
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
        db_table = "finance_supplier_invoice"
        default_permissions = ()
        ordering = ["-invoice_date", "-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(supplier__isnull=False, factory__isnull=True)
                | Q(supplier__isnull=True, factory__isnull=False),
                name="supplier_invoice_one_party",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0) & Q(record_kind__in=["INVOICE", "OPENING_PENDING"]),
                name="supplier_invoice_positive_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="ACTIVE", voided_at__isnull=True, voided_by__isnull=True, void_reason="")
                    | (Q(status="VOID", voided_at__isnull=False, voided_by__isnull=False) & ~Q(void_reason=""))
                ),
                name="supplier_invoice_lifecycle",
            ),
        ]

    @property
    def party_type(self):
        return "SUPPLIER" if self.supplier_id else "FACTORY"
