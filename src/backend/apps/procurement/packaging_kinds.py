"""包材常用种类：任务单的 BOM 里没有的列出来，由跟单决定加进来还是这单不要。只提醒，不拦下单。"""
from collections import defaultdict

from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.boms.models import Bom, BomLine
from apps.core.audit import write_audit_log

from .models import PurchaseGroupLine, PurchaseScope
from .packaging_kind_models import PackagingKind, PackagingKindSkip
from .purchase_scope import is_packaging_bom_line

# 还没在页面上改过时用这一份；第一次保存后以数据库里的为准。
DEFAULT_KINDS = (
    {"name": "纸箱", "keywords": ["箱", "全盖", "半盖"], "excluded": ["唛", "不干胶"]},
    {"name": "不干胶", "keywords": ["不干胶"], "excluded": []},
    {"name": "说明书", "keywords": ["说明书"], "excluded": []},
    {"name": "水洗标", "keywords": ["水洗标"], "excluded": ["外袋"]},
    {"name": "外袋水洗标", "keywords": ["外袋水洗标", "外袋标"], "excluded": []},
)


def packaging_kinds():
    saved = [{"name": row.name, "keywords": row.keywords, "excluded": row.excluded} for row in PackagingKind.objects.all()]
    return saved or [dict(row) for row in DEFAULT_KINDS]


def _belongs(kind, name):
    return any(word in name for word in kind["keywords"]) and not any(word in name for word in kind["excluded"])


def _material_names(task_ids):
    """每张单已经有的包材品名：最新 BOM 里录的（外供的也算），加上采购时补进来的。"""
    names = defaultdict(set)
    latest = dict(Bom.objects.filter(production_task_id__in=task_ids, archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-id").distinct("product_line_id").values_list("pk", "production_task_id"))
    for line in BomLine.objects.filter(section__bom_id__in=latest).select_related("section"):
        if is_packaging_bom_line(line):
            names[latest[line.section.bom_id]].add(line.part_name or line.material)
    lines = PurchaseGroupLine.objects.filter(
        purchase_group__production_task_id__in=task_ids, purchase_group__purchase_scope=PurchaseScope.PACKAGING,
        purchase_group__archived_at__isnull=True,
    ).values_list("purchase_group__production_task_id", "source_snapshot__part_name_snapshot", "source_snapshot__material_snapshot")
    for task_id, name, material in lines:
        names[task_id].add(name or material or "")
    return names


def packaging_kind_status(tasks):
    kinds = packaging_kinds()
    tasks = list(tasks)
    names = _material_names([task.pk for task in tasks])
    skipped = defaultdict(dict)
    for row in PackagingKindSkip.objects.filter(production_task__in=tasks).select_related("created_by_employee"):
        skipped[row.production_task_id][row.kind_name] = row.created_by_employee.display_name
    result = []
    for task in tasks:
        absent = [kind["name"] for kind in kinds if not any(_belongs(kind, name) for name in names[task.pk])]
        result.append({
            "production_task_id": task.pk, "task_number": task.task_number,
            "missing": [name for name in absent if name not in skipped[task.pk]],
            "skipped": [{"name": name, "by": skipped[task.pk][name]} for name in absent if name in skipped[task.pk]],
        })
    return {"kinds": kinds, "tasks": result}


@transaction.atomic
def skip_packaging_kind(*, task, name, skipped, request):
    if skipped and name not in {kind["name"] for kind in packaging_kinds()}:
        raise NotFound("这一类包材已经不在常用种类里，请刷新。")
    if skipped:
        _, changed = PackagingKindSkip.objects.get_or_create(
            production_task=task, kind_name=name, defaults={"created_by_employee": request.employee})
    else:
        changed, _ = PackagingKindSkip.objects.filter(production_task=task, kind_name=name).delete()
    if changed:
        write_audit_log(object_type="PRODUCTION_TASK", object_id=task.pk, actor_employee=request.employee, request=request,
                        action="PACKAGING_KIND_SKIPPED" if skipped else "PACKAGING_KIND_RESTORED", after_data={"kind": name})


@transaction.atomic
def save_packaging_kinds(*, kinds, request):
    before = packaging_kinds()
    PackagingKind.objects.all().delete()
    PackagingKind.objects.bulk_create([PackagingKind(sort_order=index, **kind) for index, kind in enumerate(kinds)])
    write_audit_log(object_type="PACKAGING_KINDS", object_id=PackagingKind.objects.first().pk, action="UPDATED",
                    actor_employee=request.employee, before_data={"kinds": before}, after_data={"kinds": kinds}, request=request)
