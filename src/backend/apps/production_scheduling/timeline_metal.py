"""金工加工的不可变业务凭证，补充通用审计没有覆盖的动作。"""
from apps.access_control.module_policy import has_permission
from apps.material_issues import models
from apps.material_issues.processing_selectors import processing_lines
from .detail_related import _read_request


def metal_events(request, task_id, product_ids):
    from .timeline import event_row
    permission = "material_issues.view_metalprocessingsource"
    if not has_permission(request, permission):
        return []
    lines = processing_lines(_read_request(request, permission), permission=permission).filter(
        issue__production_task_id=task_id, issue__product_line_id__in=product_ids)
    sources = models.MetalProcessingSource.objects.filter(issue_line__in=lines)
    rows = []
    for model, label, action in (
        (models.MetalProcessingCompletion, "金工加工", "COMPLETED"),
        (models.MetalProcessingClosure, "金工加工", "CLOSED"),
    ):
        for record in model.objects.filter(source__in=sources).select_related("actor_employee"):
            rows.append(event_row(identity=f"metal:{model.__name__}:{record.pk}", kind="METAL_PROCESSING",
                label=label, action=action, actor=record.actor_employee.display_name,
                at=record.created_at, number="", path=None, after={"remark": getattr(record, "remark", "")}))
    return rows
