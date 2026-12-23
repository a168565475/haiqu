from collections import defaultdict
from hashlib import sha256

from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.access_control.module_policy import has_permission
from apps.core.api.exceptions import DatabaseMigrationRequired
from apps.core.audit import write_audit_log
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.production_scheduling.selectors import schedule_items_for_category, schedule_plan_categories
from apps.workshop_config.selectors import locked_active_employees, roster_employees
from .models import EmployeeWorkAssignment
from .selectors import allowed_workshop_ids


VIEW_PERMISSION = "workshop_reporting.view_workreport"
MANAGE_PERMISSION = "workshop_reporting.add_workreport"


def assignment_access_denial(request, category, *, manage=False):
    if not has_permission(request, VIEW_PERMISSION) or (manage and not has_permission(request, MANAGE_PERMISSION)):
        return "当前岗位没有对应的车间派工权限。"
    if not (has_permission(request, "production_scheduling.view_productionschedule") or
            has_permission(request, "production_scheduling.view_all_productionschedule")):
        return "当前岗位没有查看作业计划的权限。"
    if category not in schedule_plan_categories(request):
        return "当前岗位不能查看该类别的作业计划。"
    return ""


def assignment_storage_ready():
    return MigrationRecorder(connection).migration_qs.filter(
        app="workshop_reporting", name="0019_employee_work_assignment",
    ).exists()


def require_assignment_access(request, category, *, manage=False):
    denied = assignment_access_denial(request, category, manage=manage)
    if denied:
        raise PermissionDenied(denied)
    if not assignment_storage_ready():
        raise DatabaseMigrationRequired("请先完成员工派工数据库迁移，再查看或调整派工。")


def assignment_etag(employee_id, category, rows):
    versions = sorted(f"{row.pk}:{row.updated_at.isoformat()}" for row in rows)
    digest = sha256("|".join([str(employee_id), category, *versions]).encode()).hexdigest()
    return f'"{digest}"'


def _pair(row):
    return row["schedule_product_id"], row["work_item_id"]


def report_assignment_rosters(request, schedule_product_id, work_item_ids, workshop_id, category):
    if assignment_access_denial(request, category, manage=True) or not assignment_storage_ready():
        return None
    for permission in (VIEW_PERMISSION, MANAGE_PERMISSION):
        ids = allowed_workshop_ids(request, for_work_reports=True, permission=permission)
        if ids is not None and workshop_id not in ids:
            return None
    if not schedule_items_for_category(request, category, workshop_id=workshop_id).filter(pk=schedule_product_id).exists():
        return None
    active = roster_employees(Employee.objects.filter(workshop_id=workshop_id))
    rows = EmployeeWorkAssignment.objects.filter(
        schedule_product_id=schedule_product_id, work_item_id__in=work_item_ids, employee__in=active,
    ).order_by("production_line", "employee__display_name", "employee_id")
    rosters = defaultdict(list)
    for work_item, employee, line in rows.values_list("work_item_id", "employee_id", "production_line"):
        rosters[work_item].append({"workshop_employee_id": str(employee), "production_line": line})
    return rosters


def sync_report_assignments(request, schedule_product, scheme, changes, *, production_date):
    from .employee_assignment_selectors import assignment_choices

    category = scheme.scope_craft.plan_category
    require_assignment_access(request, category, manage=True)
    if scheme.task_group_id:
        from .task_wages import task_report_requirements
        _, lines = task_report_requirements(scheme, production_date)
        sources = {pk: (line.scheme.schedule_product_id, line.work_item_id) for pk, line in lines.items()}
    else:
        sources = {pk: (schedule_product.pk, work_item) for pk, work_item in scheme.lines.values_list("pk", "work_item_id")}
    members = {member["workshop_employee_id"] for change in changes for member in
               (*change["previous"], *change["selected"])}
    employees = {employee.pk: employee for employee in locked_active_employees(
        Employee.objects.filter(workshop_id=scheme.workshop_id, pk__in=members)
    )}
    if employees.keys() != members:
        raise ValidationError({"assignment_changes": "名单含其他车间或已失效的员工，请刷新。"})
    if not employees:
        return
    choices = assignment_choices(request, category=category, employee=next(iter(employees.values())),
                                 permission=MANAGE_PERMISSION, schedule_product_ids={product_id for product_id, _ in sources.values()})
    for change in changes:
        key = sources.get(change["scheme_line_id"])
        if key is None or choices.get(key, True):
            raise ValidationError({"assignment_changes": "只能调整本车间当前可派工的工序。"})
        product_id, work_item = key
        selected = {m["workshop_employee_id"]: m["production_line"] for m in change["selected"]}
        if any((line is not None) != (category == "ASSEMBLY") for line in selected.values()):
            raise ValidationError({"assignment_changes": "装配须指定生产线，其他车间不填生产线。"})
        rows = EmployeeWorkAssignment.objects.filter(schedule_product_id=product_id, work_item_id=work_item,
            employee__in=roster_employees(Employee.objects.filter(workshop_id=scheme.workshop_id)))
        previous = {m["workshop_employee_id"]: m["production_line"] for m in change["previous"]}
        if dict(rows.values_list("employee_id", "production_line")) != previous:
            raise PreconditionFailed("工序派工名单已变化，请刷新后重新选择。")
        rows.filter(employee_id__in=previous.keys() - selected.keys()).delete()
        for employee, line in selected.items():
            if employee not in previous or previous[employee] != line:
                EmployeeWorkAssignment.objects.update_or_create(
                    schedule_product_id=product_id, work_item_id=work_item, employee_id=employee,
                    defaults={"production_line": line})
        write_audit_log(object_type="EMPLOYEE_WORK_ASSIGNMENT", object_id=product_id,
                        action="UPDATED", actor_employee=request.employee, request=request,
                        after_data={"work_item_id": str(work_item), "employees": change["selected"]})


@transaction.atomic
def adjust_employee_assignments(request, *, category, changes, preview=False):
    from .employee_assignment_selectors import assignment_choices, assignments_for_category

    match = request.headers.get("If-Match")
    if not match:
        raise PreconditionRequired()
    if {tag.strip() for tag in match.split(",")} != {change["etag"] for change in changes}:
        raise PreconditionFailed()
    product_ids = {item["schedule_product_id"] for change in changes for item in (*change["add"], *change["remove"])}
    # 正式报工先锁排产产品后锁员工；派工同序，完工状态在取得锁后核对。
    visible_ids = schedule_items_for_category(request, category).filter(pk__in=product_ids).values("pk")
    list(ProductionScheduleProduct.objects.filter(pk__in=visible_ids).order_by("pk")
         .select_for_update(of=("self",)).values_list("pk", flat=True))
    employee_ids = [change["employee_id"] for change in changes]
    allowed = Employee.objects.filter(pk__in=employee_ids, workshop__name=PLAN_WORKSHOP_NAMES[category])
    for permission in (VIEW_PERMISSION, MANAGE_PERMISSION):
        ids = allowed_workshop_ids(request, for_work_reports=True, permission=permission)
        if ids is not None:
            allowed = allowed.filter(workshop_id__in=ids)
    employees = {employee.pk: employee for employee in locked_active_employees(allowed)}
    if len(employees) != len(changes):
        raise PermissionDenied("只能调整已授权车间的有效员工。")

    choices = assignment_choices(request, category=category, employee=employees[employee_ids[0]],
                                 permission=MANAGE_PERMISSION, schedule_product_ids=product_ids)
    by_employee = defaultdict(dict)
    for row in assignments_for_category(category).filter(employee_id__in=employee_ids):
        by_employee[row.employee_id][row.schedule_product_id, row.work_item_id] = row
    for change in changes:
        employee = employees[change["employee_id"]]
        existing = by_employee[employee.pk]
        if change["etag"] != assignment_etag(employee.pk, category, existing.values()):
            raise PreconditionFailed()
        edits = [*change["add"], *change["remove"]]
        if any(choices.get(_pair(item), True) for item in edits):
            raise ValidationError({"changes": "含已完成、不可用或不属于本车间当前可派工计划的工序，请刷新。"})
        if any(_pair(item) not in existing for item in change["remove"]):
            raise ValidationError({"remove": "所选员工未分配该工序。"})
        if preview:
            continue
        for item in change["remove"]:
            existing[_pair(item)].delete()
        for item in change["add"]:
            row = existing.get(_pair(item))
            line = item.get("production_line")
            if row is None:
                EmployeeWorkAssignment.objects.create(employee=employee, **item)
            elif row.production_line != line:
                row.production_line = line
                row.save(update_fields=["production_line", "updated_at"])
        write_audit_log(object_type="EMPLOYEE_WORK_ASSIGNMENT", object_id=employee.pk, action="UPDATED",
                        actor_employee=request.employee, request=request,
                        after_data={"category": category, "add": change["add"], "remove": change["remove"]})
