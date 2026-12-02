from django.db import models

from apps.core.models import TimeStampedModel
from .return_schema import protect_return_source


class MaterialReturn(TimeStampedModel):
    return_number = models.CharField(max_length=50, unique=True)
    production_task = models.ForeignKey("production_tasks.ProductionTask", on_delete=protect_return_source, related_name="material_returns")
    actor_employee = models.ForeignKey("organizations.Employee", on_delete=protect_return_source, related_name="material_returns")
    client_request_id = models.UUIDField(unique=True)
    request_payload_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "material_return"
        ordering = ["-created_at", "-id"]


class MaterialReturnLine(TimeStampedModel):
    document = models.ForeignKey(MaterialReturn, on_delete=models.PROTECT, related_name="lines")
    issue_line = models.ForeignKey("material_issues.MaterialIssueLine", null=True, on_delete=protect_return_source, related_name="return_lines")
    # 原领料可能写三种库存流水；按实际出库流水拆行，精确对应同一库区。
    source_kind = models.CharField(max_length=8)
    source_id = models.UUIDField(db_index=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    issue_quantity = models.DecimalField(max_digits=18, decimal_places=4)
    snapshot = models.JSONField()

    class Meta:
        db_table = "material_return_line"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["document", "source_kind", "source_id"], name="mat_return_source_uniq"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0) & (
                models.Q(source_kind="REGISTER", issue_line__isnull=True, issue_quantity=0) |
                models.Q(source_kind__in=["PUBLIC", "MATERIAL", "SEMI"], issue_line__isnull=False, issue_quantity__gt=0)
            ), name="mat_return_source_qty"),
        ]
