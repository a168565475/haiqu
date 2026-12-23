from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

from django.db.models import Exists, OuterRef, Q, Subquery, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.organizations.models import Employee
from apps.outsourcing.sewing_assignments import sewing_part_scopes
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft, ScheduleStatus
from apps.production_scheduling.selectors import schedule_items_for_category
from apps.production_tasks.models import ProductionTaskStatus
from apps.sales_orders.presentation import specification_display
from apps.workshop_config.models import PlanCategory, Workshop
from apps.workshop_config.selectors import roster_employees

from .employee_assignment_services import MANAGE_PERMISSION, VIEW_PERMISSION, assignment_etag
from .models import (
    EmployeeWorkAssignment, WageSchemeLine, WageSchemeStatus, WorkReportLine, WorkshopPlanExecution, WorkshopPlanStatus,
)
from .selectors import allowed_workshop_ids
from .services import active_report_requirements


OPEN_TASKS = (ProductionTaskStatus.READY, ProductionTaskStatus.IN_PRODUCTION)


def _has_workshop(request, workshop_id, permission):
    if not has_permission(request, permission):
        return False
    allowed = allowed_workshop_ids(request, permission=permission, for_work_reports=True)
    return allowed is None or workshop_id in set(allowed)


def _products(request, category, workshop_id, *, history=False):
    plans = schedule_items_for_category(request, category, include_history=history, workshop_id=workshop_id)
    return assignment_products(plans)


def assignment_products(plans):
    same_variant = ProductionScheduleProduct.objects.filter(
        schedule_id=OuterRef("schedule_id"), removed_at__isnull=True,
        product_line__product_name_snapshot=OuterRef("product_line__product_name_snapshot"),
        product_line__specification_snapshot=OuterRef("product_line__specification_snapshot"),
        product_line__color_name_snapshot=OuterRef("product_line__color_name_snapshot"),
    ).exclude(pk=OuterRef("pk"))
    return plans.prefetch_related(None).select_related(None).select_related(
        "product_line", "schedule__production_task"
    ).annotate(same_variant=Exists(same_variant))


def assignments_for_category(category):
    original_craft = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id=OuterRef("schedule_product_id"), craft_id=OuterRef("work_item__craft_id"),
        craft_type_snapshot="INTERNAL",
    ).order_by("-created_at", "-pk")
    return EmployeeWorkAssignment.objects.alias(
        plan_category=Subquery(original_craft.values("plan_category")[:1]),
    ).filter(plan_category=category)


def product_fields(product):
    snapshot, source = product.product_snapshot, product.product_line
    name = snapshot.get("product_name", source.product_name_snapshot)
    color = snapshot.get("color_name", source.color_name_snapshot)
    spec = specification_display(SimpleNamespace(
        specification_snapshot=snapshot.get("specification", source.specification_snapshot), color_snapshot=color,
        material_snapshot=snapshot.get("material", source.material_snapshot),
    ))
    return {"product_base_name": name, "product_specification": spec, "product_color": color}


def _product_data(product):
    fields = product_fields(product)
    data = {
        "schedule_product_id": str(product.pk), "task_number": product.schedule.production_task.task_number,
        "product_name": " · ".join(part for part in fields.values() if part), **fields,
        "order_quantity": str(product.source_quantity_snapshot), "order_unit": product.unit_name_snapshot,
    }
    if product.same_variant:
        data["product_name"] += f"（第{product.line_number}行）"
        data["product_line_number"] = product.line_number
    return data


def _status(product, *, active_product, active_line, required, total, plan_complete):
    task = product.schedule.production_task
    if product.schedule.record_status == ScheduleStatus.VOID or product.removed_at is not None:
        return "UNAVAILABLE", "排产已作废" if product.schedule.record_status == ScheduleStatus.VOID else "产品已移除"
    if task.status == ProductionTaskStatus.COMPLETED:
        return "COMPLETED", "订单已完成"
    if task.status not in OPEN_TASKS or task.archived_at is not None:
        return "UNAVAILABLE", "订单已归档" if task.archived_at else task.get_status_display()
    if not active_product:
        return "UNAVAILABLE", "该作业已停止"
    if required is not None and required > 0 and total >= required:
        return "COMPLETED", "工序已完成"
    if plan_complete:
        return "COMPLETED", "计划已完成"
    if not active_line or required is None or required <= 0:
        return "UNAVAILABLE", "当前工序不可派工"
    return "IN_PROGRESS", "进行中"


def _operation_data(products, *, category, workshop_id, active_ids, selected_ids, assignments, punch_date=None):
    """只取已有安排及用户点开的计划；产量按排产产品和工作项隔离。"""
    if not products:
        return {}, {}
    today = punch_date or timezone.localdate()
    bindings = {(row.schedule_product_id, row.work_item_id): row.work_item for row in assignments}
    selected_lines = {products[pk].product_line_id for pk in selected_ids if pk in products}
    links = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id__in=products, craft__workshop_id=workshop_id, craft_type_snapshot="INTERNAL",
        plan_category=category, removed_at__isnull=True,
    ).values_list("schedule_product_id", "craft_id")
    crafts = defaultdict(set)
    for product_id, craft_id in links:
        crafts[product_id].add(craft_id)
    prices = WageSchemeLine.objects.filter(
        scheme__product_line_id__in={product.product_line_id for product in products.values()},
        scheme__workshop_id=workshop_id,
        scheme__status__in=[WageSchemeStatus.APPROVED, WageSchemeStatus.SUPERSEDED],
        scheme__effective_from__lte=today,
    ).filter(Q(work_item_id__in={key[1] for key in bindings}) | Q(
        scheme__product_line_id__in=selected_lines, scheme__scope_craft_id__in={c for ids in crafts.values() for c in ids},
    )).select_related(
        "scheme", "work_item"
    ).order_by("scheme__effective_from", "scheme__version", "line_number", "id")
    from .models import task_wage_columns_available
    if task_wage_columns_available():
        prices = prices.select_related("scheme__task_column")
    latest, current = {}, defaultdict(dict)
    for line in prices:
        scheme = line.scheme
        latest[line.work_item_id] = line
        if scheme.status == WageSchemeStatus.APPROVED and (scheme.effective_to is None or scheme.effective_to >= today):
            current[scheme.product_line_id, scheme.scope_craft_id][line.work_item_id] = line

    from .task_wages import available_task_requirements
    task_required = {}
    task_owners = {}
    groups = {line.scheme.task_group_id: line.scheme for lines in current.values() for line in lines.values() if line.scheme.task_group_id}
    for member in groups.values():
        for line, required in available_task_requirements(member, today):
            task_required[line.work_item_id] = required
            task_owners[line.work_item_id] = line.scheme.schedule_product_id
    scopes = sewing_part_scopes(products) if category == PlanCategory.SEWING else {}
    details, employee_quantities, totals = {}, {}, defaultdict(Decimal)
    report_lines = WorkReportLine.objects.filter(
        report__workshop_id=workshop_id,
        work_item_id__in=latest.keys() | {key[1] for key in bindings},
    ).filter(Q(report__schedule_product_id__in=products) | Q(work_item_id__in=task_required)).values("report__schedule_product_id", "work_item_id", "workshop_employee_id").annotate(qty=Sum("quantity"))
    for row in report_lines:
        key = (task_owners.get(row["work_item_id"], row["report__schedule_product_id"]), row["work_item_id"])
        totals[key] += row["qty"]
        employee_quantities[(*key, row["workshop_employee_id"])] = row["qty"]
    completed_plans = set(WorkshopPlanExecution.objects.filter(
        schedule_product_id__in=products, status=WorkshopPlanStatus.COMPLETED,
    ).values_list("schedule_product_id", "craft_id"))
    by_product = defaultdict(dict)
    for (product_id, item_id), item in bindings.items():
        by_product[product_id][item_id] = item
    for product_id, product in products.items():
        product_data = _product_data(product)
        current_lines = {pk: line for craft in crafts[product_id]
                         for pk, line in current[product.product_line_id, craft].items()}
        requirements = {line.work_item_id: required for line, required in
                        active_report_requirements(current_lines.values(), scopes.get(product_id))}
        for pk, line in current_lines.items():
            if line.scheme.task_group_id:
                if pk in task_required:
                    requirements[pk] = task_required[pk]
                else:
                    requirements.pop(pk, None)
        items = by_product[product_id]
        if product_id in selected_ids:
            items.update({pk: current_lines[pk].work_item for pk in requirements})
        for pk, item in items.items():
            line = current_lines.get(pk) or latest.get(pk)
            key = (product_id, pk)
            required = requirements.get(pk, line.required_quantity_snapshot if line else None)
            # 管材工价变更后，原来已完成的计划可能重新开放报工。
            plan_complete = (product_id, item.craft_id) in completed_plans and category != PlanCategory.METAL
            status, display = _status(product, active_product=product_id in active_ids and item.craft_id in crafts[product_id],
                                      active_line=pk in requirements, required=required, total=totals[key],
                                      plan_complete=plan_complete)
            details[key] = {
                **product_data, "workshop_id": str(workshop_id), "work_item_id": str(pk),
                "operation_name": line.operation_name_snapshot if line else item.operation.name,
                "display_name": line.display_name_snapshot if line else item.display_name,
                "unit": (line.unit_name_snapshot if line else "") or "次",
                "required_quantity": str(required) if required is not None else None,
                "reported_quantity": str(totals[key]), "status": status, "status_display": display,
            }
            if line and line.scheme.task_group_id and pk in task_required:
                details[key]["product_name"] = f"{product.schedule.production_task.task_number} · 整单工价"
            if punch_date and status == "IN_PROGRESS":
                details[key].update(scheme_line_id=str(line.pk), scheme_revision=line.scheme.revision)
    return details, employee_quantities


def assignment_choices(request, *, category, employee, permission, schedule_product_ids):
    if employee.workshop.name != PLAN_WORKSHOP_NAMES[category] or not _has_workshop(request, employee.workshop_id, permission):
        return {}
    products = _products(request, category, employee.workshop_id).filter(pk__in=schedule_product_ids).in_bulk()
    keys = set(products)
    operations, _ = _operation_data(products, category=category, workshop_id=employee.workshop_id,
                                    active_ids=keys, selected_ids=keys, assignments=[])
    return {key: operation["status"] != "IN_PROGRESS" for key, operation in operations.items()}


def employee_assignment_overview(request, *, category, search=None, schedule_product_id=None, by_task=False):
    workshop = Workshop.objects.filter(name=PLAN_WORKSHOP_NAMES[category]).first()
    if not workshop or not _has_workshop(request, workshop.pk, VIEW_PERMISSION):
        raise PermissionDenied("当前账号无权查看本车间派工。")
    visible = _products(request, category, workshop.pk)
    if schedule_product_id:
        selected = visible.filter(pk=schedule_product_id)
        if by_task:
            selected = visible.filter(schedule__production_task_id__in=selected.values("schedule__production_task_id"))
        products = selected.in_bulk()
        ids = set(products)
        operations, _ = _operation_data(products, category=category, workshop_id=workshop.pk, active_ids=ids,
                                        selected_ids=ids, assignments=[])
        return {"employees": [], "products": [], "has_more_products": False,
                "operations": [value for value in operations.values() if value["status"] == "IN_PROGRESS"]}
    options = visible.filter(schedule__production_task__status__in=OPEN_TASKS, schedule__production_task__archived_at__isnull=True)
    if search:
        options = options.filter(Q(schedule__production_task__task_number__icontains=search)
                                 | Q(product_line__product_name_snapshot__icontains=search))
    if by_task:
        first_per_task = options.filter(schedule__production_task_id=OuterRef("schedule__production_task_id")).order_by(
            "line_number", "pk").values("pk")[:1]
        options = options.filter(pk=Subquery(first_per_task))
    options = list(options.order_by("-schedule__created_at", "line_number", "pk")[:51])
    data = {"employees": [], "products": [_product_data(product) for product in options[:50]],
            "has_more_products": len(options) > 50, "operations": []}
    if by_task:
        for item in data["products"]:
            item["product_name"] = item["product_base_name"]
    if search is not None:
        return data
    can_manage = _has_workshop(request, workshop.pk, MANAGE_PERMISSION)
    employees = list(roster_employees(Employee.objects.filter(workshop=workshop)).order_by("display_name", "pk"))
    all_rows = list(assignments_for_category(category).filter(
        employee_id__in=[employee.pk for employee in employees],
    ).select_related("work_item__operation").order_by("-created_at", "pk"))
    employee_rows = defaultdict(list)
    for row in all_rows:
        employee_rows[row.employee_id].append(row)
    assigned_ids = {row.schedule_product_id for row in all_rows if row.work_item.workshop_id == workshop.pk}
    products = _products(request, category, workshop.pk, history=True).filter(pk__in=assigned_ids).in_bulk()
    active_ids = set(visible.filter(pk__in=products).values_list("pk", flat=True))
    visible_rows = [row for row in all_rows if row.schedule_product_id in products and row.work_item.workshop_id == workshop.pk]
    operations, quantities = _operation_data(products, category=category, workshop_id=workshop.pk, active_ids=active_ids,
                                             selected_ids=set(), assignments=visible_rows)
    for employee in employees:
        rows = employee_rows[employee.pk]
        assignments = []
        for row in rows:
            key = (row.schedule_product_id, row.work_item_id)
            if key in operations:
                assignments.append({**operations[key], "production_line": row.production_line,
                                    "employee_quantity": str(quantities.get((*key, employee.pk), 0))})
        assignments.sort(key=lambda item: item["status"] != "IN_PROGRESS")
        data["employees"].append({"id": str(employee.pk), "name": employee.display_name,
                              "workshop_id": str(workshop.pk), "workshop_name": workshop.name,
                              "etag": assignment_etag(employee.pk, category, rows), "can_manage": can_manage,
                              "assignments": assignments})
    return data
