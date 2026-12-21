"""Read actual issue, completion, dispatch and receipt batches for the selected products."""
from django.db.models import F
from django.utils import timezone

from apps.access_control.module_policy import has_permission
from apps.workshop_reporting.models import WorkReportLine
from apps.workshop_reporting.selectors import accessible_work_reports, work_reports_in_plan_category
from apps.inventory.internal_receipt_models import InternalReceiptStatus, InternalSemiFinishedReceiptLine
from apps.material_issues.models import MaterialIssueLine, MaterialIssueStatus, MetalProcessingCompletion
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.outsourcing.plan_models import TubePlanReceiptLine
from apps.outsourcing.tube_kinds import output_unit
from apps.outsourcing.tube_models import TubeOutsourcingLine, TubeOutsourcingReceiptLine
from apps.workshop_config.models import OutsourcingCode

from .material_tracking import add_batch

POWDER = OutsourcingCode.POWDER_COATING
SEWING = OutsourcingCode.SEWING


def metal_batches(ids, batches):
    issues = MaterialIssueLine.objects.filter(
        issue__product_line_id__in=ids, issue__production_task_id=F("issue__product_line__production_task_id"),
        issue__status=MaterialIssueStatus.ISSUED, issue__issued_at__isnull=False,
        issue__workshop__name=PLAN_WORKSHOP_NAMES["METAL"], line_type="RAW",
        section_code_snapshot__in=("PROFILE", "TUBE"), issued_quantity__gt=0,
    ).order_by()
    for product, day, number, material, quantity, unit in issues.values_list(
        "issue__product_line_id", "issue__issued_at", "issue__issue_number",
        "material_name_snapshot", "issued_quantity", "unit_snapshot",
    ):
        add_batch(batches[product], "metal_issue", timezone.localdate(day), number,
                  material=material, quantity=quantity, unit=unit)

    records = MetalProcessingCompletion.objects.filter(
        source__issue_line__issue__product_line_id__in=ids,
        source__issue_line__issue__production_task_id=F("source__issue_line__issue__product_line__production_task_id"),
    ).order_by()
    for product, day, number, material, quantity in records.values_list(
        "source__issue_line__issue__product_line_id", "completion_date", "source__issue_line__issue__issue_number",
        "source__issue_line__material_name_snapshot", "good_pieces",
    ):
        add_batch(batches[product], "metal_completion", day, number,
                  material=material, quantity=quantity, unit="支", note="")


def external_batches(ids, batches):
    tube_lines = TubeOutsourcingLine.objects.filter(
        order__product_line_id__in=ids, order__craft__outsourcing_code=POWDER, order__is_plan=False,
        order__status__in=("PROCESSING", "COMPLETED"), order__actions__kind="DISPATCH",
    ).order_by()
    for product, day, number, factory, snapshot, quantity in tube_lines.values_list(
        "order__product_line_id", "order__actions__actual_dispatch_date", "order__order_number", "factory__name",
        "snapshot", "quantity",
    ):
        add_batch(batches[product], "coating_dispatch", day, number, party=snapshot.get("factory_name") or factory,
                  material=snapshot.get("part_name", ""), quantity=quantity, unit=snapshot.get("unit") or "支")

    for model in (TubePlanReceiptLine, TubeOutsourcingReceiptLine):
        receipts = model.objects.filter(
            receipt__order__product_line_id__in=ids, receipt__order__craft__outsourcing_code__in=(POWDER, SEWING),
            order_line__order_id=F("receipt__order_id"), received_quantity__gt=0,
        ).order_by()
        if model is TubePlanReceiptLine:
            receipts = receipts.filter(receipt__voided_at__isnull=True)
        for product, day, number, craft, source, factory, snapshot, quantity in receipts.values_list(
            "receipt__order__product_line_id", "receipt__receipt_date", "receipt__receipt_number",
            "receipt__order__craft__outsourcing_code", "receipt__order__source_kind",
            "order_line__factory__name", "order_line__snapshot", "received_quantity",
        ):
            kind = "coating_receipt" if craft == POWDER else "sewn_receipt"
            add_batch(batches[product], kind, day, number, party=snapshot.get("factory_name") or factory,
                      material=snapshot.get("part_name", ""), quantity=quantity, unit=snapshot.get("unit") or output_unit(source))


def metal_report_batches(request, ids, batches):
    permission = "workshop_reporting.view_workreport"
    if not has_permission(request, permission):
        return
    reports = work_reports_in_plan_category(accessible_work_reports(request, permission=permission), "METAL")
    lines = WorkReportLine.objects.filter(report__in=reports, report__product_line_id__in=ids,
        report__product_line_id=F("report__schedule_product__product_line_id"))
    for product, day, number, material, operation, quantity, unit in lines.values_list(
        "report__product_line_id", "report__production_date", "report__report_number",
        "display_name_snapshot", "operation_name_snapshot", "quantity", "unit_name_snapshot",
    ):
        add_batch(batches[product], "metal_report", day, number,
                  material=material, quantity=quantity, unit=unit or "支", note=operation)


def processing_batches(request, ids, batches):
    metal_batches(ids, batches)
    metal_report_batches(request, ids, batches)
    external_batches(ids, batches)

    sewn = InternalSemiFinishedReceiptLine.objects.filter(
        receipt__schedule_product__product_line_id__in=ids, receipt__plan_category="SEWING",
        receipt__status=InternalReceiptStatus.CONFIRMED,
    ).order_by()
    for product, day, number, material, quantity, unit in sewn.values_list(
        "receipt__schedule_product__product_line_id", "receipt__receipt_date", "receipt__receipt_number",
        "bom_line__part_name", "quantity", "unit__unit_name",
    ):
        add_batch(batches[product], "sewn_receipt", day, number, party="车缝车间",
                  material=material, quantity=quantity, unit=unit)
