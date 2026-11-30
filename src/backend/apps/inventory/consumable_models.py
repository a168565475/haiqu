from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel

from .models import MaterialStockDirection


class Consumable(TimeStampedModel):
    name = models.CharField(max_length=200)
    specification = models.CharField(max_length=200)
    unit = models.CharField(max_length=30)

    class Meta:
        db_table = "inventory_consumable"
        verbose_name = "耗材库存"
        ordering = ["name", "specification"]
        default_permissions = ("view",)
        constraints = [
            models.UniqueConstraint(fields=["name", "specification"], name="inv_consumable_identity_uniq"),
        ]


class ConsumableMovement(TimeStampedModel):
    consumable = models.ForeignKey(Consumable, on_delete=models.PROTECT, related_name="movements")
    client_request_id = models.UUIDField(unique=True)
    direction = models.CharField(max_length=3, choices=MaterialStockDirection.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    supplier_name = models.CharField(max_length=255, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    recipient_name = models.CharField(max_length=150, blank=True)
    actor_employee = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, null=True, blank=True)
    source_reference = models.CharField(max_length=120, blank=True, default="", db_default="")
    source_date = models.DateField(null=True, blank=True)
    actor_name = models.CharField(max_length=150)

    class Meta:
        db_table = "inventory_consumable_movement"
        verbose_name = "耗材收发"
        ordering = ["-created_at", "-id"]
        default_permissions = ("add",)
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="inv_consumable_movement_positive"),
            models.CheckConstraint(
                condition=Q(actor_employee__isnull=False) | ~Q(source_reference=""),
                name="inv_consumable_movement_actor",
            ),
            models.CheckConstraint(
                condition=(
                    Q(direction=MaterialStockDirection.IN, recipient_name="")
                    & ((Q(unit_price__isnull=False, unit_price__gte=0) & ~Q(supplier_name=""))
                       | (~Q(source_reference="") & (Q(unit_price__isnull=True) | Q(unit_price__gte=0))))
                    | Q(direction=MaterialStockDirection.OUT, supplier_name="", unit_price__isnull=True)
                    & (~Q(recipient_name="") | ~Q(source_reference=""))
                ),
                name="inv_consumable_movement_fields",
            ),
        ]
