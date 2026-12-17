"""Read-only daily workshop summaries, with each source scoped independently."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Case, CharField, Exists, F, Max, OuterRef, Q, Sum, When
from django.db.models.functions import Cast, Coalesce

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import has_legacy_permission, resource_ids
from apps.access_control.role_policy import filter_task_scope
from apps.boms.material_flow_calculations import MaterialFlowValueError, pipe_plan_for_line
from apps.boms.models import BomLine, BomStatus
from apps.core.task_products import product_breakdown
from apps.inventory.models import FinishedGoodsReceipt, FinishedGoodsReceiptSource, FinishedGoodsReceiptStatus
from apps.inventory.receipt_permissions import receipt_record_workshops
from apps.inventory.selectors import scoped_finished_receipts, scoped_inventory_records
from apps.material_issues.models import MetalProcessingCompletion
from apps.material_issues.processing_selectors import readable_processing_lines
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
from apps.production_scheduling.selectors import schedule_items_for_category
from apps.production_tasks.material_tracking import latest_boms
from apps.production_tasks.selectors import legacy_accessible_production_tasks
from apps.production_tasks.models import ProductionTaskProduct

from .models import WageSchemeLine, WorkReportLine, task_wage_columns_available
from .selectors import work_report_selection_sources, work_report_task_products, work_reports_in_plan_category


METAL_PERMISSION = "material_issues.view_metalprocessingsource"
PLAN_PERMISSION = "production_scheduling.view_productionschedule"
REPORT_PERMISSION = "workshop_reporting.view_workreport"
RECEIPT_PERMISSION = "inventory.view_finishedgoodsreceipt"


def planned_metal_products(request, task_number):
    plans = ProductionScheduleProduct.objects.none()
    if has_permission(request, PLAN_PERMISSION):
        plans = schedule_items_for_category(request, "METAL").filter(
            schedule__production_task__task_number__icontains=task_number,
            schedule__production_task_id=F("product_line__production_task_id"),
        )
        if resource_ids(request, METAL_PERMISSION, "CRAFT", include_legacy=False) is not None:
            allowed = filter_task_scope(request, plans, METAL_PERMISSION, "schedule__production_task")
            if has_legacy_permission(request, METAL_PERMISSION):
                legacy = plans if request.user.has_perm("material_issues.view_all_materialissue") else plans.filter(
                    schedule__production_task__in=legacy_accessible_production_tasks(request),
                )
                allowed = allowed | legacy
            plans = allowed
    return plans.order_by().values("product_line_id")


def pipe_row(product, identity, part_name, specification, length, demand):
    dimensions = " × ".join(filter(None, (specification.removesuffix("mm").strip(), str(length or ""))))
    return {
        "id": f"{product.pk}:{identity}", "task_number": product.production_task.task_number,
        "product_name": product.product_name_snapshot, "part_name": part_name, "specification": dimensions,
        "order_quantity": demand, "unit": "支",
    }


def metal_rows(request, day, task_number):
    sources = readable_processing_lines(request).filter(
        issue__production_task__task_number__icontains=task_number,
        issue__product_line__production_task_id=F("issue__production_task_id"),
        requirement__product_line_id=F("issue__product_line_id"), requirement__component_identity__isnull=False,
    ).prefetch_related(None)
    completions = MetalProcessingCompletion.objects.filter(
        source__issue_line_id__in=sources.order_by().values("pk"), completion_date__lte=day,
    ).order_by().values("source__issue_line__issue__product_line_id", "source__issue_line__requirement__component_identity")
    totals = {
        (row["source__issue_line__issue__product_line_id"], row["source__issue_line__requirement__component_identity"]): row
        for row in completions.annotate(today=Sum("good_pieces", filter=Q(completion_date=day)), cumulative=Sum("good_pieces"))
    }
    rows = {}
    bom_ids = latest_boms(planned_metal_products(request, task_number)).values("pk")
    planned = BomLine.objects.filter(
        section__bom_id__in=bom_ids, section__bom__status=BomStatus.VERIFIED,
        section__bom__order_quantity=F("section__bom__product_line__quantity"), cutting_length_mm__isnull=False,
    ).select_related("section__bom__product_line__production_task").order_by("section__bom_id", "section_id", "line_number")
    for line in planned:
        product = line.section.bom.product_line
        try:
            demand = pipe_plan_for_line(line)["demand_pieces"]
        except MaterialFlowValueError:
            demand = None
        rows[product.pk, line.component_identity] = pipe_row(
            product, line.component_identity, line.part_name, line.specification, line.cutting_length_mm, demand,
        )
    for line in sources:
        product, identity = line.issue.product_line, line.requirement.component_identity
        if (product.pk, identity) in rows:
            continue
        frozen = line.conversion_snapshot
        specification = next((field["value"] for field in frozen.get("bom_attributes", [])
                              if field["key"] == "specification"), line.specification_snapshot)
        rows[product.pk, identity] = pipe_row(
            product, identity, frozen.get("part_name") or line.material_name_snapshot,
            specification, frozen.get("cutting_length_mm"), frozen.get("demand_pieces"),
        )
    for key, row in rows.items():
        total = totals.get(key, {})
        demand, cumulative = row["order_quantity"], total.get("cumulative", 0)
        row.update(today=total.get("today") or 0, cumulative=cumulative,
                   remaining=int(demand) - cumulative if demand is not None else None)
    return sorted(rows.values(), key=lambda row: (row["task_number"], row["product_name"], row["part_name"], row["id"]))


def reported_metal_rows(request, day, task_number):
    from apps.inventory.tube_processing_services import metal_reported_outputs

    reports, crafts = category_sources(request, "METAL", task_number)
    allowed = schedule_items_for_category(request, "METAL").filter(
        pk__in=crafts.order_by().values("schedule_product_id")).order_by().values("product_line_id")
    report_ids, prior_ids = defaultdict(list), defaultdict(list)
    for task_id, report_id, production_day in reports.filter(production_date__lte=day).values_list(
            "product_line__production_task_id", "pk", "production_date"):
        report_ids[task_id].append(report_id)
        if production_day < day:
            prior_ids[task_id].append(report_id)
    products, rows = defaultdict(dict), {}
    bom_ids = latest_boms(allowed).values("pk")
    planned = BomLine.objects.filter(
        section__bom_id__in=bom_ids, section__bom__status=BomStatus.VERIFIED,
        section__bom__order_quantity=F("section__bom__product_line__quantity"), cutting_length_mm__isnull=False,
    ).select_related("section__bom__product_line__production_task").order_by("section__bom_id", "section_id", "line_number")
    for line in planned:
        product = line.section.bom.product_line
        try:
            demand = pipe_plan_for_line(line)["demand_pieces"]
        except MaterialFlowValueError:
            demand = None
        rows[product.pk, str(line.component_identity)] = pipe_row(
            product, line.component_identity, line.part_name, line.specification, line.cutting_length_mm, demand,
        )
        raw = line.raw_values
        dimensions = tuple(str(raw.get(name) or raw.get(legacy) or "").strip()
                           for name, legacy in (("tube_shape", "E"), ("tube_diameter", "F"), ("tube_thickness", "G")))
        # 金工还没有喷塑。成品配色不决定管件，管型、壁厚、硬度和切长仍须一致。
        rows[product.pk, str(line.component_identity)].update(
            _product=product, _pipe=(line.part_name, line.category, line.material, line.hardness, dimensions,
                                    line.specification, line.cutting_length_mm),
        )
        products[product.production_task_id][product.pk] = product
    current, previous = {}, {}
    for task_id, members in products.items():
        if not report_ids[task_id]:
            continue
        ordered = sorted(members.values(), key=lambda product: (product.line_number, product.pk))
        totals = metal_reported_outputs(ordered, day, report_ids[task_id])
        current.update(totals)
        previous.update(totals if len(prior_ids[task_id]) == len(report_ids[task_id])
                        else metal_reported_outputs(ordered, day - timedelta(days=1), prior_ids[task_id]))
    for key, row in rows.items():
        cumulative = current.get(key, 0)
        demand = row["order_quantity"]
        row.update(today=max(0, cumulative - previous.get(key, 0)), cumulative=cumulative,
                   remaining=max(0, int(demand) - cumulative) if demand is not None else None)
    return sorted(rows.values(), key=lambda row: (row["task_number"], row["product_name"], row["part_name"], row["id"]))


def category_sources(request, category, task_number):
    reports, crafts = work_report_selection_sources(request)
    reports = work_reports_in_plan_category(reports, category).filter(
        product_line__production_task__task_number__icontains=task_number,
        product_line_id=F("schedule_product__product_line_id"),
        product_line__production_task_id=F("schedule_product__schedule__production_task_id"),
    )
    crafts = crafts.filter(
        plan_category=category, schedule_product__schedule__production_task__task_number__icontains=task_number,
        schedule_product__schedule__production_task_id=F("schedule_product__product_line__production_task_id"),
    )
    return reports, crafts


def sewing_detail_rows(request, day, task_number, *, by_task=False):
    reports, _ = category_sources(request, "SEWING", task_number)
    scope = []
    if by_task:
        scope = ["report__product_line__production_task_id", "report__workshop_id"]
        if task_wage_columns_available():
            scope.extend(("report__scheme__task_column__group_id", "scheme_line__task_column__number"))
    rows = WorkReportLine.objects.filter(report__in=reports.filter(production_date=day).order_by()).order_by().annotate(
        task_number=F("report__product_line__production_task__task_number"),
        product_name=F("report__product_line__product_name_snapshot"),
        color=F("report__product_line__color_name_snapshot"), unit=F("unit_name_snapshot"),
        employee_key=Coalesce("workshop_employee_id", "legacy_employee_id"),
        unlinked_employee_name=Case(When(employee_key__isnull=True, then=F("employee_name_snapshot")), default=None),
    ).values(
        "report__product_line_id", "task_number", "product_name", "color", "employee_key", "unlinked_employee_name",
        "work_item__operation_id", "unit", *scope,
    ).annotate(
        id=Max(Cast("pk", CharField())), employee=Max("employee_name_snapshot"),
        operation=Max("operation_name_snapshot"), today=Sum("quantity"),
    ).order_by("task_number", "report__product_line_id", "employee", "operation", "unit", "id")
    return sewing_task_details(list(rows)) if by_task else rows


def sewing_task_details(rows):
    """同一员工的当日工序量只加一次。整单工价的适用款色按报工当时的工价行查，不能把实报量拆给各色。"""
    group_key, line_key = "report__scheme__task_column__group_id", "scheme_line__task_column__number"
    groups = {r[group_key] for r in rows if r.get(group_key)}
    members = defaultdict(set)
    ids = {r["report__product_line_id"] for r in rows}
    if groups:
        lines = WageSchemeLine.objects.filter(scheme__task_column__group_id__in=groups, status="ACTIVE")
        for task, workshop, group, number, product in lines.order_by().values_list(
            "scheme__product_line__production_task_id", "scheme__workshop_id", "scheme__task_column__group_id",
            "task_column__number", "scheme__product_line_id",
        ):
            members[task, workshop, group, number].add(product)
    grouped, covered = {}, defaultdict(set)
    for row in rows:
        task, workshop = row["report__product_line__production_task_id"], row["report__workshop_id"]
        key = (task, workshop, row["employee_key"], row["unlinked_employee_name"], row["work_item__operation_id"], row["unit"])
        if key not in grouped:
            grouped[key] = dict(row, today=0)
        grouped[key]["today"] += row["today"]
        scope = members.get((task, workshop, row.get(group_key), row.get(line_key)))
        covered[key].update(scope or [row["report__product_line_id"]])
        ids.update(covered[key])
    products = ProductionTaskProduct.objects.select_related("unit").in_bulk(ids)
    for key, row in grouped.items():
        details = product_breakdown((products[pk], products[pk].quantity, products[pk].unit_name) for pk in covered[key])
        row.update(products=details, product_name=" / ".join(dict.fromkeys(p["name"] for p in details)),
                   color=details[0]["color"])
    return sorted(grouped.values(), key=lambda r: (r["task_number"], r["employee"], r["operation"], r["unit"], r["id"]))


def category_orders(request, category, day, task_number):
    reports, crafts = category_sources(request, category, task_number)
    return work_report_task_products(reports.filter(production_date__lte=day), crafts).order_by(
        "production_task__task_number", "line_number", "pk",
    )


def order_values(products):
    return [{
        "id": product.pk, "task_number": product.production_task.task_number,
        "product_name": product.product_name_snapshot, "color": product.color_name_snapshot,
        "order_quantity": product.quantity, "order_unit": product.unit.unit_name if product.unit_id else "",
        "_product": product,
    } for product in products.prefetch_related(None).select_related("unit", "production_task")]


def task_daily_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        product = row["_product"]
        groups[product.production_task_id, row.get("_pipe"), product.unit_id if "order_unit" in row else None].append(row)
    for members in groups.values():
        first = members[0]
        details = product_breakdown((r["_product"], r["order_quantity"], r.get("order_unit") or r.get("unit", ""))
                                    for r in members)
        summary = {**first, "products": details, "color": details[0]["color"],
                   "product_name": " / ".join(dict.fromkeys(item["name"] for item in details))}
        for field in ("order_quantity", "today", "cumulative", "remaining"):
            # 未授权查看入库量时不借汇总泄露部分款式的数字。
            if any(field not in row for row in members):
                summary.pop(field, None)
            else:
                values = [row[field] for row in members]
                summary[field] = None if None in values else sum(values)
        yield summary


def sewing_order_rows(request, day, task_number):
    return order_values(category_orders(request, "SEWING", day, task_number))


def receipt_visible_products(request, products):
    plans = ProductionScheduleProduct.objects.filter(product_line_id__in=products.order_by().values("pk"))
    links = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id=OuterRef("pk"), plan_category="ASSEMBLY", craft_type_snapshot="INTERNAL",
    )
    workshops = receipt_record_workshops(request, RECEIPT_PERMISSION)
    if workshops is not None:
        plans = plans.filter(Exists(links.filter(craft__workshop_id__in=workshops)),
                             ~Exists(links.exclude(craft__workshop_id__in=workshops)))
    else:
        plans = scoped_inventory_records(plans.filter(Exists(links)), request, RECEIPT_PERMISSION,
                                         task_lookup="schedule__production_task", workshop_lookup="crafts__craft__workshop_id")
    return set(plans.order_by().values_list("product_line_id", flat=True))


def assembly_rows(request, day, task_number):
    products = category_orders(request, "ASSEMBLY", day, task_number)
    totals = {}
    visible_products = set()
    if has_permission(request, RECEIPT_PERMISSION):
        visible_products = receipt_visible_products(request, products)
        # A confirmed receipt is the same submission; the warehouse date never moves the daily total.
        records = FinishedGoodsReceipt.objects.filter(
            production_task_product_id__in=products.order_by().values("pk"),
            assembly_source__schedule_product__product_line_id=F("production_task_product_id"),
            assembly_source__schedule_product__schedule__production_task_id=F("production_task_product__production_task_id"),
            source_type=FinishedGoodsReceiptSource.PRODUCTION_ORDER, status__in=FinishedGoodsReceiptStatus.values,
            unit_id=F("production_task_product__unit_id"), submitted_at__date__lte=day,
        )
        visible = scoped_finished_receipts(records, request).order_by().values("pk")
        totals = {row["production_task_product_id"]: row for row in FinishedGoodsReceipt.objects.filter(
            pk__in=visible,
        ).order_by().values("production_task_product_id").annotate(
            today=Sum("received_quantity", filter=Q(submitted_at__date=day)), cumulative=Sum("received_quantity"),
        )}
    rows = list(order_values(products))
    for row in rows:
        total = totals.get(row["id"], {})
        if total or row["id"] in visible_products:
            cumulative = total.get("cumulative", 0)
            row.update(today=total.get("today") or 0, cumulative=cumulative, remaining=row["order_quantity"] - cumulative)
    return rows
