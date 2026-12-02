"""Generate the employee side of a dispatch in its isolated workshop practice database."""
from collections import Counter
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone

from apps.core.api.exceptions import Conflict
from apps.organizations.models import Employee
from . import punch_reports
from .models import EmployeeWorkAssignment, PendingWorkReport
from .training_database import resolve_training_actors


@transaction.atomic
def complete_employee_reports(seat):
    if seat["database"] != connection.settings_dict["NAME"]:
        raise Http404
    actors = resolve_training_actors(seat["workshop"])
    workers = Employee.objects.filter(pk__in=[actors[role]["employeeId"] for role in ("worker-a", "worker-b")]).order_by("employee_code")
    assigned = EmployeeWorkAssignment.objects.filter(
        employee__in=workers, schedule_product__schedule__production_task__task_number=seat["taskNumber"],
    ).values_list("pk", "work_item_id")
    items = dict(assigned)
    existing = PendingWorkReport.objects.filter(
        schedule_product__schedule__production_task__task_number=seat["taskNumber"], scheme_line__work_item_id__in=items.values(),
    )
    filled = {str(pk) for pk in existing.filter(assignment_id__in=items).values_list("assignment_id", flat=True)}
    # 已提交的报工已计入 personal_assignments 的完成量；尚待核实的数量也要给原员工留着。
    reserved = Counter()
    for product, item, quantity in existing.filter(confirmed_at__isnull=True).values_list(
        "schedule_product_id", "scheme_line__work_item_id", "quantity",
    ):
        reserved[str(product), item] += quantity

    today = timezone.localdate()
    work_items = {str(pk): item for pk, item in items.items()}
    for worker in workers:
        rows = [row for row in punch_reports.personal_assignments(worker, today)
                if row["assignment_id"] in work_items and row["assignment_id"] not in filled]
        if not rows:
            continue
        quantities = []
        for row in rows:
            key = (row["schedule_product_id"], work_items[row["assignment_id"]])
            remaining = Decimal(row["required_quantity"]) - Decimal(row["completed_quantity"]) - reserved[key]
            quantity = 1 if remaining >= 1 else 0
            quantities.append({"assignment_id": row["assignment_id"], "quantity": quantity})
            reserved[key] += quantity
        prepared = punch_reports.validate_punch_rows(rows, quantities)
        # 同一副本、员工和派工可在刷新或换设备后重试。已有待核及已核实记录均保留。
        punch_id = uuid5(NAMESPACE_URL, f'haiqu-training/{seat["database"]}/employee-report/{worker.pk}')
        punch_reports.save_punch_rows(worker, today, punch_id, prepared)

    reports = PendingWorkReport.objects.filter(assignment_id__in=items)
    if not reports.exists():
        raise Conflict("这张练习任务单还没有可填报的派工，请先给练习员工派工。")
    if not reports.filter(confirmed_at__isnull=True).exists():
        return "练习员工的报工数量已经核实。"
    return "练习员工已按派工填好数量，可在报工记录中核实。"
