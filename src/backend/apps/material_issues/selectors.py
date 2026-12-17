from collections import defaultdict
from decimal import Decimal

from django.db.models import Prefetch, Q, Sum

from apps.inventory.models import MaterialStockMovement, PublicStockMovement
from apps.access_control.workshop_scopes import filter_task_products
from apps.production_tasks.models import ProductionTaskProduct
from apps.production_tasks.selectors import accessible_production_tasks, legacy_accessible_production_tasks

from .models import MaterialIssue, MaterialIssueLine, MaterialIssuePublicStockAllocation


def accessible_material_issues(request, permission=None):
    from apps.access_control.resource_scopes import current_permission
    code = permission or current_permission(request, 'material_issues.view_materialissue')
    queryset = MaterialIssue.objects.all()
    if request.user.is_superuser or (code == 'material_issues.view_materialissue' and request.user.has_perm("material_issues.view_all_materialissue")):
        return queryset
    return scope_material_workshop_records(request, queryset, code, task='production_task', workshop='workshop_id',
        unassigned=Q(production_task__isnull=True, created_by_employee=request.employee))


def scope_material_workshop_records(request, queryset, code, *, task, workshop, unassigned=None):
    from apps.access_control.resource_scopes import enforcing, has_legacy_permission, resource_ids
    from apps.access_control.role_policy import filter_task_scope
    if request.user.is_superuser:
        return queryset
    if enforcing(request, code):
        ids = resource_ids(request, code, 'WORKSHOP', include_legacy=False)
        if ids is None:
            return queryset
        selected = queryset.filter(**{f'{workshop}__in': ids}).distinct() | filter_task_scope(
            request, queryset, code, task_lookup=task).distinct()
        if not has_legacy_permission(request, code):
            return selected
        tasks = legacy_accessible_production_tasks(request)
    else:
        selected = None
        tasks = accessible_production_tasks(request)
    legacy = Q(**{f'{task}__in': tasks.order_by().values('id')})
    if unassigned is not None:
        legacy |= unassigned
    legacy_records = queryset.filter(legacy)
    return legacy_records if selected is None else selected | legacy_records.distinct()


def _shared_auxiliary_dispatches(task_id, pools):
    """车缝合单的共用辅料只记任务，不在各产品的已外发数里。"""
    from apps.outsourcing.sewing_group_materials import GROUP_MATERIAL_REVERSAL, GROUP_MATERIAL_SOURCE

    totals = defaultdict(Decimal)
    for model, material_field, unit_field in (
        (PublicStockMovement, "balance__identity_key", "balance__unit_id"),
        (MaterialStockMovement, "balance__raw_material_id", "balance__unit__unit_name"),
    ):
        ids = pools.get(model)
        if not ids:
            continue
        movements = model.objects.filter(
            production_task_id=task_id, source_type__in=[GROUP_MATERIAL_SOURCE, GROUP_MATERIAL_REVERSAL],
            **{material_field + "__in": ids},
        ).order_by().values(material_field, unit_field, "direction").annotate(total=Sum("quantity"))
        for movement in movements:
            key = (str(movement[material_field]), str(movement[unit_field]))
            totals[key] += movement["total"] if movement["direction"] == "OUT" else -movement["total"]
    return totals


def selectable_task_materials(task, product_ids, rows, original=None):
    """只过滤领料弹窗。原单行仍可还原，库存不足、待审核均不等于已领完。"""
    pools = defaultdict(set)
    keys = {}
    for row in rows:
        if row["line_type"] != "RAW" or row["section_code"] != "AUXILIARY":
            continue
        identity = row.get("conversion_snapshot", {}).get("public_identity")
        if identity:
            key = (identity["identity_key"], str(identity["unit_id"]))
            pools[PublicStockMovement].add(key[0])
        else:
            key = (row["stock_item_id"], row["unit"])
            pools[MaterialStockMovement].add(key[0])
        keys[row["requirement_id"]] = key
    if not keys:
        return rows

    # 共用出库没有产品归属，不能把整单的外发量算给当前可见的部分款色。
    shared = {} if task.products.exclude(pk__in=product_ids).exists() else _shared_auxiliary_dispatches(task.pk, pools)
    keep = {line["id"] for line in original.assembly_batch.get("lines", [])} if original else set()
    visible = []
    for row in rows:
        key = keys.get(row["requirement_id"])
        if key is not None:
            required = Decimal(row["required_quantity"])
            issued = Decimal(row["internal_issued_quantity"]) + Decimal(row["outsourcing_issued_quantity"])
            # 同一个旧物料可能按 BOM 属性拆成多行，共用发出量只抵一次。
            extra = min(max(shared.get(key, 0), 0), max(required - issued, 0))
            if extra:
                shared[key] -= extra
                issued += extra
                remaining = str(max(required - issued - Decimal(row["pending_issue_quantity"]), 0))
                row = dict(row, outsourcing_issued_quantity=str(Decimal(row["outsourcing_issued_quantity"]) + extra),
                           order_remaining=remaining, product_order_remaining=remaining)
            if required > 0 and issued >= required and row["requirement_id"] not in keep:
                continue
        visible.append(row)
    return visible


def material_issue_products_with_context(task):
    return task.products.select_related(
        "image_file", "unit", "production_task",
        "sales_order_delivery_batch_line__sales_order_line__product_image",
    ).prefetch_related("images__image_file").order_by("line_number", "id")


def issue_list_products(issues, request):
    """只汇总本页领料单实际关联的款色。编辑移除的成员和任务中未领料的款不计入。"""
    tasks = {}
    active = {}
    products = defaultdict(set)
    packages = {}
    for issue in issues:
        batch = issue.assembly_batch
        if not batch and issue.issue_scope != "TASK_PACKAGING":
            continue
        tasks[issue.pk] = issue.production_task_id
        if issue.issue_scope == "TASK_PACKAGING":
            packages[issue.pk] = issue.pk
        if batch.get("members"):
            active[issue.pk] = set(batch["members"])
        for product in batch.get("products", []):
            products[issue.pk].add(product["product_line_id"])
    members = MaterialIssue.objects.filter(assembly_root_id__in=active).order_by().values_list(
        "assembly_root_id", "id", "product_line_id", "issue_scope")
    for root, member, product, scope in members:
        if str(member) not in active[root]:
            continue
        if product:
            products[root].add(str(product))
        elif scope == "TASK_PACKAGING":
            packages[member] = root
    # 同一规格包材可以属于多款，使用领用时冻结的产品来源。
    for member, ids in MaterialIssueLine.objects.filter(issue_id__in=packages).order_by().values_list(
            "issue_id", "conversion_snapshot__product_line_ids"):
        products[packages[member]].update(ids or [])
    rows = ProductionTaskProduct.objects.filter(production_task_id__in=tasks.values()).only(
        "production_task_id", "product_name_snapshot", "specification_snapshot", "color_name_snapshot", "material_snapshot",
    )
    rows = filter_task_products(rows, request, "material_issues.view_materialissue")
    by_task = defaultdict(list)
    for product in rows.order_by("line_number", "pk"):
        by_task[product.production_task_id].append(product)
    return {root: [p for p in by_task[task_id] if str(p.pk) in products[root]] for root, task_id in tasks.items()}


def material_issues_with_context(queryset=None):
    if queryset is None:
        queryset = MaterialIssue.objects.all()
    return queryset.select_related(
        "production_task",
        "production_task__customer_account",
        "product_line",
        "product_line__image_file",
        "product_line__unit",
        "product_line__production_task",
        "product_line__sales_order_delivery_batch_line__sales_order_line__product_image",
        "workshop",
        "recipient_workshop_employee",
        "created_by_employee",
        "updated_by_employee",
        "submitted_by_employee",
        "issued_by_employee",
    ).prefetch_related(
        "product_line__images__image_file",
        "lines__requirement",
        "lines__batch_allocations",
        # 已出库明细只读冻结扣量；避免默认外键排序联查当前库存及库区。
        Prefetch("lines__public_stock_allocations", queryset=MaterialIssuePublicStockAllocation.objects.order_by("line_id", "created_at", "id")),
        "lines__semi_requirement__bom_line",
        "lines__semi_requirement__completed_craft",
        "lines__semi_requirement__unit",
        "lines__raw_material__category",
        "lines__raw_material__color",
        "lines__semi_finished_balance__bom_line",
        "lines__semi_finished_balance__completed_craft",
        "lines__semi_finished_balance__zone__warehouse",
        "lines__unit",
        "audit_events__actor_employee",
    )


def search_material_issues(queryset, keyword):
    if not keyword:
        return queryset
    return queryset.filter(
        Q(issue_number__icontains=keyword)
        | Q(production_task__task_number__icontains=keyword)
        | Q(production_task__order_number__icontains=keyword)
        | Q(product_line__product_name_snapshot__icontains=keyword)
        | Q(recipient_name_snapshot__icontains=keyword)
    ).distinct()
