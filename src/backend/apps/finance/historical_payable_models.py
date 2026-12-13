from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class HistoricalPurchasePayableLine(TimeStampedModel):
    """原表收货发生额。当前应付和付款须以已核实的结算单据为准。"""

    source_sha256 = models.CharField(max_length=64)
    source_name = models.CharField(max_length=255)
    source_sheet = models.CharField(max_length=31)
    source_row = models.PositiveIntegerField()
    supplier = models.ForeignKey("procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT)
    factory = models.ForeignKey("outsourcing.OutsourcingFactory", null=True, blank=True, on_delete=models.PROTECT)
    party_name = models.CharField(max_length=255)
    business_date = models.DateField()
    document_number = models.CharField(max_length=100, blank=True)
    task_number = models.CharField(max_length=100, blank=True)
    item_name = models.CharField(max_length=255, blank=True)
    specification = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=38, decimal_places=18)
    source_data = models.JSONField()

    class Meta:
        db_table = "finance_historical_purchase_payable_line"
        default_permissions = ()
        ordering = ["-business_date", "party_name", "source_sheet", "source_row", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["source_sha256", "source_sheet", "source_row"],
                                    name="hist_payable_source_row_unique"),
            models.CheckConstraint(condition=Q(supplier__isnull=False, factory__isnull=True)
                                   | Q(supplier__isnull=True, factory__isnull=False), name="hist_payable_one_party"),
            models.CheckConstraint(condition=Q(source_row__gt=0), name="hist_payable_positive_row"),
        ]
