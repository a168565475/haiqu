"""导入检查只能取本次获准查看的任务和被选中的有效目录资料。"""
from django.db.models import F, Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.access_control import module_policy
from apps.material_catalog.models import MaterialAllowedUnit, MaterialCatalog
from apps.production_tasks.models import ProductionTask
from apps.production_tasks.selectors import accessible_production_tasks


def importable_tasks(request):
    view = "production_tasks.view_productiontask"
    if not module_policy.has_permission(request, view):
        raise PermissionDenied("当前账号没有查看生产任务单的权限。")
    visible = accessible_production_tasks(request, permission=view)
    creatable = accessible_production_tasks(request, permission="boms.add_bom")
    tasks = ProductionTask.objects.filter(pk__in=visible.values("pk"), archived_at__isnull=True)
    return tasks.filter(pk__in=creatable.values("pk"))


def task_context(request, task_id, extraction, *, lock=False):
    tasks = importable_tasks(request).filter(pk=task_id)
    task = (tasks.select_for_update() if lock else tasks).only("pk", "task_number", "status", "updated_at").first()
    if not task:
        raise NotFound("未找到可访问的生产任务。")
    if task.task_number != extraction["task"]:
        raise ValidationError({"task": "单号和所选任务不一致。"})
    lines = task.products.select_related("product_catalog").order_by("pk").only(
        "id", "production_task_id", "line_number", "material_snapshot", "quantity", "product_catalog_id", "updated_at",
        "product_catalog__materials", "product_catalog__archived_at", "product_catalog__updated_at",
    )
    if lock:
        lines = lines.select_for_update(of=("self",))
    products = {str(p.pk): p for p in lines}
    selected = {p["id"] for p in extraction["products"]}
    if selected - products.keys():
        raise ValidationError({"products": "存在不属于所选任务的产品行。"})
    if selected != products.keys() and any(row.get("scope") == "ALL" for row in extraction["rows"]):
        raise ValidationError({"products": "整单共用行需列全任务款色。只做部分款色请逐行指定适用范围。"})
    return task, products


def material_options(request, rows, *, lock=False):
    ids = {row["material_catalog_id"] for row in rows if row.get("material_catalog_id")}
    if not ids:
        return {}, {}
    if not module_policy.has_permission(request, "material_catalog.view_materialcatalog"):
        raise PermissionDenied("当前账号没有查看原料目录的权限。")
    query = MaterialCatalog.objects.filter(
        pk__in=ids, archived_at__isnull=True,
    ).order_by("pk").only("id", "name", "category_key", "template_key", "updated_at")
    catalogs = {str(c.pk): c for c in (query.select_for_update() if lock else query)}
    # 与 require_catalog_unit 的有效性口径一致，整单一次读取。
    units = MaterialAllowedUnit.objects.filter(
        Q(unit__catalog_owner__isnull=True) | Q(unit__catalog_owner_id=F("catalog_id")),
        catalog_id__in=catalogs, scope="BASE", archived_at__isnull=True,
        unit__status="ACTIVE", unit__archived_at__isnull=True,
    ).values_list("catalog_id", "unit_id", "unit__unit_name")
    return catalogs, {(str(c), str(u)): name for c, u, name in units}
