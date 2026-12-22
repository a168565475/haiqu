from django.db import models
from django.db.models import F, Q

from apps.core.models import TimeStampedModel
from .outsource_payable_models import protect_outsource_settlement


class SupplierPaymentApplication(TimeStampedModel):
    number = models.CharField(max_length=50, unique=True)
    applied_on = models.DateField()
    supplier = models.ForeignKey("procurement.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    supplier_name_snapshot = models.CharField(max_length=255)
    payee = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=24, decimal_places=2)
    note = models.CharField(max_length=500, blank=True)
    department_name_snapshot = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")
    recorded_by_name_snapshot = models.CharField(max_length=150)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        "organizations.Employee", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    withdrawal_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "finance_supplier_payment_application"
        default_permissions = ("add",)
        permissions = [("withdraw_supplierpaymentapplication", "撤回供应商付款申请")]
        indexes = [models.Index(fields=["supplier", "applied_on"], name="fin_sup_app_supplier_date")]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0) & ~Q(payee=""), name="fin_sup_application_positive"),
            models.CheckConstraint(
                condition=(
                    Q(withdrawn_at__isnull=True, withdrawn_by__isnull=True, withdrawal_reason="")
                    | (Q(withdrawn_at__isnull=False, withdrawn_by__isnull=False) & ~Q(withdrawal_reason=""))
                ),
                name="fin_sup_application_withdrawal",
            ),
        ]

    @property
    def remaining_amount(self):
        return 0 if self.withdrawn_at else self.amount - self.paid_amount

    @property
    def factory_id(self):
        return None if self.supplier_id else self.factory_link.factory_id

    @property
    def party_type(self):
        return "SUPPLIER" if self.supplier_id else "FACTORY"


class SupplierPaymentApplicationLine(TimeStampedModel):
    application = models.ForeignKey(SupplierPaymentApplication, on_delete=models.PROTECT, related_name="lines")
    payable = models.ForeignKey("finance.PurchasePayable", null=True, blank=True, on_delete=models.PROTECT, related_name="payment_application_lines")
    manual_payable = models.ForeignKey(
        "finance.ManualPayable", null=True, blank=True, on_delete=models.PROTECT, related_name="payment_application_lines",
    )
    opening_payable = models.ForeignKey(
        "finance.OpeningBalancePayable", null=True, blank=True, on_delete=models.PROTECT, related_name="payment_application_lines",
    )
    payable_number = models.CharField(max_length=50)
    inbound_date = models.DateField()
    confirmed_amount = models.DecimalField(max_digits=22, decimal_places=2)
    offset_amount = models.DecimalField(max_digits=22, decimal_places=2)
    amount = models.DecimalField(max_digits=22, decimal_places=2)
    released_amount = models.DecimalField(max_digits=22, decimal_places=2, default=0)

    class Meta:
        db_table = "finance_supplier_payment_application_line"
        default_permissions = ()
        ordering = ("inbound_date", "payable_number", "id")
        constraints = [
            models.UniqueConstraint(fields=["application", "payable"], name="fin_sup_app_line_unique"),
            models.UniqueConstraint(
                fields=["application", "manual_payable"],
                condition=Q(manual_payable__isnull=False),
                name="fin_sup_app_line_manual_unique",
            ),
            models.UniqueConstraint(
                fields=["application", "opening_payable"],
                condition=Q(opening_payable__isnull=False),
                name="fin_sup_app_line_opening_unique",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0, released_amount__gte=0, released_amount__lte=F("amount")),
                name="fin_sup_app_line_amounts",
            ),
        ]

    @property
    def outsource_payable_id(self):
        if self.payable_id or self.manual_payable_id or self.opening_payable_id:
            return None
        return self.origin_link.outsource_payable_id

    @property
    def original_payable_id(self):
        return self.payable_id or self.manual_payable_id or self.opening_payable_id or self.outsource_payable_id

    @property
    def payable_kind(self):
        if self.payable_id:
            return "PURCHASE"
        if self.manual_payable_id:
            return "MANUAL"
        if self.opening_payable_id:
            return "OPENING"
        return "OUTSOURCE"


class FactoryPaymentApplicationParty(models.Model):
    application = models.OneToOneField(
        SupplierPaymentApplication, primary_key=True, on_delete=protect_outsource_settlement, related_name="factory_link",
    )
    factory = models.ForeignKey("outsourcing.OutsourcingFactory", on_delete=protect_outsource_settlement, related_name="+")

    class Meta:
        db_table = "finance_factory_payment_application_party"
        default_permissions = ()


class OutsourcePaymentApplicationSource(models.Model):
    line = models.OneToOneField(
        SupplierPaymentApplicationLine, primary_key=True, on_delete=protect_outsource_settlement, related_name="origin_link",
    )
    outsource_payable = models.ForeignKey("finance.OutsourcePayable", on_delete=protect_outsource_settlement, related_name="+")

    class Meta:
        db_table = "finance_outsource_payment_application_source"
        default_permissions = ()
