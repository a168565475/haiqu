from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext

from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery, Sum
from django.urls import reverse
from django.utils import timezone

from apps.core.api.exceptions import DatabaseMigrationRequired

from .models import WageScheme, WageSchemeAction, WageSchemeEvent, WageSchemeLine, WageSchemeLineCuttingGroup, WageSchemeStatus, WorkCountingMode, WorkReport, WorkReportLine


CUTTING_GROUP_COLUMN_MIGRATION = "0017_cutting_groups_and_scheme_withdrawals"
CUTTING_GROUP_STORAGE_MIGRATION = "0018_wage_scheme_cutting_group_storage"


def reporting_source_products(request, permission):
    from apps.access_control.resource_scopes import enforcing
    from apps.access_control.role_policy import filter_task_scope
    from apps.production_scheduling.models import ProductionScheduleProduct, ScheduleStatus
    from apps.production_scheduling.selectors import accessible_production_schedules
    queryset = ProductionScheduleProduct.objects.filter(
        removed_at__isnull=True, schedule__record_status=ScheduleStatus.ACTIVE)
    if not enforcing(request, permission):
        return queryset.filter(schedule__in=accessible_production_schedules(request))
    ids = allowed_workshop_ids(request, permission=permission, for_work_reports=permission.endswith('workreport'))
    selected = queryset if ids is None else queryset.filter(crafts__removed_at__isnull=True, crafts__craft__workshop_id__in=ids)
    followed = filter_task_scope(request, queryset, permission, 'schedule__production_task')
    return selected.distinct() | followed.distinct()


def reporting_source_crafts(request, permission, queryset=None):
    """按产品所属任务与本动作车间授权过滤每条工艺，避免跨任务拼接车间范围。"""
    from apps.access_control.role_policy import filter_task_scope
    from apps.production_scheduling.models import ProductionScheduleProductCraft
    from apps.production_scheduling.selectors import available_internal_craft_links
    if queryset is None:
        queryset = ProductionScheduleProductCraft.objects.filter(removed_at__isnull=True,
            schedule_product__removed_at__isnull=True, schedule_product__schedule__record_status='ACTIVE')
    queryset = available_internal_craft_links(queryset)
    ids = allowed_workshop_ids(request, permission=permission, for_work_reports=permission.endswith('workreport'))
    selected = queryset if ids is None else queryset.filter(craft__workshop_id__in=ids)
    followed = filter_task_scope(request, queryset, permission, 'schedule_product__schedule__production_task')
    return selected.distinct() | followed.distinct()


def reporting_source_workshop_ids(request, permission='workshop_reporting.view_workreport'):
    """只供读取选项使用；不能用于写入权限判断。"""
    from apps.workshop_config.models import Workshop
    ids = allowed_workshop_ids(request, permission=permission, for_work_reports=permission.endswith('workreport'))
    if ids is None:
        return None
    sources = reporting_source_crafts(request, permission)
    return Workshop.objects.filter(Q(pk__in=ids) | Q(pk__in=sources.values('craft__workshop_id'))).values_list('pk', flat=True)


def allowed_workshop_ids(request, *, for_work_reports=False, permission=None):
    from apps.access_control import module_policy
    from apps.access_control import resource_scopes
    from apps.workshop_config.models import Workshop
    default = 'workshop_reporting.view_workreport' if for_work_reports else 'workshop_reporting.view_wagescheme'
    code = permission or resource_scopes.current_permission(request, default)
    if resource_scopes.enforcing(request, code):
        ids = resource_scopes.resource_ids(request, code, 'WORKSHOP', include_legacy=False)
        if ids is None:
            return None
        from apps.access_control.sales_policy import access_for
        access = access_for(request)
        legacy = {row['permission'] for row in access['legacy_sources']}
        if code in legacy:
            global_code = 'workshop_reporting.view_all_workreport' if for_work_reports else 'workshop_reporting.view_all_wagescheme'
            if global_code in legacy:
                return None
        return Workshop.objects.filter(pk__in=ids).values_list('pk', flat=True)
    if module_policy.enabled() and module_policy.has_module_grant(request, 'workshop_reporting'):
        return None
    global_permission = (
        "workshop_reporting.view_all_workreport"
        if for_work_reports else "workshop_reporting.view_all_wagescheme"
    )
    if request.user.is_superuser or request.user.has_perm(global_permission):
        return None
    return Workshop.objects.none().values_list("pk", flat=True)


def accessible_wage_schemes(request, permission=None):
    queryset = WageScheme.objects.all()
    workshop_ids = allowed_workshop_ids(request, permission=permission)
    if workshop_ids is not None:
        queryset = queryset.filter(workshop_id__in=workshop_ids)
    return queryset


def wage_scheme_editor_filter(employee_id):
    withdrawal = WageSchemeEvent.objects.filter(
        scheme_id=OuterRef("pk"), action=WageSchemeAction.WITHDRAWN, actor_employee_id=employee_id,
    )
    resubmitted = WageSchemeEvent.objects.filter(
        scheme_id=OuterRef("scheme_id"), action=WageSchemeAction.SUBMITTED,
        scheme_revision__gt=OuterRef("scheme_revision"),
    )
    return Q(created_by_employee_id=employee_id) | Q(Exists(
        withdrawal.filter(~Exists(resubmitted))
    ))


def last_work_report_employees(lines, *, work_item_ids, workshop_id):
    from apps.organizations.models import Employee
    from apps.workshop_config.selectors import roster_employees

    relevant = lines.filter(work_item_id__in=work_item_ids)
    latest = relevant.filter(work_item_id=OuterRef("work_item_id")).order_by(
        "-report__created_at", "-report_id",
    ).values("report_id")[:1]
    employees = roster_employees(Employee.objects.filter(workshop_id=workshop_id))
    rosters = defaultdict(list)
    for work_item_id, employee_id, production_line in relevant.filter(
        report_id=Subquery(latest), workshop_employee__in=employees,
    ).order_by("line_number", "id").values_list("work_item_id", "workshop_employee_id", "production_line"):
        rosters[work_item_id].append({
            "workshop_employee_id": str(employee_id), "production_line": production_line,
        })
    return rosters


def schedule_wage_line_prefetch():
    return Prefetch("lines", queryset=WageSchemeLine.objects.only(
        "scheme_id", "work_item_id", "status", "required_quantity_snapshot",
        "order_quantity_snapshot", "declared_price", "bom_component_identity_snapshot",
    ))


def wage_line_cutting_components(lines):
    group_line_ids = [line.pk for line in lines if line.counting_mode == WorkCountingMode.GROUP]
    if not group_line_ids:
        return {}
    require_wage_line_storage(grouped=True)
    return dict(WageSchemeLineCuttingGroup.objects.filter(line_id__in=group_line_ids).values_list("line_id", "components"))


def wage_line_piece_prices(lines):
    """做一件要做几次的明细：{明细编号: (单价, 次数)}。"""
    from .models import WageSchemeLinePiecePrice, approval_storage_available
    if not lines or not approval_storage_available():
        return {}
    return {pk: (price, times) for pk, price, times in WageSchemeLinePiecePrice.objects.filter(
        line_id__in=[line.pk for line in lines]).values_list("line_id", "unit_price", "times_per_product")}


def require_wage_line_storage(*, grouped):
    applied = set(MigrationRecorder(connection).migration_qs.filter(
        app="workshop_reporting", name__in=[CUTTING_GROUP_COLUMN_MIGRATION, CUTTING_GROUP_STORAGE_MIGRATION],
    ).values_list("name", flat=True))
    if CUTTING_GROUP_STORAGE_MIGRATION not in applied and (grouped or CUTTING_GROUP_COLUMN_MIGRATION in applied):
        raise DatabaseMigrationRequired("请先完成工价裁片组数据库迁移，再处理该工价方案。")


def wage_schemes_with_context(queryset=None):
    queryset = queryset if queryset is not None else WageScheme.objects.all()
    from .models import task_wage_columns_available
    lines = WageSchemeLine.objects.select_related("work_item", "work_item__craft", "work_item__operation")
    if task_wage_columns_available():
        queryset = queryset.select_related("task_column")
        lines = lines.select_related("task_column")
    return queryset.select_related(
        "product_line", "product_line__production_task", "workshop", "scope_craft", "schedule_product",
        "created_by_employee", "updated_by_employee", "approved_by_employee", "parent_scheme",
    ).prefetch_related(
        Prefetch("lines", queryset=lines),
        "scheme_crafts__craft", "events__actor_employee", "change_versions",
    )


def accessible_work_reports(request, permission=None):
    from apps.access_control.resource_scopes import current_permission
    from apps.access_control.role_policy import filter_task_scope
    queryset = WorkReport.objects.all()
    code = permission or current_permission(request, 'workshop_reporting.view_workreport')
    workshop_ids = allowed_workshop_ids(request, for_work_reports=True, permission=code)
    selected = queryset if workshop_ids is None else queryset.filter(workshop_id__in=workshop_ids)
    followed = filter_task_scope(request, queryset, code, 'product_line__production_task')
    return selected.distinct() | followed.distinct()


def work_report_selection_sources(request):
    from apps.production_scheduling.models import ProductionScheduleProductCraft
    from apps.workshop_config.models import CraftType, RecordStatus

    permission = "workshop_reporting.view_workreport"
    reports = accessible_work_reports(request, permission=permission)
    products = reporting_source_products(request, permission)
    crafts = ProductionScheduleProductCraft.objects.filter(
        schedule_product__in=products, removed_at__isnull=True,
        craft_type_snapshot=CraftType.INTERNAL, craft__craft_type=CraftType.INTERNAL,
        craft__status=RecordStatus.ACTIVE, craft__workshop__status=RecordStatus.ACTIVE,
    )
    crafts = reporting_source_crafts(request, permission, crafts)
    return reports, crafts


def work_report_tasks(reports, crafts, keyword=""):
    from apps.production_tasks.models import ProductionTask

    queryset = ProductionTask.objects.filter(
        Q(pk__in=reports.order_by().values("product_line__production_task_id"))
        | Q(pk__in=crafts.order_by().values("schedule_product__schedule__production_task_id"))
    )
    if keyword:
        queryset = queryset.filter(Q(task_number__icontains=keyword) | Q(order_number__icontains=keyword))
    return queryset.order_by("-created_at", "-id")


def work_report_task_products(reports, crafts):
    from apps.production_tasks.models import ProductionTaskProduct

    return ProductionTaskProduct.objects.filter(
        Q(pk__in=reports.order_by().values("product_line_id"))
        | Q(pk__in=crafts.order_by().values("schedule_product__product_line_id"))
    ).select_related(
        "production_task", "image_file", "sales_order_delivery_batch_line__sales_order_line__product_image",
    ).prefetch_related("images__image_file").order_by("production_task_id", "line_number", "id")


def work_reports_in_plan_category(queryset, category):
    from apps.production_scheduling.models import ProductionScheduleProductCraft

    # 历史报工按排产工艺快照归类，不随当前工艺配置修改或移除而变化。
    category_link = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id=OuterRef("schedule_product_id"),
        craft_id=OuterRef("scheme__scope_craft_id"),
        craft_type_snapshot="INTERNAL", plan_category=category,
    )
    return queryset.filter(Exists(category_link))


def work_report_filter_workshops(request):
    from apps.workshop_config.models import Workshop

    ids = reporting_source_workshop_ids(request)
    workshops = Workshop.objects.all()
    if ids is not None:
        reports = accessible_work_reports(request, permission="workshop_reporting.view_workreport")
        workshops = workshops.filter(Q(pk__in=ids) | Q(pk__in=reports.order_by().values("workshop_id")))
    return workshops.values("id", "name")


def work_report_filter_options(request, filters):
    reports, crafts = work_report_selection_sources(request)
    if workshop_id := filters.get("workshop_id"):
        reports = reports.filter(workshop_id=workshop_id)
        crafts = crafts.filter(craft__workshop_id=workshop_id)
    if category := filters.get("plan_category"):
        reports = work_reports_in_plan_category(reports, category)
        crafts = crafts.filter(plan_category=category)
    task_ids = filters.get("production_task_ids")
    keyword = filters["q"]
    if filters["kind"] == "tasks":
        tasks = work_report_tasks(reports, crafts, keyword)
        if task_ids:
            tasks = tasks.filter(pk__in=task_ids)
        return tasks.values("id", "task_number")

    products = work_report_task_products(reports, crafts)
    if task_ids:
        products = products.filter(production_task_id__in=task_ids)
    if product_ids := filters.get("product_line_ids"):
        products = products.filter(pk__in=product_ids)
    if keyword:
        products = products.filter(
            Q(product_code_snapshot__icontains=keyword) | Q(product_name_snapshot__icontains=keyword)
            | Q(product_number_snapshot__icontains=keyword) | Q(production_task__task_number__icontains=keyword)
        )
    return products.values(
        "id", "production_task_id", task_number=F("production_task__task_number"),
        code=F("product_code_snapshot"), name=F("product_name_snapshot"), number=F("product_number_snapshot"),
    )


def _work_report_progress(metrics):
    if not metrics:
        return {"status": "UNAVAILABLE", "percentage": None}
    if any(metric is None for metric in metrics):
        return {"status": "NOT_CONFIGURED", "percentage": None}
    with localcontext() as context:
        context.prec = 48
        required = sum((metric["required_total"] for metric in metrics), Decimal("0"))
        reported = sum((metric["reported_total"] for metric in metrics), Decimal("0"))
        percentage = int(min(Decimal("100"), reported * 100 / required).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP,
        ))
    return {"status": "READY", "percentage": max(0, percentage)}


def work_report_task_cards(tasks, reports, crafts):
    from apps.production_tasks.selectors import production_task_product_image
    from .services import wage_scheme_progress

    task_ids = [task.pk for task in tasks]
    reports = reports.filter(product_line__production_task_id__in=task_ids)
    crafts = crafts.filter(schedule_product__schedule__production_task_id__in=task_ids)
    products_by_task = {task_id: [] for task_id in task_ids}
    for product in work_report_task_products(reports, crafts):
        products_by_task[product.production_task_id].append(product)

    workshops_by_task = {task_id: {} for task_id in task_ids}
    amounts = {}
    # 金额独立从授权报工行汇总，避免连接产品或工艺清单后重复计费。
    for row in reports.order_by().values(
        "product_line__production_task_id", "workshop_id", "workshop__name",
    ).annotate(amount=Sum("lines__amount")):
        task_id, workshop_id = row["product_line__production_task_id"], row["workshop_id"]
        workshops_by_task[task_id][workshop_id] = row["workshop__name"]
        amounts[(task_id, workshop_id)] = row["amount"] or Decimal("0")

    scopes_by_workshop = {}
    for link in crafts.select_related("schedule_product__product_line", "craft__workshop"):
        product = link.schedule_product
        task_id, workshop_id = product.product_line.production_task_id, link.craft.workshop_id
        workshops_by_task[task_id][workshop_id] = link.craft.workshop.name
        scopes_by_workshop.setdefault((task_id, workshop_id), set()).add(
            (product.pk, product.product_line_id, workshop_id, link.craft_id)
        )
    scopes = {scope for values in scopes_by_workshop.values() for scope in values}
    today = timezone.localdate()
    schemes = WageScheme.objects.filter(
        product_line_id__in={scope[1] for scope in scopes},
        workshop_id__in={scope[2] for scope in scopes},
        scope_craft_id__in={scope[3] for scope in scopes},
        status=WageSchemeStatus.APPROVED, effective_from__lte=today,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today)).prefetch_related(schedule_wage_line_prefetch())
    schemes_by_scope = {}
    for scheme in schemes:
        schemes_by_scope.setdefault((scheme.product_line_id, scheme.workshop_id, scheme.scope_craft_id), []).append(scheme)
    cumulative_by_plan = {}
    for (product_id, workshop_id, work_item_id), quantity in work_report_cumulative_quantities(
        reports.filter(schedule_product_id__in={scope[0] for scope in scopes}),
    ).items():
        cumulative_by_plan.setdefault((product_id, workshop_id), {})[work_item_id] = quantity

    payload = []
    for task in tasks:
        task_metrics = []
        workshops = []
        for workshop_id, name in sorted(workshops_by_task[task.pk].items(), key=lambda item: (item[1], str(item[0]))):
            metrics = []
            for product_id, product_line_id, scope_workshop_id, craft_id in scopes_by_workshop.get((task.pk, workshop_id), set()):
                candidates = schemes_by_scope.get((product_line_id, scope_workshop_id, craft_id), [])
                metrics.append(wage_scheme_progress(
                    candidates[0], cumulative_by_plan.get((product_id, workshop_id), {}),
                ) if len(candidates) == 1 else None)
            task_metrics.extend(metrics)
            workshops.append({
                "id": str(workshop_id), "name": name,
                "reported_amount": format(amounts.get((task.pk, workshop_id), Decimal("0")), ".2f"),
                "progress": _work_report_progress(metrics),
            })
        products = products_by_task[task.pk]
        product_data = None
        if products:
            product = products[0]
            image = production_task_product_image(product)
            product_data = {
                "id": str(product.pk), "name": product.product_name_snapshot,
                "number": product.product_number_snapshot,
                "image_url": reverse("work-report-task-product-image", kwargs={
                    "task_id": task.pk, "product_line_id": product.pk,
                }) if image and image.content_type.startswith("image/") else None,
            }
        with localcontext() as context:
            context.prec = 48
            amount = sum((Decimal(workshop["reported_amount"]) for workshop in workshops), Decimal("0"))
        payload.append({
            "id": str(task.pk), "task_number": task.task_number, "order_number": task.order_number,
            "product": product_data, "product_count": len(products), "reported_amount": format(amount, ".2f"),
            "progress": _work_report_progress(task_metrics), "workshops": workshops,
        })
    return payload


def wage_scheme_line_metrics(request, scheme):
    from apps.access_control.module_policy import has_permission
    from apps.access_control.role_policy import filter_task_scope

    permission = "workshop_reporting.view_workreport"
    if not has_permission(request, permission):
        return {}
    workshop_ids = allowed_workshop_ids(request, for_work_reports=True, permission=permission)
    if workshop_ids is not None and str(scheme.workshop_id) not in {str(pk) for pk in workshop_ids}:
        if not filter_task_scope(request, WageScheme.objects.filter(pk=scheme.pk), permission, 'product_line__production_task').exists():
            return {}

    work_item_ids = {line.work_item_id for line in scheme.lines.all()}
    metrics = {
        work_item_id: {"completed_quantity": "0", "completed_amount": "0.00"}
        for work_item_id in work_item_ids
    }
    lines = WorkReportLine.objects.filter(
        report__in=accessible_work_reports(request, permission=permission),
        report__workshop_id=scheme.workshop_id,
        report__scheme__scope_craft_id=scheme.scope_craft_id,
        work_item_id__in=work_item_ids,
    )
    if not scheme.task_group_id:
        lines = lines.filter(report__product_line_id=scheme.product_line_id)
    if scheme.schedule_product_id and not scheme.task_group_id:
        lines = lines.filter(report__schedule_product_id=scheme.schedule_product_id)
    # 工作项跨工价版本累计，金额使用报工时保存的快照，不按当前工价重算。
    for row in lines.order_by().values("work_item_id").annotate(
        completed_quantity=Sum("quantity"), completed_amount=Sum("amount"),
    ):
        metrics[row["work_item_id"]] = {
            "completed_quantity": str(row["completed_quantity"]),
            "completed_amount": str(row["completed_amount"]),
        }
    return metrics


def work_reports_with_context(queryset=None):
    queryset = queryset if queryset is not None else WorkReport.objects.all()
    return queryset.select_related(
        "product_line", "product_line__production_task", "schedule_product", "workshop", "scheme", "scheme__scope_craft",
        "recorder_employee", "updated_by_employee",
    ).prefetch_related(
        "lines__workshop_employee",
        "lines__scheme_line",
        "lines__work_item__operation",
    )


def work_report_cutting_lengths(reports):
    from apps.workshop_config.constants import METAL_WORKSHOP_NAME
    from .services import wage_scheme_line_cutting_lengths

    schemes = {}
    lines_by_scheme = defaultdict(list)
    for report in reports:
        if report.workshop.name != METAL_WORKSHOP_NAME:
            continue
        schemes[report.scheme_id] = report.scheme
        lines_by_scheme[report.scheme_id].extend(line.scheme_line for line in report.lines.all())
    return {
        scheme_id: wage_scheme_line_cutting_lengths(scheme, lines_by_scheme[scheme_id])
        for scheme_id, scheme in schemes.items()
    }


def work_report_cumulative_quantities(reports):
    return {
        (row["report__schedule_product_id"], row["report__workshop_id"], row["work_item_id"]): row["quantity"]
        for row in WorkReportLine.objects.filter(report__in=reports).order_by().values(
            "report__schedule_product_id", "report__workshop_id", "work_item_id",
        ).annotate(quantity=Sum("quantity"))
    }


def search_wage_schemes(queryset, keyword):
    if not keyword:
        return queryset
    return queryset.filter(
        Q(scheme_number__icontains=keyword)
        | Q(product_line__production_task__task_number__icontains=keyword)
        | Q(product_line__production_task__order_number__icontains=keyword)
        | Q(product_name_snapshot__icontains=keyword)
    )
