from decimal import Decimal

from django.db.models import F, Q, Sum

from .models import Consumable, ConsumableMovement, MaterialStockDirection


def consumable_supplier_names():
    return (
        ConsumableMovement.objects.filter(direction=MaterialStockDirection.IN)
        .exclude(supplier_name="")
        .order_by("supplier_name")
        .values_list("supplier_name", flat=True)
        .distinct()
    )


def consumable_stock():
    return Consumable.objects.annotate(
        total_in=Sum("movements__quantity", filter=Q(movements__direction=MaterialStockDirection.IN), default=Decimal("0")),
        total_out=Sum("movements__quantity", filter=Q(movements__direction=MaterialStockDirection.OUT), default=Decimal("0")),
    ).annotate(available_quantity=F("total_in") - F("total_out")).order_by("name", "specification")
