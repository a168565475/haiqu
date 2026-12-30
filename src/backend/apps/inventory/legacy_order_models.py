from django.db import models

from apps.core.models import TimeStampedModel


class LegacyFinishedOrder(TimeStampedModel):
    """没有在办生产任务单的成品订单资料，单号去掉开头的 HT。"""

    order_number = models.CharField(max_length=100, unique=True)
    product_name = models.CharField(max_length=200, blank=True, default="", db_default="")
    order_quantity = models.PositiveBigIntegerField(null=True, blank=True)
    ship_date = models.DateField(null=True, blank=True)
    closed = models.BooleanField(default=False)
    produced = models.BooleanField(default=False, db_default=False)
    note = models.TextField(blank=True)

    class Meta:
        db_table = "inventory_legacy_finished_order"
        default_permissions = ()
