from django.db.models import CharField, Prefetch, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce

from .models import MaterialReturn, MaterialReturnLine
from .return_schema import registration_schema_ready
from .selectors import accessible_material_issues, scope_material_workshop_records


RETURN_PERMISSION = "material_issues.review_materialissue"


def returnable_issues(request):
    issues = accessible_material_issues(request, RETURN_PERMISSION).filter(
        Q(product_line__isnull=False) | Q(issue_scope="TASK_PACKAGING", status="ISSUED"),
        production_task__isnull=False, workshop__isnull=False, lines__isnull=False,
    ).distinct()
    return issues if registration_schema_ready() else issues.filter(status="ISSUED")


def visible_return_lines(request):
    # 实收登记独立留存，待审核领料单即使随后改行或删除，也按登记时的车间与任务授权查阅。
    lines = MaterialReturnLine.objects.annotate(scope_workshop=Coalesce(
        KeyTextTransform("workshop_id", "snapshot"), Cast("issue_line__issue__workshop_id", CharField()),
        output_field=CharField(),
    ))
    return scope_material_workshop_records(request, lines, RETURN_PERMISSION, task="document__production_task", workshop="scope_workshop")


def material_return_records(request):
    lines = visible_return_lines(request)
    return MaterialReturn.objects.filter(pk__in=lines.order_by().values("document_id")).select_related(
        "production_task", "actor_employee",
    ).prefetch_related(Prefetch("lines", queryset=lines))
