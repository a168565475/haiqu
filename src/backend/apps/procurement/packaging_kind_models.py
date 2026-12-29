from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import TimeStampedModel


class PackagingKind(TimeStampedModel):
    """一张单一般都要有的包材种类。按品名里的字认，写法再多也算同一类。"""
    name = models.CharField(max_length=50, unique=True)
    keywords = ArrayField(models.CharField(max_length=50))
    excluded = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "procurement_packaging_kind"
        ordering = ["sort_order", "name"]
        default_permissions = ()


class PackagingKindSkip(TimeStampedModel):
    """这张任务单不要这一类包材，不再提醒。"""
    production_task = models.ForeignKey(
        "production_tasks.ProductionTask", on_delete=models.CASCADE, related_name="packaging_kind_skips")
    kind_name = models.CharField(max_length=50)
    created_by_employee = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "procurement_packaging_kind_skip"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["production_task", "kind_name"], name="packaging_kind_skip_once"),
        ]
