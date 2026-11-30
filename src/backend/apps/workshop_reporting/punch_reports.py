from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404

from apps.access_control.module_policy import has_permission
from apps.access_control.role_policy import filter_task_scope
from apps.core.api.concurrency import PreconditionRequired, etag_for_instance, require_matching_etag
from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
from apps.workshop_config.selectors import active_employees
from .employee_assignment_selectors import _operation_data, assignment_products
from .models import EmployeeWorkAssignment, PendingWorkReport
from .pending_relations import pending_schema_ready
from .selectors import allowed_workshop_ids
from .services import create_work_report


VIEW = "workshop_reporting.view_workreport"
ADD = "workshop_reporting.add_workreport"


def personal_assignments(employee, work_date):
    """本人派工是数据范围；员工不需要主管的全车间计划查询权限。"""
    assignments = list(EmployeeWorkAssignment.objects.filter(
        employee_id__in=active_employees(Employee.objects.filter(pk=employee.pk)).values("pk"),
        work_item__workshop_id=F("employee__workshop_id"),
    ).select_related("work_item__operation").order_by("created_at", "pk"))
    if not assignments:
        return []
    product_ids = {row.schedule_product_id for row in assignments}
    links = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id__in=product_ids, removed_at__isnull=True, craft_type_snapshot="INTERNAL",
        craft__workshop_id=employee.workshop_id,
    ).values_list("schedule_product_id", "craft_id", "plan_category")
    categories = {(product_id, craft_id): category for product_id, craft_id, category in links}
    groups = defaultdict(list)
    for row in assignments:
        category = categories.get((row.schedule_product_id, row.work_item.craft_id))
        if category:
            groups[category].append(row)
    products = assignment_products(ProductionScheduleProduct.objects.filter(pk__in=product_ids)).in_bulk()
    result = []
    for category, rows in groups.items():
        relevant = {row.schedule_product_id: products[row.schedule_product_id] for row in rows}
        details, _ = _operation_data(relevant, category=category, workshop_id=employee.workshop_id,
                                     active_ids=set(relevant), selected_ids=set(), assignments=rows, punch_date=work_date)
        for row in rows:
            detail = details[row.schedule_product_id, row.work_item_id]
            if detail["status"] == "IN_PROGRESS":
                result.append({"assignment_id": str(row.pk), "schedule_product_id": str(row.schedule_product_id),
                               "completed_quantity": detail["reported_quantity"], "production_line": row.production_line,
                               **{key: detail[key] for key in ("task_number", "product_name", "product_base_name", "operation_name",
                                  "display_name", "unit", "required_quantity", "scheme_line_id", "scheme_revision")}})
    return sorted(result, key=lambda row: (row["task_number"], row["product_name"], row["display_name"], row["assignment_id"]))


def prepare_punch_rows(employee, work_date, rows):
    """企微写入前校验；返回可随打卡请求保存和重放的快照。"""
    available = personal_assignments(employee, work_date)
    submitted = {str(row["assignment_id"]): row["quantity"] for row in rows}
    if len(submitted) != len(rows) or submitted.keys() != {row["assignment_id"] for row in available}:
        raise Conflict("你的派工已变化，请刷新后逐项填写当前派工数量。")
    for row in available:
        quantity = submitted[row["assignment_id"]]
        remaining = Decimal(row["required_quantity"]) - Decimal(row["completed_quantity"])
        if quantity > remaining:
            raise ValidationError({"report_lines": f"「{row['task_number']} · {row['display_name']}」剩余可报 {remaining:g} {row['unit']}。"})
        row["quantity"] = quantity
    return available


@transaction.atomic
def save_punch_rows(employee, work_date, punch_id, prepared_rows):
    for row in prepared_rows:
        PendingWorkReport.objects.get_or_create(
            punch_id=punch_id, assignment_id=row["assignment_id"], defaults={
                "employee": employee, "work_date": work_date,
                **{key: row[key] for key in ("schedule_product_id", "scheme_line_id", "scheme_revision",
                   "production_line", "task_number", "product_name", "operation_name", "display_name", "unit", "quantity")},
            },
        )


def require_punch_reporting_schema():
    if not pending_schema_ready():
        raise DatabaseMigrationRequired("请先启用下班报工待核实功能所需的数据库迁移。")


def visible_pending(request):
    if not has_permission(request, VIEW):
        raise PermissionDenied("当前账号没有查看车间报工的权限。")
    require_punch_reporting_schema()
    rows = PendingWorkReport.objects.all()
    ids = allowed_workshop_ids(request, permission=VIEW, for_work_reports=True)
    if ids is not None:
        by_task = filter_task_scope(request, rows, VIEW, "schedule_product__schedule__production_task")
        rows = rows.filter(Q(scheme_line__scheme__workshop_id__in=ids) | Q(pk__in=by_task.values("pk")))
    return rows


def confirmable_workshops(request):
    if not has_permission(request, ADD):
        return set()
    ids = allowed_workshop_ids(request, permission=ADD, for_work_reports=True)
    return set(ids) if ids is not None else None


def pending_payload(row, authorized):
    workshop = row.scheme_line.scheme.workshop
    return {"id": str(row.pk), "etag": etag_for_instance(row), "employee_name": row.employee.display_name,
            "work_date": row.work_date.isoformat(), "task_number": row.task_number, "product_name": row.product_name,
            "operation_name": row.operation_name, "display_name": row.display_name, "unit": row.unit,
            "quantity": row.quantity, "production_line": row.production_line, "workshop_name": workshop.name,
            "status": "CONFIRMED" if row.confirmed_at else "PENDING", "report_id": str(row.report_id) if row.report_id else None,
            "can_confirm": not row.confirmed_at and (authorized is None or workshop.pk in authorized)}


@transaction.atomic
def confirm_punch_row(request, pk, confirm_plan_completion):
    row = get_object_or_404(visible_pending(request).select_for_update(of=("self",)).select_related(
        "employee", "scheme_line__scheme__workshop"), pk=pk)
    authorized = confirmable_workshops(request)
    if authorized is not None and row.scheme_line.scheme.workshop_id not in authorized:
        raise PermissionDenied("当前账号没有在该车间确认报工的权限。")
    if not request.headers.get("If-Match"):
        raise PreconditionRequired()
    if row.confirmed_at:
        return pending_payload(row, authorized)
    require_matching_etag(request, row)
    if row.quantity:
        data = {"client_request_id": row.pk, "production_date": row.work_date,
                "schedule_product_id": row.schedule_product_id, "scheme_id": row.scheme_line.scheme_id,
                "scheme_revision": row.scheme_revision, "confirm_plan_completion": confirm_plan_completion,
                "lines": [{"scheme_line_id": row.scheme_line_id, "workshop_employee_id": row.employee_id,
                           "quantity": Decimal(row.quantity), "production_line": row.production_line}]}
        row.report = create_work_report(data=data, actor=request.employee, request=request)
    row.confirmed_at = timezone.now()
    row.confirmed_by = request.employee
    row.save(update_fields=("report", "confirmed_at", "confirmed_by", "updated_at"))
    write_audit_log(object_type="PUNCH_WORK_REPORT", object_id=row.pk, action="CONFIRMED",
                    actor_employee=request.employee, request=request,
                    after_data={"quantity": row.quantity, "report_id": str(row.report_id) if row.report_id else None})
    return pending_payload(row, authorized)
