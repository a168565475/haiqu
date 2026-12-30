"""车间主管工作台。同一任务、车间工艺按授权范围汇总，车间、报工与入库分别取授权交集。"""

from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Case, CharField, Count, Exists, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, TruncDate
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.access_control.models import RoleGrantResource
from apps.access_control.production_role_templates import DIRECTORS
from apps.access_control.resource_scopes import configured, enforcing, resource_ids
from apps.access_control.sales_policy import access_for
from apps.inventory.api.finished_receipts import record_queryset
from apps.inventory.models import FinishedGoodsReceipt
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.production_scheduling.selectors import accessible_production_schedules
from apps.outsourcing.sewing_assignments import sewing_part_scopes
from apps.workshop_reporting.models import WageScheme, WorkReportLine, WorkshopPlanExecution, task_wage_columns_available
from apps.workshop_reporting.services import active_report_requirements, plan_progress_percent, report_requirements_progress
from apps.workshop_reporting.task_wages import available_task_requirements
from apps.workshop_reporting.selectors import accessible_work_reports, allowed_workshop_ids

from .dashboard import CATEGORY_GROUPS, REPORT_PERMISSION, decimal_string


SCHEDULE_PERMISSION = "production_scheduling.view_productionschedule"
RECEIPT_PERMISSION = "inventory.view_finishedgoodsreceipt"
SCHEME_PERMISSION = "workshop_reporting.view_wagescheme"
DUE_FIELDS = {"METAL": "metal_return_date", "SEWING": "sewing_return_date", "ASSEMBLY": "finished_inbound_date"}
TASK = "schedule_product__schedule__production_task"
OPEN_STAGES = ("working", "planned", "unknown")
UNFINISHED_STAGES = ("working", "planned")
URGENT_LIMIT = 8
REPORT_ORDER = ("-report__production_date", "-report__created_at", "-report_id", "line_number", "id")
REPORT_CONTEXT = "report__product_line__production_task"
RECEIPT_CONTEXT = "production_task_product__production_task"


def director_scopes(request):
    access = access_for(request)
    roles = {role["id"]: role["code"].removesuffix("_DIRECTOR") for role in access["roles"] if role["code"] in DIRECTORS}
    scopes = defaultdict(set)
    if access["is_superuser"] and not roles:
        return dict.fromkeys(("ASSEMBLY", "METAL", "SEWING"))
    if roles and configured():
        resources = RoleGrantResource.objects.filter(
            grant__role_id__in=roles, grant__scope="WORKSHOP", workshop__isnull=False,
            grant__permission__content_type__app_label="production_scheduling", grant__permission__codename="view_productionschedule",
        ).values_list("grant__role_id", "workshop_id")
        for role_id, workshop_id in resources:
            scopes[roles[str(role_id)]].add(str(workshop_id))
    return {key: scopes[key] for key in CATEGORY_GROUPS if key in scopes}


def quantity(target=None, done=None, unit="", reason=""):
    remaining = max(target - done, 0) if target is not None and done is not None else None
    def fmt(value):
        return decimal_string(value) if value is not None else None
    return {"target": fmt(target), "done": fmt(done), "remaining": fmt(remaining), "unit": unit, "reason": reason}


def page_of(rows, params):
    total = len(rows) if isinstance(rows, list) else rows.count()
    page, size = params["page"], params["page_size"]
    start = (page - 1) * size
    return rows[start:start + size], {"page": page, "page_size": size, "total": total, "total_pages": (total + size - 1) // size}


def group_stage(members):
    stages = {row.stage for row in members}
    if len(stages) == 1:
        return stages.pop()
    if "unknown" in stages:
        return "unknown"
    return "working"


def in_category(row, key, today, date=None):
    stage, due = row["stage"], row["due_date"]
    # 过了期限还没开工的同样是超期，只看已报工的会漏掉最该催的计划。
    if key == "today":
        return stage in UNFINISHED_STAGES and due == today
    if key == "late":
        return stage in UNFINISHED_STAGES and due < today
    if key == "day":
        return stage in OPEN_STAGES and due == date
    if key == "week":
        return stage in OPEN_STAGES and today <= due <= today + timedelta(days=6)
    return stage == key


def group_progress(plans, craft, shop, schemes, sewing, totals, last, today):
    # 共用方案的同一工序可能属于多款，但报工只落在代表行。先按方案合并要求，再核对授权范围内的实报数。
    requirements, counted, amounts = [], set(), Counter()
    complete_basis = True
    for plan in plans:
        amounts.update(totals[plan.pk, craft, shop])
        matches = schemes[plan.product_line_id, craft, shop]
        if len(matches) != 1:
            complete_basis = False
            continue
        scheme = matches[0]
        if scheme.task_group_id:
            if scheme.task_group_id in counted:
                continue
            counted.add(scheme.task_group_id)
            lines = available_task_requirements(scheme, today)
        else:
            lines = active_report_requirements(scheme.lines.all(), sewing.get(plan.pk))
        if not lines:
            complete_basis = False
        requirements.extend(lines)
    actual = {line.work_item_id: amounts[line.work_item_id, line.unit_name_snapshot] for line, _ in requirements}
    progress = report_requirements_progress(requirements, actual) if complete_basis else None
    operations, current = [], None
    for line, required in requirements:
        unit = line.unit_name_snapshot
        value = quantity(required, actual[line.work_item_id], unit, "缺少工序要求数量" if required is None else "")
        operations.append({"name": operation_name(line), **value})
        if (last and (line.work_item_id, unit) == (last.work_item_id, last.unit_name_snapshot)) or (not last and len(requirements) == 1):
            current = value
    return progress, bool(counted), operations, current


def late_plan_tasks(request, today):
    """各车间计划里逾期没做完的生产任务：{计划类别: {任务: 最早该哪天做完}}；没有报工查看权限的车间无法判断，不返回。"""
    result = {}
    for workshop in director_scopes(request):
        board = DirectorWorkbench(request, workshop, today)
        if not board.can_report:
            continue
        result.update({category: {} for category in CATEGORY_GROUPS[workshop]})
        for row in board.plans():
            if in_category(row, "late", today):
                late = result[row["category"]]
                late[row["task_id"]] = min(row["due_date"], late.get(row["task_id"], row["due_date"]))
    return result


class DirectorWorkbench:
    def __init__(self, request, workshop, today):
        scopes = director_scopes(request)
        if not scopes or not has_permission(request, SCHEDULE_PERMISSION):
            raise PermissionDenied("当前岗位没有车间主管工作台查看权限。")
        self.workshops = list(scopes)
        self.workshop = workshop or self.workshops[0]
        if self.workshop not in scopes:
            raise PermissionDenied("当前岗位无权查看该车间。")
        self.request = request
        self.today = today
        shop_ids = scopes[self.workshop]
        self.history_links = ProductionScheduleProductCraft.objects.filter(
            craft_type_snapshot="INTERNAL", plan_category__in=CATEGORY_GROUPS[self.workshop],
            schedule_product__schedule__in=accessible_production_schedules(request).order_by().values("pk"),
        )
        if shop_ids is not None:
            self.history_links = self.history_links.filter(craft__workshop_id__in=shop_ids)
        self.links = self.history_links.filter(removed_at__isnull=True, schedule_product__removed_at__isnull=True,
                                              schedule_product__schedule__record_status="ACTIVE")
        report_ids = allowed_workshop_ids(request, for_work_reports=True, permission=REPORT_PERMISSION)
        self.report_shops = None if report_ids is None else {str(pk) for pk in report_ids}
        self.can_report = has_permission(request, REPORT_PERMISSION) and (
            self.report_shops is None or bool(self.report_shops.intersection(shop_ids or self.report_shops)))
        self.can_receipt = self.workshop == "ASSEMBLY" and has_permission(request, RECEIPT_PERMISSION)
        self.receipt_shops = None
        if self.can_receipt and enforcing(request, RECEIPT_PERMISSION):
            self.receipt_shops = resource_ids(request, RECEIPT_PERMISSION, "WORKSHOP")
            if self.receipt_shops is not None:
                self.can_receipt = bool(self.receipt_shops.intersection(shop_ids or self.receipt_shops))
        self.report_lines = WorkReportLine.objects.filter(
            report__in=accessible_work_reports(request, permission=REPORT_PERMISSION).order_by().values("pk"),
            report__production_date__lte=today,
        ) if self.can_report else WorkReportLine.objects.none()
        if self.report_shops is not None:
            self.report_lines = self.report_lines.filter(report__workshop_id__in=self.report_shops)
        # 一张入库单可能通过多条工艺满足来源可见条件。先按主键去重再汇总数量。
        self.receipts = FinishedGoodsReceipt.objects.filter(pk__in=record_queryset(request).order_by().values("pk")).annotate(
            business_date=Coalesce("assembly_source__receipt_date", TruncDate("received_at")),
        ).filter(
            status="CONFIRMED", source_type="PRODUCTION_ORDER", business_date__lte=today,
        ) if self.can_receipt else None

    def _links_with_status(self):
        links = self.links.filter(**{f"{TASK}__archived_at__isnull": True, f"{TASK}__status__in":
                                   ("READY", "IN_PRODUCTION", "COMPLETED", "PENDING_VALIDATION")})
        reported = self.report_lines.filter(report__schedule_product_id=OuterRef("schedule_product_id"),
                                           report__workshop_id=OuterRef("craft__workshop_id"),
                                           report__scheme__scope_craft_id=OuterRef("craft_id"))
        finished = WorkshopPlanExecution.objects.filter(schedule_product_id=OuterRef("schedule_product_id"),
                                                        craft_id=OuterRef("craft_id"), status="COMPLETED")
        complete = Q(**{f"{TASK}__status": "COMPLETED"})
        if self.can_report:
            reported_complete = Q(Exists(finished))
            if self.report_shops is not None:
                reported_complete &= Q(craft__workshop_id__in=self.report_shops)
            complete |= reported_complete
        if self.can_receipt:
            receipts = self.receipts.filter(production_task_product_id=OuterRef("schedule_product__product_line_id"))
            total = receipts.filter(unit_id=OuterRef("schedule_product__product_line__unit_id")).order_by().values(
                "production_task_product_id").annotate(n=Sum("received_quantity")).values("n")
            wrong_unit = receipts.exclude(unit_id=OuterRef("schedule_product__product_line__unit_id"))
            links = links.alias(received_total=Subquery(total))
            all_received = Q(received_total__gte=F("schedule_product__product_line__quantity")) & ~Q(Exists(wrong_unit))
            if self.receipt_shops is not None:
                all_received &= Q(craft__workshop_id__in=self.receipt_shops)
            complete |= all_received
        cases = [When(complete, then=Value("completed"))]
        if self.can_report:
            if self.report_shops is not None:
                cases.append(When(~Q(craft__workshop_id__in=self.report_shops), then=Value("unknown")))
            cases.append(When(Exists(reported), then=Value("working")))
        return links.annotate(
            stage=Case(*cases, default=Value("planned" if self.can_report else "unknown"), output_field=CharField()),
            due_date=F("schedule_product__" + DUE_FIELDS[self.workshop]),
        ).order_by("due_date", f"{TASK}__task_number", "schedule_product__line_number", "craft_name_snapshot", "pk")

    def plans(self, *, detail_id=None):
        links = self._links_with_status()
        if detail_id is not None:
            # 历史报工、成品入库带入的编号可以是同组任意一个有权限的排产行。
            target = links.filter(pk=detail_id).values("schedule_product__schedule_id", "craft_id", "plan_category").first()
            if not target:
                return []
            links = links.filter(**target)
        links = list(links.select_related("craft", "schedule_product__product_line__unit", TASK))
        if not links:
            return []
        sewing = sewing_part_scopes([row.schedule_product_id for row in links if row.plan_category == "SEWING"]) \
            if self.workshop == "SEWING" else {}
        groups = defaultdict(list)
        for row in links:
            if row.plan_category == "SEWING" and sewing.get(row.schedule_product_id) == {}:
                continue
            groups[(row.schedule_product.schedule_id, row.craft_id, row.plan_category)].append(row)

        reports = self.report_lines.filter(report__schedule_product_id__in={row.schedule_product_id for row in links},
                                           report__scheme__scope_craft_id__in={row.craft_id for row in links})
        keys = ("report__schedule_product_id", "report__scheme__scope_craft_id", "report__workshop_id")
        latest = {(row.plan_key, row.craft_key, row.shop_key): row for row in
                  reports.annotate(plan_key=F(keys[0]), craft_key=F(keys[1]), shop_key=F(keys[2]))
                  .select_related("report").order_by(*keys, *REPORT_ORDER).distinct(*keys)}
        totals = defaultdict(dict)
        for plan, craft, shop, item, unit, amount in reports.order_by().values(*keys, "work_item_id", "unit_name_snapshot").annotate(
                n=Sum("quantity")).values_list(*keys, "work_item_id", "unit_name_snapshot", "n"):
            totals[plan, craft, shop][item, unit] = amount

        product_ids = {row.schedule_product.product_line_id for row in links}
        schemes = defaultdict(list)
        if self.can_report:
            # 和作业计划一样，报工权限只用于计算进度，不返回价格。工序明细仍单独按工价权限过滤。
            rows = WageScheme.objects.filter(product_line_id__in=product_ids, scope_craft_id__in={r.craft_id for r in links},
                status="APPROVED", effective_from__lte=self.today).filter(Q(effective_to__gte=self.today) | Q(effective_to__isnull=True))
            if self.report_shops is not None:
                rows = rows.filter(workshop_id__in=self.report_shops)
            if task_wage_columns_available():
                rows = rows.select_related("task_column")
            for scheme in rows.prefetch_related("lines"):
                schemes[scheme.product_line_id, scheme.scope_craft_id, scheme.workshop_id].append(scheme)
        scheme_shops = allowed_workshop_ids(self.request, permission=SCHEME_PERMISSION) if has_permission(self.request, SCHEME_PERMISSION) else []
        receipt_totals = defaultdict(dict)
        if self.can_receipt:
            for prod, unit, amount in self.receipts.filter(production_task_product_id__in=product_ids).order_by().values(
                    "production_task_product_id", "unit_id").annotate(n=Sum("received_quantity")).values_list("production_task_product_id", "unit_id", "n"):
                receipt_totals[prod][unit] = amount

        result = []
        for members in groups.values():
            link = members[0]
            plan = link.schedule_product
            task = plan.schedule.production_task
            craft, shop = link.craft_id, link.craft.workshop_id
            readable = self.can_report and (self.report_shops is None or str(shop) in self.report_shops)
            receipt_readable = self.can_receipt and (self.receipt_shops is None or str(shop) in self.receipt_shops)
            show_operations = readable and (scheme_shops is None or shop in scheme_shops)
            plans = [member.schedule_product for member in members]
            products = [p.product_line for p in plans]
            order = Counter()
            for product in products:
                order[product.unit_name] += product.quantity
            last = max((latest[p.pk, craft, shop] for p in plans if (p.pk, craft, shop) in latest),
                       key=lambda line: (line.report.production_date, line.report.created_at, line.report_id, -line.line_number), default=None)
            stage = group_stage(members)
            progress, operations = None, []
            metric = quantity(reason="暂无可核对的工序数量" if readable else "无本车间报工查看权限")
            if readable:
                progress, shared, operations, current = group_progress(
                    plans, craft, shop, schemes, sewing if link.plan_category == "SEWING" else {}, totals, last, self.today)
                if shared and progress and task.status != "COMPLETED":
                    stage = ("completed" if progress["reported_total"] >= progress["required_total"]
                             else "working" if last else "planned")
                if show_operations and current:
                    metric = current
                elif last:
                    unit = last.unit_name_snapshot
                    metric = quantity(None, sum(totals[p.pk, craft, shop].get((last.work_item_id, unit), 0) for p in plans),
                                      unit, "缺少当前有效的工序要求数量" if show_operations else "无工价明细查看权限")
            if self.workshop == "ASSEMBLY":
                if not receipt_readable:
                    metric = quantity(reason="无成品入库查看权限")
                elif len(order) != 1 or any(receipt_totals[p.pk].keys() - {p.unit_id} for p in products):
                    metric = quantity(reason="入库单位不一致，请按产品查看入库记录")
                else:
                    metric = quantity(sum(order.values()), sum(receipt_totals[p.pk].get(p.unit_id, 0) for p in products), products[0].unit_name)
            due = min(row.due_date for row in members)
            item = {"id": link.pk, "task_id": task.pk, "task_number": task.task_number,
                    "schedule_number": plan.schedule.schedule_number,
                    "product_name": "、".join(dict.fromkeys(p.product_name_snapshot for p in products)),
                    "order_quantities": [{"quantity": decimal_string(value), "unit": unit} for unit, value in order.items()],
                    "progress_percent": plan_progress_percent(progress),
                    "craft_name": link.craft_name_snapshot, "category": link.plan_category, "stage": stage,
                    "due_date": due, "days_remaining": (due - self.today).days,
                    "latest_date": last.report.production_date if last else None,
                    "latest_operation": operation_name(last) if last else "", "quantity": metric}
            if detail_id is not None:
                records = reports.filter(report__schedule_product_id__in=[p.pk for p in plans],
                                         report__scheme__scope_craft_id=craft, report__workshop_id=shop)
                result.append({"job": item, "operations": operations if show_operations and self.workshop != "ASSEMBLY" else [],
                               "reports": [report_record(row, link.pk) for row in records.select_related(REPORT_CONTEXT).order_by(*REPORT_ORDER)] if readable else None,
                               "receipts": [receipt_record(row, link.pk) for row in self.receipts.filter(production_task_product_id__in=[p.pk for p in products])
                                            .select_related("unit", RECEIPT_CONTEXT).order_by("-business_date", "-received_at", "pk")] if receipt_readable else None})
            else:
                result.append(item)
        return result

    def select_items(self, key, date=None):
        if key in ("working", "planned", "completed", "today", "late") and not self.can_report:
            raise PermissionDenied("当前岗位无权查看本车间报工。")
        return [row for row in self.plans() if in_category(row, key, self.today, date)]

    def overview(self):
        plans = self.plans()
        counts = {key: sum(in_category(row, key, self.today) for row in plans) if self.can_report else None
                  for key in ("working", "late", "today", "planned", "completed")}
        days = [self.today + timedelta(days=i) for i in range(7)]
        daily = Counter(row["due_date"] for row in plans if row["stage"] in OPEN_STAGES)
        cards = [row for row in plans if row["stage"] == "working"][:3]
        unfinished = sorted((row for row in plans if row["stage"] in UNFINISHED_STAGES), key=lambda row: row["due_date"])
        late = Counter(row["stage"] for row in unfinished if in_category(row, "late", self.today))
        return {"as_of": self.today, "workshop": self.workshop, "workshops": self.workshops, "counts": counts,
                "upcoming": [{"date": date, "count": daily[date]} for date in days], "jobs": cards,
                "late_stages": {key: late[key] if self.can_report else None for key in UNFINISHED_STAGES},
                "urgent": unfinished[:URGENT_LIMIT]}

    def activity(self, params):
        month = {"month": self.today.month, "quarter": (self.today.month - 1) // 3 * 3 + 1, "year": 1}[params["period"]]
        start = self.today.replace(month=month, day=1)
        assembly = self.workshop == "ASSEMBLY"
        available = self.can_receipt if assembly else self.can_report
        data = {"start_date": start, "end_date": self.today, "available": available, "quantities": [], "records": [],
                "task_count": 0, "record_count": 0, "day_count": 0}
        if not available:
            return {"data": data, "meta": {"page": params["page"], "page_size": params["page_size"], "total": 0, "total_pages": 0}}
        if assembly:
            link = self.history_links.filter(schedule_product__product_line_id=OuterRef("production_task_product_id"))
            if self.receipt_shops is not None:
                link = link.filter(craft__workshop_id__in=self.receipt_shops)
            rows = self.receipts.filter(Exists(link), business_date__gte=start).select_related("unit", RECEIPT_CONTEXT).order_by("-business_date", "-received_at", "pk")
            day, task, record, unit, amount = "business_date", "production_task_product__production_task_id", "pk", "unit__unit_name", "received_quantity"
            render = receipt_record
        else:
            link = self.history_links.filter(schedule_product_id=OuterRef("report__schedule_product_id"),
                                     craft_id=OuterRef("report__scheme__scope_craft_id"), craft__workshop_id=OuterRef("report__workshop_id"))
            rows = self.report_lines.filter(Exists(link), report__production_date__gte=start).select_related(REPORT_CONTEXT).order_by(*REPORT_ORDER)
            day, task, record, unit, amount = "report__production_date", "report__product_line__production_task_id", "pk", "unit_name_snapshot", "quantity"
            render = report_record
        data.update(rows.aggregate(task_count=Count(task, distinct=True), day_count=Count(day, distinct=True),
                                   record_count=Count(record, distinct=True)))
        if assembly:
            data["quantities"] = [{"unit": label, "quantity": decimal_string(total)} for label, total in
                                  rows.order_by().values(unit).annotate(n=Sum(amount)).order_by(unit).values_list(unit, "n")]
        # 只有仍可打开的计划才提供当前排产明细入口。
        active_link = link.filter(removed_at__isnull=True, schedule_product__removed_at__isnull=True,
                                  schedule_product__schedule__record_status="ACTIVE",
                                  **{f"{TASK}__status__in": ("READY", "IN_PRODUCTION", "COMPLETED", "PENDING_VALIDATION"),
                                     f"{TASK}__archived_at__isnull": True})
        batch, meta = page_of(rows.annotate(job_id=Subquery(active_link.order_by("pk").values("pk")[:1])), params)
        data["records"] = [render(row, row.job_id) for row in batch]
        return {"data": data, "meta": meta}


def report_record(line, job_id):
    report = line.report
    product = report.product_line
    return {"id": line.pk, "date": report.production_date, "number": report.report_number, "task_number": product.production_task.task_number,
            "product_name": report.product_name_snapshot or product.product_name_snapshot, "name": operation_name(line), "quantity": decimal_string(line.quantity),
            "unit": line.unit_name_snapshot, "job_id": job_id}


def receipt_record(row, job_id):
    product = row.production_task_product
    return {"id": row.pk, "date": row.business_date, "number": row.receipt_number, "task_number": product.production_task.task_number,
            "product_name": row.product_name_snapshot or product.product_name_snapshot, "name": "已确认成品入库", "quantity": str(row.received_quantity),
            "unit": row.unit.unit_name, "job_id": job_id}


def operation_name(line):
    return line.operation_name_snapshot or line.display_name_snapshot
