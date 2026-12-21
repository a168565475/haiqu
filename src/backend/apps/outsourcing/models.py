from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel, uppercase_code_validator
from apps.core.payment_terms import PaymentCycle


class FactoryStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "启用"
    DISABLED = "DISABLED", "停用"


class OutsourcingFactory(TimeStampedModel):
    factory_number = models.CharField(max_length=50, unique=True, validators=[uppercase_code_validator])
    name = models.CharField(max_length=255)
    processing_type = models.CharField(max_length=200)
    estimated_output = models.DecimalField(
        max_digits=18, decimal_places=4, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    estimated_output_unit = models.CharField(max_length=50, blank=True)
    estimated_output_period = models.CharField(max_length=50, blank=True)
    contact_name = models.CharField(max_length=100)
    contact_phone = models.CharField(max_length=100)
    address = models.CharField(max_length=500)
    remark = models.TextField(blank=True)
    payment_cycle = models.CharField(max_length=20, choices=PaymentCycle.choices, blank=True, default="")
    status = models.CharField(max_length=20, choices=FactoryStatus.choices, default=FactoryStatus.ACTIVE)
    version = models.PositiveIntegerField(default=1)
    created_by_employee = models.ForeignKey(
        "organizations.Employee", on_delete=models.PROTECT, related_name="created_outsourcing_factories"
    )
    updated_by_employee = models.ForeignKey(
        "organizations.Employee", on_delete=models.PROTECT, related_name="updated_outsourcing_factories"
    )

    class Meta:
        db_table = "outsourcing_factory"
        ordering = ["-updated_at", "-id"]
        permissions = [
            ("view_all_outsourcingfactory", "可查看全部加工厂"),
            ("disable_outsourcingfactory", "可停用加工厂"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=FactoryStatus.values), name="outs_factory_status_valid"),
            models.CheckConstraint(condition=Q(version__gt=0), name="outs_factory_version_positive"),
            models.CheckConstraint(
                condition=Q(estimated_output__isnull=True) | Q(estimated_output__gte=0),
                name="outs_factory_output_nonnegative",
            ),
        ]
        indexes = [models.Index(fields=["status", "name", "id"], name="outs_factory_status_name_idx")]

    def delete(self, *args, **kwargs):
        raise ValidationError("加工厂不允许物理删除，请使用停用。")


class OutsourcingFactoryCraft(TimeStampedModel):
    factory = models.ForeignKey(OutsourcingFactory, on_delete=models.PROTECT, related_name="craft_links")
    craft = models.ForeignKey("workshop_config.Craft", on_delete=models.PROTECT, related_name="outsourcing_factories")
    craft_name_snapshot = models.CharField(max_length=100)

    class Meta:
        db_table = "outsourcing_factory_craft"
        ordering = ["factory", "craft_name_snapshot", "id"]
        constraints = [
            models.UniqueConstraint(fields=["factory", "craft"], name="outs_factory_craft_unique"),
        ]
        indexes = [models.Index(fields=["craft", "factory"], name="outs_factory_craft_idx")]


from .tube_models import (PriceUnit, TubeOutsourcingAction, TubeOutsourcingLine, TubeOutsourcingInput, TubeOutsourcingMaterial,
                         TubeOutsourcingOrder, TubeOutsourcingReceipt, TubeOutsourcingReceiptLine,
                         TubeSourceKind)  # noqa: E402,F401
from .plan_models import TubePlanReceipt, TubePlanReceiptLine, TubePlanRecordCorrection  # noqa: E402,F401
from .quality_models import OutsourcingQualityReceipt, OutsourcingQualityLine  # noqa: E402,F401
