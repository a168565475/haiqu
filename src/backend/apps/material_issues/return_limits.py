"""可退数量使用原领料单位；库存单位的换算沿用实际出库凭证。"""
from decimal import Decimal

from django.db.models import Exists, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from .models import MaterialIssueAuditEvent, MaterialIssueLine, MaterialReturnLine, MetalProcessingSource
from .return_schema import return_schema_ready


ZERO = Decimal(0)


def with_returned_quantity(lines):
    # 用独立子查询避免多条退料把原领料行乘开；调用方仍可加行锁。
    if not return_schema_ready():
        return lines.annotate(returned_issue_quantity=Value(ZERO))
    totals = MaterialReturnLine.objects.filter(issue_line_id=OuterRef('pk')).order_by().values(
        'issue_line_id').annotate(total=Sum('issue_quantity')).values('total')
    return lines.annotate(returned_issue_quantity=Coalesce(Subquery(totals), Value(ZERO)))


def production_return_limit(line, *, returned=None):
    if line.conversion_snapshot.get('source_kind') == 'CUTTING_DIRECT':
        return ZERO, '裁剪直交车缝没有仓库出库记录。'
    if line.issue.status != 'ISSUED' or not line.issued_quantity:
        return ZERO, '该领料明细尚未实际出库。'
    if returned is None:
        returned = line.return_lines.aggregate(total=Sum('issue_quantity', default=ZERO))['total']
    remaining = line.issued_quantity - returned
    if remaining <= ZERO:
        return ZERO, '该领料明细已全部退回。'
    if not line.requirement_id:
        return remaining, ''

    from apps.inventory.models import InternalSemiFinishedReceiptLine
    product_id = line.issue.product_line_id
    lines = MaterialIssueLine.objects.filter(issue__product_line_id=product_id, issue__status='ISSUED',
                                             requirement_id=line.requirement_id)
    if line.conversion_snapshot.get('kind') == 'PIPE':
        # 同部位可能分多单领料；加工登记能追到原单，报工、直发和入库还可能只归到部位。
        from apps.inventory.tube_processing_services import _usage
        from apps.workshop_reporting.models import WorkReportLine
        metal_origins = MaterialIssueAuditEvent.objects.filter(action='CREATED', snapshot__plan_source__plan_category='METAL')
        source = getattr(line, 'processing_source', None)
        if source and source.status == 'CLOSED':
            return ZERO, '该金工加工来源已按差额结清，结清差额不能作为可退整管。'
        if source:
            remaining -= source.completed_pieces
        if not metal_origins.filter(issue_id=line.issue_id).exists():
            if source:
                return max(ZERO, remaining), '该原料已登记金工加工。'
            return remaining, ''
        lines = lines.filter(Exists(metal_origins.filter(issue_id=OuterRef('issue_id'))))
        component = line.requirement.component_identity
        sources = MetalProcessingSource.objects.filter(issue_line__in=lines)
        use = _usage(product_id).get(str(component), {})
        output = sum(use.get(key, 0) for key in ('received', 'dispatched', 'reserved'))
        completed_total = sources.aggregate(total=Sum('completed_pieces', default=0))['total']
        operations = WorkReportLine.objects.filter(report__product_line_id=product_id,
            report__workshop_id=line.issue.workshop_id, scheme_line__bom_component_identity_snapshot=component,
            scheme_line__counting_mode='PIECE', unit_name_snapshot__in=['', '支'],
        ).values('work_item__operation_id', 'work_item__craft_id').annotate(total=Sum('quantity'))
        closed = with_returned_quantity(lines.filter(processing_source__status='CLOSED'))
        frozen_difference = closed.aggregate(total=Sum(F('issued_quantity') - F('returned_issue_quantity')
            - F('processing_source__completed_pieces'), default=ZERO))['total']
        processed = frozen_difference + max(output, completed_total, max((row['total'] for row in operations), default=0))
    elif line.section_code_snapshot == 'FABRIC':
        # 历史车缝明细有明确米数才占投入；当前裁片/部位按产出记账，不用套数反推耗布。
        processed = InternalSemiFinishedReceiptLine.objects.filter(receipt__schedule_product__product_line_id=product_id,
            input_requirement_id=line.requirement_id, input_unit_name=line.unit_snapshot,
        ).aggregate(total=Sum('input_quantity', default=ZERO))['total']
    else:
        return remaining, ''
    if processed:
        pool = with_returned_quantity(lines).aggregate(total=Sum(F('issued_quantity') - F('returned_issue_quantity')))['total']
        remaining = min(remaining, pool - processed)
    reason = '已加工、入库或交接占用的数量不能退回。' if remaining < line.issued_quantity - returned else ''
    return max(ZERO, remaining), reason
