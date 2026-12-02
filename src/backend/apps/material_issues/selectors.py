from django.db.models import Prefetch, Q

from apps.production_tasks.selectors import accessible_production_tasks, legacy_accessible_production_tasks

from .models import MaterialIssue, MaterialIssuePublicStockAllocation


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
