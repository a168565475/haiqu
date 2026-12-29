from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404

from apps.access_control.module_policy import has_permission
from apps.access_control.role_policy import filter_task_scope
from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired, etag_for_instance, require_matching_etag
from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.organizations.selectors import active_role_employees
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
from apps.workshop_config.selectors import active_employees
from .employee_assignment_selectors import _operation_data, assignment_products, product_fields
from .models import EmployeeWorkAssignment, PendingWorkReport, WageScheme
from .pending_relations import pending_schema_ready
from .selectors import allowed_workshop_ids
from .services import OverQuota, create_work_report, payload_hash


VIEW = "workshop_reporting.view_workreport"
ADD = "workshop_reporting.add_workreport"
ADJUSTMENT_MIGRATION = "0026_pending_quantity_adjustment"
PUNCH_REPORT_EXEMPT_ROLES = ("FACTORY_MANAGER", "METAL_DIRECTOR", "SEWING_DIRECTOR", "ASSEMBLY_DIRECTOR")


def personal_assignments(employee, work_date, *, visible_plans=None):
    """本人派工是数据范围；员工不需要主管的全车间计划查询权限。"""
    reporting_employees = active_employees(Employee.objects.filter(pk=employee.pk)).exclude(
        pk__in=active_role_employees(*PUNCH_REPORT_EXEMPT_ROLES).values("pk"),
    )
    assignments = list(EmployeeWorkAssignment.objects.filter(
        employee_id__in=reporting_employees.values("pk"),
        work_item__workshop_id=F("employee__workshop_id"),
    ).select_related("work_item__operation").order_by("created_at", "pk"))
    if not assignments:
        return []
    product_ids = {row.schedule_product_id for row in assignments}
    links = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id__in=product_ids, removed_at__isnull=True, craft_type_snapshot="INTERNAL",
        craft__workshop_id=employee.workshop_id,
    )
    if visible_plans is not None:
        scope = Q(pk__in=[])
        for category, plans in visible_plans.items():
            scope |= Q(plan_category=category, schedule_product_id__in=plans.values("pk"))
        links = links.filter(scope)
    categories = {
        (product_id, craft_id): category
        for product_id, craft_id, category in links.values_list("schedule_product_id", "craft_id", "plan_category")
    }
    groups = defaultdict(list)
    for row in assignments:
        category = categories.get((row.schedule_product_id, row.work_item.craft_id))
        if category:
            groups[category].append(row)
    fields = ("task_number", "product_name", "product_base_name", "operation_name", "display_name", "unit",
              "required_quantity", "scheme_line_id", "scheme_revision")
    if visible_plans is not None:
        fields += ("product_color",)
    products = assignment_products(ProductionScheduleProduct.objects.filter(pk__in={pk for pk, _ in categories})).in_bulk()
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
                               **{key: detail[key] for key in fields}})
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
            "employee_id": str(row.employee_id), "work_date": row.work_date.isoformat(),
            "task_number": row.task_number, "product_name": row.product_name, **product_fields(row.schedule_product),
            "operation_name": row.operation_name, "display_name": row.display_name, "unit": row.unit,
            "quantity": row.quantity, "reported_quantity": row.reported_quantity,
            "adjusted_by_name": row.adjusted_by.display_name if row.adjusted_by_id else None, "production_line": row.production_line, "workshop_name": workshop.name,
            "status": "CONFIRMED" if row.confirmed_at else "PENDING", "report_id": str(row.report_id) if row.report_id else None,
            "report_number": row.report.report_number if row.report_id else None,
            "can_confirm": not row.confirmed_at and (authorized is None or workshop.pk in authorized)}


TASK_ID = "schedule_product__schedule__production_task_id"
TASK_NUMBER = "schedule_product__schedule__production_task__task_number"


def pending_details(rows):
    return rows.annotate(task_id=F(TASK_ID), current_task_number=F(TASK_NUMBER)).select_related(
        "employee", "adjusted_by", "scheme_line__scheme__workshop", "report", "schedule_product__product_line",
    ).order_by("product_name", "schedule_product_id", "scheme_line__scheme__workshop__name",
               "display_name", "operation_name", "employee__display_name", "pk")


def group_etag(rows):
    # 签名只包含决定本次核实的内容，主管改过数就变；已成功但回包丢失时可用同一快照重试。
    source = sorted((r.pk, r.work_date, r.employee_id, r.schedule_product_id, r.scheme_line_id,
                     r.scheme_revision, r.production_line, r.quantity) for r in rows)
    return f'"{payload_hash(source)}"'


def group_payload(rows, authorized):
    first = rows[0]
    details = [pending_payload(row, authorized) for row in rows]
    reports = {row.report_id: row.report.report_number for row in rows if row.report_id}
    return {"task_id": str(first.task_id), "task_number": first.current_task_number,
            "work_date": first.work_date.isoformat(), "etag": group_etag(rows),
            "status": "CONFIRMED" if first.confirmed_at else "PENDING",
            "can_confirm": all(item["can_confirm"] for item in details),
            "row_count": len(rows), "employee_count": len({row.employee_id for row in rows}),
            "reports": [{"id": str(pk), "report_number": number} for pk, number in sorted(reports.items(), key=lambda pair: pair[1])],
            "rows": details}


def group_page_payload(rows, task_keys, authorized):
    grouped = defaultdict(list)
    for row in pending_details(rows.filter(**{TASK_ID + "__in": [key[1] for key in task_keys]})):
        grouped[row.task_id].append(row)
    return [group_payload(grouped[pk], authorized) for _, pk in task_keys if pk in grouped]


def submit_group(request, rows, confirm_plan_completion, *, preview=False):
    from .task_wages import task_report_requirements

    buckets = defaultdict(list)
    leaders = {}
    for row in rows:
        if row.quantity:
            scheme = row.scheme_line.scheme
            key = (row.schedule_product_id, scheme.pk, row.scheme_revision)
            line_id = row.scheme_line_id
            if scheme.task_group_id:
                if scheme.revision != row.scheme_revision:
                    raise Conflict("这道工序的工价已变化，请重新核对待报工。")
                if scheme.task_group_id not in leaders:
                    leader = WageScheme.objects.get(pk=scheme.task_group_id)
                    _, aliases = task_report_requirements(leader, row.work_date)
                    leaders[scheme.task_group_id] = leader, aliases
                leader, aliases = leaders[scheme.task_group_id]
                if line_id not in aliases:
                    raise Conflict("这道待报工的工序已变化，请重新核对。")
                line_id = aliases[line_id].pk
                key = (leader.schedule_product_id, leader.pk, leader.revision)
            buckets[key].append((row, line_id))
    for (product_id, scheme_id, revision), entries in sorted(buckets.items()):
        members = [row for row, _ in entries]
        quantities = defaultdict(int)
        for row, line_id in entries:
            quantities[line_id, row.employee_id, row.production_line] += row.quantity
        data = {"client_request_id": min(row.pk for row in members), "production_date": members[0].work_date,
                "schedule_product_id": product_id, "scheme_id": scheme_id, "scheme_revision": revision,
                "confirm_plan_completion": confirm_plan_completion,
                "lines": [{"scheme_line_id": line, "workshop_employee_id": employee, "production_line": production_line,
                           "quantity": Decimal(quantity)} for (line, employee, production_line), quantity in quantities.items()]}
        report = create_work_report(data=data, actor=request.employee, request=request, preview=preview)
        for row in members:
            row.report = report
    if preview:
        return
    confirmed_at = timezone.now()
    for row in rows:
        row.confirmed_at = row.updated_at = confirmed_at
        row.confirmed_by = request.employee
        write_audit_log(object_type="PUNCH_WORK_REPORT", object_id=row.pk, action="CONFIRMED",
                        actor_employee=request.employee, request=request,
                        after_data={"quantity": row.quantity, "report_id": str(row.report_id) if row.report_id else None})
    PendingWorkReport.objects.bulk_update(rows, ["report", "confirmed_at", "confirmed_by", "updated_at"])


@transaction.atomic
def confirm_punch_group(request, task_id, date, row_ids, confirm_plan_completion, *, legacy=False, preview=False):
    scoped = visible_pending(request).filter(work_date=date, **{TASK_ID: task_id})
    if not pending_schema_ready(migration="0021_pending_group_reports"):
        raise DatabaseMigrationRequired("请先启用按生产任务合并报工所需的数据库迁移。")
    wanted = set(row_ids)
    scoped = scoped.filter(Q(confirmed_at__isnull=True) | Q(pk__in=wanted))
    # 等待另一个主管提交后，另起一条查询才能读到对方刚创建的关联报工单。
    locked_ids = list(scoped.select_for_update(of=("self",)).order_by("pk").values_list("pk", flat=True))
    rows = list(pending_details(scoped.filter(pk__in=locked_ids)))
    selected = [row for row in rows if row.pk in wanted]
    if not selected:
        raise Http404("该日期下没有可核实的任务记录。")
    authorized = confirmable_workshops(request)
    if authorized is not None and any(row.scheme_line.scheme.workshop_id not in authorized for row in selected):
        raise PermissionDenied("当前账号没有在该车间确认报工的权限。")
    header = request.headers.get("If-Match")
    if not header:
        raise PreconditionRequired()
    if len(selected) != len(wanted):
        raise PreconditionFailed()
    if not legacy and header != group_etag(selected):
        raise PreconditionFailed()
    if not all(row.confirmed_at for row in selected):
        if legacy:
            require_matching_etag(request, selected[0])
        if {row.pk for row in rows if not row.confirmed_at} != wanted:
            if legacy:
                raise Conflict("该任务有多条待提交明细，请刷新后按生产任务整单核实。")
            raise PreconditionFailed("该任务的待核明细已有变化，请刷新后确认。")
        submit_group(request, selected, confirm_plan_completion, preview=preview)
    return pending_payload(selected[0], authorized) if legacy else group_payload(selected, authorized)


def over_quota(request, row):
    """这张单这天待核的照现在的数交，这道工序超出剩余可报的话，返回那句提示。和整单提交用同一条规矩，只是试算，不留下东西。"""
    scheme = row.scheme_line.scheme
    same = Q(scheme_line__scheme__task_group_id=scheme.task_group_id) if scheme.task_group_id else Q(
        scheme_line__scheme=scheme, schedule_product_id=row.schedule_product_id)
    rows = visible_pending(request).filter(same, confirmed_at=None, work_date=row.work_date,
                                           **{TASK_ID: row.schedule_product.schedule.production_task_id})
    try:
        with transaction.atomic():
            submit_group(request, list(pending_details(rows)), True, preview=True)
            transaction.set_rollback(True)
    except OverQuota as error:
        return str(error.detail["lines"])
    except (APIException, Http404):
        pass  # 别的原因交不了（例如工价变了），改数不拦，提交时照样会说
    return ""


@transaction.atomic
def adjust_punch_quantity(request, pk, quantity):
    """核实之前改一条的数量。员工原来报的留着；改回原来的数，就当没改过。

    往多了改、超出剩余可报的不让改。往少了改的照改，还超出就说一声：几个人都报多了时，要能一个一个改下来。
    """
    if not pending_schema_ready(migration=ADJUSTMENT_MIGRATION):
        raise DatabaseMigrationRequired("请先启用核实前改数所需的数据库迁移。")
    row = get_object_or_404(visible_pending(request).select_for_update(of=("self",)), pk=pk)
    authorized = confirmable_workshops(request)
    if authorized is not None and row.scheme_line.scheme.workshop_id not in authorized:
        raise PermissionDenied("当前账号没有在该车间核实报工的权限。")
    if row.confirmed_at:
        raise Conflict("这条已经核实过了，请到报工记录里用“改报工”改。")
    require_matching_etag(request, row)
    notice = ""
    if quantity != row.quantity:
        more = quantity > row.quantity
        before = {"quantity": row.quantity}
        original = row.quantity if row.reported_quantity is None else row.reported_quantity
        changed = quantity != original
        row.quantity = quantity
        row.reported_quantity = original if changed else None
        row.adjusted_by = request.employee if changed else None
        row.adjusted_at = timezone.now() if changed else None
        row.save(update_fields=["quantity", "reported_quantity", "adjusted_by", "adjusted_at", "updated_at"])
        notice = over_quota(request, row)
        if notice and more:
            raise OverQuota({"quantity": notice})
        write_audit_log(object_type="PUNCH_WORK_REPORT", object_id=row.pk, action="ADJUSTED", actor_employee=request.employee,
                        request=request, before_data=before, after_data={"quantity": quantity, "reported_quantity": original})
    return {**pending_payload(row, authorized), "notice": notice}


def confirm_punch_row(request, pk, confirm_plan_completion, *, preview=False):
    row = get_object_or_404(visible_pending(request).annotate(task_id=F(TASK_ID)), pk=pk)
    return confirm_punch_group(request, row.task_id, row.work_date, [pk], confirm_plan_completion, legacy=True, preview=preview)
