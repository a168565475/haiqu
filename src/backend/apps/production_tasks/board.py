"""生产看板只读汇总：任务、报工、外发质检各按来源权限取数，算法沿用生产工作台。"""
from datetime import timedelta

from django.db.models import Case, Count, F, Max, Prefetch, Q, Sum, When
from django.db.models.functions import Coalesce, TruncDate

from apps.access_control import module_policy
from apps.outsourcing.quality_models import OutsourcingQualityLine
from apps.outsourcing.quality_schema import quality_schema_ready
from apps.outsourcing.quality_services import QUALITY_CONFIRM, QUALITY_VIEW, quality_receipts_for_read
from apps.workshop_reporting.models import WorkReportLine, WorkshopPlanExecution
from apps.workshop_reporting.selectors import accessible_work_reports

from .dashboard import REPORT_PERMISSION, TASK_STATUSES, section, tasks_with_stages
from .models import ProductionTaskProduct
from .selectors import accessible_production_tasks


ORDER_LIMIT = 120
RECENT_LIMIT = 20
RANKING_LIMIT = 20
REASON_LIMIT = 12
# 工序、看板名称、进度来源、排产上的计划日期
STAGES = (
    ("METAL", "金工", "metal", "metal_return_date"),
    ("CUTTING", "裁剪", "cutting", "sewing_return_date"),
    ("SEWING", "车缝", "sewing", "sewing_return_date"),
    ("ASSEMBLY", "装配", "assembly_report", "finished_inbound_date"),
)


def number(value):
    """数量按图表能直接用的数字返回，整数不带小数点。"""
    return None if value is None else int(value) if value == int(value) else float(value)


def period_starts(today):
    return today.replace(day=1), today - timedelta(days=today.weekday())


def stage_state(progress, completed):
    if completed or (progress["percent"] or 0) >= 100:
        return "DONE"
    if progress["percent"] is None:
        return "UNKNOWN"
    return "WORKING" if progress["percent"] else "WAITING"


def order_stages(plans, progress, completed_crafts, sewing, today):
    """没排的工序和已全部外发的车缝不出现；全部款式都在车间确认完成的，按完成显示。"""
    rows = []
    for category, label, key, date_field in STAGES:
        members = [(plan, link.craft_id) for plan in plans for link in plan.dashboard_crafts
                   if link.plan_category == category and (category != "SEWING" or sewing.get(plan.pk) != {})]
        if not members:
            continue
        pending = [plan for plan, craft_id in members if (plan.pk, craft_id) not in completed_crafts]
        state = stage_state(progress[key], not pending)
        dates = [getattr(plan, date_field) for plan in pending if getattr(plan, date_field)]
        due = min(dates) if dates and state != "DONE" else None
        rows.append({
            "key": category, "label": label, "state": state, "percent": progress[key]["percent"],
            "note": "车间已确认完成" if not pending else progress[key]["label"],
            "due_date": due, "overdue": due is not None and due < today,
        })
    if rows:
        rows.append({
            "key": "RECEIPT", "label": "入库", "state": stage_state(progress["assembly"], False),
            "percent": progress["assembly"]["percent"], "note": progress["assembly"]["label"],
            "due_date": None, "overdue": False,
        })
    return rows


def order_row(task, plans, stages, today):
    products = list(task.products.all())
    first = products[0] if products else None
    units = {product.unit_name for product in products}
    return {
        "id": str(task.pk), "task_number": task.task_number,
        "product": first.product_name_snapshot if first else "", "product_count": len(products),
        "product_number": first.product_number_snapshot if first else "",
        "specification": first.specification_snapshot if first else "",
        "quantity": number(sum(product.quantity for product in products)) if len(units) == 1 else None,
        "unit": next(iter(units)) if len(units) == 1 else "",
        "priority": task.production_priority, "priority_display": task.get_production_priority_display(),
        "status": task.status, "status_display": task.get_status_display(), "delivery_date": task.delivery_date,
        "days_to_due": (task.delivery_date - today).days if task.delivery_date else None,
        "scheduled": bool(plans), "stages": stages,
    }


def orders_section(request, today, permissions):
    tasks = accessible_production_tasks(request).filter(archived_at__isnull=True, status__in=TASK_STATUSES)
    unfinished = ~Q(status="COMPLETED")
    counts = tasks.aggregate(
        waiting=Count("pk", filter=Q(status__in=["PENDING_VALIDATION", "READY"]), distinct=True),
        working=Count("pk", filter=Q(status="IN_PRODUCTION"), distinct=True),
        paused=Count("pk", filter=Q(status="PAUSED"), distinct=True),
        completed_today=Count("pk", filter=Q(status="COMPLETED", completed_at__date=today), distinct=True),
        due_soon=Count("pk", filter=unfinished & Q(delivery_date__gte=today, delivery_date__lt=today + timedelta(days=7)), distinct=True),
        overdue=Count("pk", filter=unfinished & Q(delivery_date__lt=today), distinct=True),
    )
    open_tasks = tasks.filter(unfinished)
    total = open_tasks.order_by().values("pk").distinct().count()
    selected = list(open_tasks.prefetch_related(
        Prefetch("products", queryset=ProductionTaskProduct.objects.select_related("unit").order_by("line_number", "pk")),
    ).order_by("delivery_date", "task_number", "pk").distinct()[:ORDER_LIMIT])
    plans_by_task, progress, sewing = tasks_with_stages(request, selected, permissions, today)
    completed_crafts = set(WorkshopPlanExecution.objects.filter(
        schedule_product_id__in=[plan.pk for plans in plans_by_task.values() for plan in plans], status="COMPLETED",
    ).values_list("schedule_product_id", "craft_id"))
    items = [order_row(task, plans_by_task[task.pk], order_stages(
        plans_by_task[task.pk], progress[task.pk], completed_crafts, sewing, today), today) for task in selected]
    return section({"counts": counts, "items": items, "total": total, "schedules_readable": permissions["schedules"]},
                   empty=not total)


def reports_section(request, today):
    month, week = period_starts(today)
    yesterday = today - timedelta(days=1)
    visible = WorkReportLine.objects.filter(
        report__in=accessible_work_reports(request, permission=REPORT_PERMISSION), report__production_date__lte=today,
    ).order_by()
    day = F("report__production_date")
    daily = {row["day"]: number(row["quantity"]) for row in visible.filter(
        report__production_date__gte=min(month, yesterday),
    ).values(day=day).annotate(quantity=Sum("quantity"))}
    # 按员工归并，改过名的人不拆成两行；没有关联员工的旧记录才按当时的姓名区分。
    employees = visible.filter(report__production_date__gte=min(month, week)).annotate(
        employee=Coalesce("workshop_employee_id", "legacy_employee_id"),
        unlinked_name=Case(When(employee__isnull=True, then=F("employee_name_snapshot")), default=None),
    ).values("employee", "unlinked_name").annotate(
        name=Max("employee_name_snapshot"),
        today=Sum("quantity", filter=Q(report__production_date=today)),
        week=Sum("quantity", filter=Q(report__production_date__gte=week)),
        month=Sum("quantity", filter=Q(report__production_date__gte=month)),
    ).order_by(F("month").desc(nulls_last=True), "name", "employee")[:RANKING_LIMIT]
    recent = visible.filter(report__production_date=today).select_related("report").order_by(
        "-report__created_at", "report_id", "line_number")[:RECENT_LIMIT]
    latest_date = visible.aggregate(latest=Max("report__production_date"))["latest"]
    return section({
        "today": daily.get(today, 0), "yesterday": daily.get(yesterday, 0), "latest_date": latest_date,
        "daily": [{"date": date, "quantity": daily.get(date, 0)} for date in days(month, today)],
        "employees": [{"id": str(row["employee"] or row["name"]), "name": row["name"],
                       **{key: number(row[key] or 0) for key in ("today", "week", "month")}} for row in employees],
        "recent": [{
            "id": str(line.pk), "reported_at": line.report.created_at, "worker": line.employee_name_snapshot,
            "process": line.operation_name_snapshot or line.display_name_snapshot,
            "product": line.report.product_name_snapshot, "task_number": line.report.task_number_snapshot,
            "quantity": number(line.quantity), "unit": line.unit_name_snapshot,
        } for line in recent],
    }, empty=latest_date is None)


def days(start, end):
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def can_read_quality(request):
    return quality_schema_ready() and any(
        module_policy.has_permission(request, code) for code in (QUALITY_VIEW, QUALITY_CONFIRM))


def quality_section(request, today):
    """只有外发回货质检会登记不良数；车间报工没有这一项，不能当成零不良。"""
    month, _ = period_starts(today)
    yesterday = today - timedelta(days=1)
    receipts = quality_receipts_for_read(request)
    lines = OutsourcingQualityLine.objects.filter(receipt_id__in=receipts.order_by().values("pk")).order_by()
    checked = lines.filter(receipt__status="CHECKED").annotate(day=TruncDate("receipt__checked_at"))
    daily = {row["day"]: row for row in checked.filter(day__range=(min(month, yesterday), today)).values("day").annotate(
        checked=Sum("received_quantity"), defective=Sum("defective_quantity"))}

    def day_total(date):
        row = daily.get(date) or {"checked": 0, "defective": 0}
        return {"date": date, "checked": number(row["checked"]), "defective": number(row["defective"])}

    reasons = [{"name": row["defect_reason"] or "未写原因", "quantity": number(row["quantity"])}
               for row in checked.filter(day__range=(month, today), defective_quantity__gt=0).values("defect_reason").annotate(
                   quantity=Sum("defective_quantity")).order_by("-quantity", "defect_reason")]
    if len(reasons) > REASON_LIMIT:
        rest = reasons[REASON_LIMIT - 1:]
        reasons = [*reasons[:REASON_LIMIT - 1], {"name": "其他原因", "quantity": sum(row["quantity"] for row in rest)}]
    recent = list(lines.select_related("receipt").order_by("-receipt__receipt_date", "-receipt__created_at", "pk")[:RECENT_LIMIT])
    return section({
        "pending": receipts.filter(status="PENDING").order_by().values("pk").distinct().count(),
        "today": day_total(today), "yesterday": day_total(yesterday),
        "daily": [day_total(date) for date in days(month, today)], "reasons": reasons,
        "recent": [{
            "id": str(line.pk), "date": line.receipt.receipt_date, "factory": line.factory_name,
            "process": line.receipt.craft_name, "part": line.part_name, "unit": line.unit,
            "received": number(line.received_quantity),
            "defective": number(line.defective_quantity) if line.receipt.status == "CHECKED" else None,
        } for line in recent],
    }, empty=not recent)
