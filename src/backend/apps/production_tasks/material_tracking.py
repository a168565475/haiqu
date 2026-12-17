"""Product-scoped progress from existing workshop and warehouse documents."""
from collections import Counter, defaultdict
from datetime import date

from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from apps.access_control import module_policy
from apps.access_control.resource_scopes import has_legacy_permission
from apps.access_control.role_policy import filter_task_scope, role_scopes
from apps.access_control.workshop_scopes import filter_task_products
from apps.boms.models import Bom
from apps.boms.selectors import accessible_boms
from apps.core.task_products import product_detail
from apps.files.models import USABLE_FILE_SCAN_STATUSES
from apps.inventory.models import FinishedGoodsReceipt, FinishedGoodsReceiptStatus
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_reporting.models import (
    WageScheme, WorkReport, WorkReportLine, WorkshopPlanExecution, WorkshopPlanStatus, task_wage_columns_available,
)

from .models import ProductionTaskProduct
from .selectors import legacy_accessible_production_tasks

PLAN_PERMISSION = "production_scheduling.view_productionschedule"
BOM_PERMISSION = "boms.view_bom"

STAGES = (
    "steel_purchase", "metal_issue", "metal_completion", "metal_report",
    "coating_dispatch", "coating_receipt",
    "fabric_purchase", "fabric_arrival", "sewn_receipt",
    "plastic_purchase", "plastic_receipt", "hardware_purchase", "hardware_receipt",
    "packaging_purchase", "packaging_receipt",
    "assembly_first", "assembly_completion", "finished_receipt",
)
FIRST_DATES = {
    "steel_purchase", "fabric_purchase", "plastic_purchase", "hardware_purchase", "packaging_purchase",
    "metal_issue", "assembly_first",
}


def visible_products(request):
    products = ProductionTaskProduct.objects.filter(production_task__archived_at__isnull=True)
    scopes = role_scopes(request, PLAN_PERMISSION)
    if (request.user.is_superuser or scopes & {"MODULE", "ALL"}
            or request.user.has_perm("production_scheduling.view_all_productionschedule")):
        return products
    allowed = Q(pk__in=filter_task_scope(request, products, PLAN_PERMISSION).values("pk"))
    if "WORKSHOP" in scopes:
        allowed |= Q(pk__in=filter_task_products(products, request, PLAN_PERMISSION).values("pk"))
    if not module_policy.enabled() or has_legacy_permission(request, PLAN_PERMISSION):
        allowed |= Q(production_task__in=legacy_accessible_production_tasks(request))
    return products.filter(allowed)


def readable_boms(request):
    if not module_policy.has_permission(request, BOM_PERMISSION):
        return Bom.objects.none()
    return accessible_boms(request, permission=BOM_PERMISSION)


def latest_boms(product_ids):
    return Bom.objects.filter(
        product_line_id__in=product_ids, archived_at__isnull=True,
        production_task_id=F("product_line__production_task_id"),
    ).order_by("product_line_id", "-version_number", "-pk").distinct("product_line_id")


def bom_source_files(queryset):
    return queryset.filter(source_file__archived_at__isnull=True,
                           source_file__scan_status__in=USABLE_FILE_SCAN_STATUSES)


def quantity_text(value):
    if value is None:
        return None
    text = format(value, "f") if not isinstance(value, int) else str(value)
    return text.rstrip("0").rstrip(".") if "." in text else text


def add_batch(batches, kind, day, number, *, party="", material="", quantity=None, unit="", note="", origins=None):
    batches.append({
        "kind": kind, "date": day, "number": number, "party": party, "material": material,
        "quantity": quantity_text(quantity), "unit": unit, "note": note, "_origins": origins,
    })


def completed_assembly_members(ids):
    # 整单只在报工代表行登记完工。凭同组、同工艺的完工报工和仍有效的完工登记确认覆盖范围。
    reports = WorkReport.objects.filter(
        completed_plan=True, product_line_id__in=ids, scheme__task_column__group_id__isnull=False,
        scheme__scope_craft__plan_category="ASSEMBLY", scheme__status="APPROVED",
        schedule_product__workshop_plan_executions__craft_id=F("scheme__scope_craft_id"),
        schedule_product__workshop_plan_executions__status=WorkshopPlanStatus.COMPLETED,
        schedule_product__removed_at__isnull=True, schedule_product__schedule__record_status="ACTIVE",
    ).order_by()
    groups = {(group, craft, task) for group, craft, task in reports.values_list(
        "scheme__task_column__group_id", "scheme__scope_craft_id", "product_line__production_task_id")}
    return {(plan, craft) for plan, craft, group, task in WageScheme.objects.filter(
        product_line_id__in=ids, task_column__group_id__in={key[0] for key in groups}, status="APPROVED",
    ).values_list("schedule_product_id", "scope_craft_id", "task_column__group_id", "product_line__production_task_id")
            if (group, craft, task) in groups}


def assembly_and_finished(ids, batches, *, by_task=False):
    assembly = ProductionScheduleProductCraft.objects.filter(
        plan_category="ASSEMBLY", craft_type_snapshot="INTERNAL",
        schedule_product__product_line_id__in=ids,
        schedule_product__schedule__production_task_id=F("schedule_product__product_line__production_task_id"),
    )
    report_lines = WorkReportLine.objects.filter(
        report__product_line_id=F("report__schedule_product__product_line_id"),
        report__product_line_id__in=ids,
        report__schedule_product__crafts__in=assembly,
        report__schedule_product__crafts__craft_id=F("report__scheme__scope_craft_id"),
    ).order_by("report__production_date", "report_id", "line_number")
    first_dates, first_lines = {}, defaultdict(set)
    for product, day, number, line, operation, quantity, unit in report_lines.values_list(
        "report__product_line_id", "report__production_date", "report__report_number", "production_line",
        "operation_name_snapshot", "quantity", "unit_name_snapshot",
    ):
        if day == first_dates.setdefault(product, day) and line is not None:
            first_lines[product].add(line)
        add_batch(batches[product], "assembly_first", day, number, party=f"{line} 号线" if line else "",
                  material=operation, quantity=quantity, unit=unit)

    execution = WorkshopPlanExecution.objects.filter(
        schedule_product_id=OuterRef("schedule_product_id"), craft_id=OuterRef("craft_id"),
        status=WorkshopPlanStatus.COMPLETED, completed_at__isnull=False,
    ).values("completed_at")[:1]
    active_plans = assembly.filter(removed_at__isnull=True, schedule_product__removed_at__isnull=True,
                                   schedule_product__schedule__record_status="ACTIVE")
    completion_dates = defaultdict(list)
    covered = completed_assembly_members(ids) if by_task and task_wage_columns_available() else set()
    for product, day, number, craft, plan_id, craft_id in active_plans.annotate(
        finished_at=Subquery(execution),
    ).values_list("schedule_product__product_line_id", "finished_at", "schedule_product__schedule__schedule_number",
                  "craft_name_snapshot", "schedule_product_id", "craft_id"):
        if not day and (plan_id, craft_id) in covered:
            continue
        completion_dates[product].append(timezone.localdate(day) if day else None)
        if day:
            add_batch(batches[product], "assembly_completion", timezone.localdate(day), number, material=craft)
    completion = {key: max(dates) if all(dates) else None for key, dates in completion_dates.items()}

    totals = defaultdict(Counter)
    receipts = FinishedGoodsReceipt.objects.filter(
        production_task_product_id__in=ids, status=FinishedGoodsReceiptStatus.CONFIRMED,
        source_type="PRODUCTION_ORDER",
    ).annotate(business_date=Coalesce("assembly_source__receipt_date", TruncDate("received_at")))
    for product, day, number, quantity, unit_id, unit in receipts.values_list(
        "production_task_product_id", "business_date", "receipt_number", "received_quantity", "unit_id", "unit__unit_name",
    ):
        totals[product][(unit_id, unit)] += quantity
        add_batch(batches[product], "finished_receipt", day, number, quantity=quantity, unit=unit)
    return first_lines, completion, totals


def tracking_data(request, products, *, detail=False, by_task=False):
    from .material_tracking_processing import processing_batches
    from .material_tracking_purchases import purchase_batches

    ids = [product.pk for product in products]
    if not ids:
        return []
    boms = {bom.product_line_id: bom for bom in latest_boms(ids).select_related("source_file")}
    visible_bom_ids = set(readable_boms(request).filter(pk__in=[bom.pk for bom in boms.values()]).values_list("pk", flat=True))
    batches = defaultdict(list)
    fabrics = purchase_batches(products, boms, batches, by_task=by_task)
    processing_batches(request, ids, batches)
    first_lines, completion_dates, totals = assembly_and_finished(ids, batches, by_task=by_task)

    members = defaultdict(list)
    details = {}
    for product in products:
        key = product.production_task_id if by_task else product.pk
        members[key].append(product)
        if by_task:
            unit = product.unit.unit_name if product.unit_id else ""
            details[product.pk] = product_detail(product, product.quantity, unit)
            for event in batches[product.pk]:
                if event["kind"] in ("coating_dispatch", "coating_receipt", "sewn_receipt", "finished_receipt"):
                    event["_origins"] = [product.pk]
                batches[key].append(event)
    rows = []
    for key, group in members.items():
        product = group[0]
        events = sorted(batches[key], key=lambda event: (event["date"] or date.min, event["number"]))
        stages = {name: {"date": None, "batch_count": 0, "note": ""} for name in STAGES}
        for event in events:
            name = event["kind"]
            stage = stages[name]
            stage["batch_count"] += 1
            if event["date"] and (stage["date"] is None or name not in FIRST_DATES):
                stage["date"] = event["date"]
            if event["note"] in ("共采待分配", "未见已发布采购日期"):
                stage["note"] = event["note"]
        fabric_rows, fabric_date, fabric_note = fabrics[key]
        stages["fabric_arrival"].update(date=fabric_date, note=fabric_note)
        completed = [completion_dates[p.pk] for p in group if p.pk in completion_dates]
        stages["assembly_completion"]["date"] = max(completed) if completed and all(completed) else None
        if by_task:
            # 一张凭证可以有多条物料或多位员工，只计一个批次。详情仍逐条保留。
            documents = defaultdict(set)
            for event in events:
                documents[event["kind"]].add((event["date"], event["number"]))
            for name, numbers in documents.items():
                stages[name]["batch_count"] = len(numbers)
        factories = sorted({event["party"] for event in events if event["party"]
                            and event["kind"] in ("coating_dispatch", "coating_receipt")})
        if detail:
            packaging = product.packaging_method
            if by_task:
                for event in events:
                    if event["_origins"]:
                        event["products"] = [details[p.pk] for p in group if p.pk in event["_origins"]]
                packaging = "\n".join(
                    f"{p.product_name_snapshot} {details[p.pk]['color']}　{p.packaging_method}"
                    for p in group if p.packaging_method.strip()
                )
            rows.append({"batches": events, "fabrics": fabric_rows, "packaging_requirements": packaging})
            continue
        links, quantities, finished, lines = [], Counter(), Counter(), set()
        for p in group:
            quantities[p.unit.unit_name if p.unit_id else ""] += p.quantity
            finished.update(totals[p.pk])
            if not by_task or any(event["kind"] == "assembly_first" and event["date"] == stages["assembly_first"]["date"]
                                  for event in batches[p.pk]):
                lines.update(first_lines[p.pk])
            bom = boms.get(p.pk)
            if not bom or bom.pk not in visible_bom_ids:
                continue
            source = bom.source_file
            file_name = source.original_name if (
                source and not source.archived_at and source.scan_status in USABLE_FILE_SCAN_STATUSES
            ) else ""
            link = {"id": bom.pk, "file_name": file_name}
            if by_task:
                link.update(product_id=p.pk, label=details[p.pk]["color"] or details[p.pk]["name"])
            links.append(link)
        unit = next(iter(quantities))
        amount = str(quantities[unit])
        if len(quantities) > 1:
            amount = " / ".join(f"{quantity} {u}" for u, quantity in quantities.items())
            unit = ""
        rows.append({
            "id": product.pk, "task_number": product.production_task.task_number,
            "product_name": "、".join(dict.fromkeys(p.product_name_snapshot for p in group)),
            "order_quantity": amount, "order_unit": unit,
            "color": product.color_name_snapshot or product.customer_color_snapshot or product.color_code_snapshot,
            "stages": stages, "coating_factories": factories, "assembly_lines": sorted(lines),
            "finished_quantities": [{"unit": u, "quantity": str(quantity)} for (_, u), quantity in finished.items()],
            "bom": links[0] if len(links) == 1 else None,
            "has_packaging_requirements": any(p.packaging_method.strip() for p in group),
            **({"products": [details[p.pk] for p in group], "boms": links} if by_task else {}),
        })
    return rows
