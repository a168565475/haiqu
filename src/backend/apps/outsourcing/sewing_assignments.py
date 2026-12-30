"""车缝部位归谁做：开了外发单的归外发，车缝先做的归车缝，都没动的两边都能选。"""
from collections import defaultdict

from django.db.models import BooleanField, Case, Exists, ExpressionWrapper, OuterRef, Q, Subquery, Sum, Value, When
from rest_framework.exceptions import ValidationError

from apps.boms.component_parts import required_component_quantity
from apps.boms.models import Bom, BomLine
from apps.inventory.models import InternalSemiFinishedReceiptLine
from apps.material_issues.models import MaterialIssueAuditEvent, MaterialIssueLine
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
from apps.workshop_reporting.models import WageSchemeLine, WorkReport, WorkReportLine
from .models import OutsourcingFactory, TubeOutsourcingLine, TubeOutsourcingOrder

OUTSOURCED, SEWING = 'OUTSOURCED', 'SEWING'


def internal_sewing_factory_id():
    matches = list(OutsourcingFactory.objects.filter(Q(factory_number='JG-3EE7AD633E92') | Q(name='本厂'),
                                                     status='ACTIVE').values_list('pk', flat=True)[:2])
    if len(matches) > 1:
        raise ValidationError({'factory_id': '本厂加工厂编号和名称对应的启用档案不唯一，请先核对。'})
    return matches[0] if matches else None


def _sewing_plans():
    return TubeOutsourcingOrder.objects.filter(is_plan=True, craft__outsourcing_code='SEWING').exclude(status='CANCELLED')


def _current_parts(product_line_ids):
    """{任务单行: [最新 BOM 的车缝部位]}；旧版 BOM 没有部位，不在里面。"""
    boms = Bom.objects.filter(product_line_id__in=product_line_ids, archived_at__isnull=True).order_by(
        'product_line_id', '-version_number', '-id').distinct('product_line_id')
    parts = defaultdict(list)
    for line in BomLine.objects.filter(section__bom_id__in=[bom.pk for bom in boms], component_kind='SEWN_PART').select_related('section__bom'):
        parts[line.section.bom.product_line_id].append(line)
    return parts


def _made_in_sewing(product_line_ids):
    """车缝已经动手的部位：建了工价，或者报过工、领过裁片、入过库。(任务单行, 部位)"""
    yield from WageSchemeLine.objects.filter(
        scheme__product_line_id__in=product_line_ids, scheme__scope_craft__plan_category='SEWING', status='ACTIVE',
        bom_component_identity_snapshot__isnull=False,
    ).exclude(scheme__status='SUPERSEDED').values_list('scheme__product_line_id', 'bom_component_identity_snapshot')
    yield from WorkReportLine.objects.filter(
        report__product_line_id__in=product_line_ids, report__scheme__scope_craft__plan_category='SEWING',
        work_item__bom_component_identity__isnull=False,
    ).values_list('report__product_line_id', 'work_item__bom_component_identity')
    yield from InternalSemiFinishedReceiptLine.objects.filter(
        receipt__schedule_product__product_line_id__in=product_line_ids, receipt__plan_category='SEWING',
    ).order_by().values_list('receipt__schedule_product__product_line_id', 'component_identity').annotate(
        total=Sum('quantity')).filter(total__gt=0).values_list('receipt__schedule_product__product_line_id', 'component_identity')
    # 只有车缝领裁片。
    yield from MaterialIssueLine.objects.filter(
        issue__product_line_id__in=product_line_ids, issue__status__in=['PENDING_REVIEW', 'ISSUED'], requested_quantity__gt=0,
        semi_requirement__bom_line__component_kind='CUT_PIECE', semi_requirement__bom_line__parent_part__isnull=False,
    ).values_list('issue__product_line_id', 'semi_requirement__bom_line__parent_part__component_identity')


def taken_sewing_parts(product_line_ids):
    """外发开单时不能再选的部位：{任务单行: {部位: 归外发还是归车缝}}。"""
    product_line_ids = list(product_line_ids)
    taken = defaultdict(dict)
    for product_id, part in _made_in_sewing(product_line_ids):
        taken[product_id][str(part)] = SEWING
    whole = []
    for product_id, piece_inputs, internal in _sewing_plans().filter(product_line_id__in=product_line_ids).values_list(
            'product_line_id', 'source_snapshot__sewing_inputs', 'source_snapshot__sewing_part_assignments__internal'):
        for row in internal or []:  # 以前开单时选了“本厂”的部位
            taken[product_id][row['component_identity']] = SEWING
        if not piece_inputs:  # 旧版按套外发的单，整款都发出去了
            whole.append(product_id)
    for product_id, part in TubeOutsourcingLine.objects.filter(
            order__in=_sewing_plans(), order__product_line_id__in=product_line_ids).values_list(
            'order__product_line_id', 'component_identity'):
        taken[product_id][str(part)] = OUTSOURCED
    for product_id, parts in (_current_parts(whole) if whole else {}).items():
        taken[product_id].update({str(part.component_identity): OUTSOURCED for part in parts})
    return taken


def outsourceable_sewing_products(product_line_ids):
    """还能开车缝外发单的任务单行：还有没人做的部位；旧版 BOM 没有部位，看有没有开过单。"""
    product_line_ids = set(product_line_ids)
    parts, taken = _current_parts(product_line_ids), taken_sewing_parts(product_line_ids)
    planned = set(_sewing_plans().filter(product_line_id__in=product_line_ids - parts.keys()).values_list('product_line_id', flat=True))
    return {pk for pk in product_line_ids if (
        any(str(part.component_identity) not in taken[pk] for part in parts[pk]) if pk in parts else pk not in planned)}


def internal_sewing_products():
    """车缝还有部位可做的排产产品：没开外发单的、开了但没发完部位的，和没有部位分工的旧单。"""
    latest_bom = Bom.objects.filter(product_line_id=OuterRef(OuterRef('product_line_id')), archived_at__isnull=True).order_by(
        '-version_number', '-id').values('pk')[:1]
    parts = BomLine.objects.filter(section__bom_id=Subquery(latest_bom), component_kind='SEWN_PART')
    product = OuterRef('section__bom__product_line_id')
    # 来源快照很大；用 CASE 保证先对上产品再打开快照，否则每个计划都会把全部外发单的快照读一遍。
    has_assignment = Case(
        When(order__product_line_id=product, then=ExpressionWrapper(
            Q(order__source_snapshot__has_key='sewing_part_assignments'), output_field=BooleanField())),
        default=Value(False), output_field=BooleanField(),
    )
    outsourced = TubeOutsourcingLine.objects.filter(
        component_identity=OuterRef('component_identity'), order__product_line_id=product,
        order__is_plan=True, order__craft__outsourcing_code='SEWING',
    ).exclude(order__status='CANCELLED').filter(has_assignment)
    return ProductionScheduleProduct.objects.filter(Exists(parts.filter(~Exists(outsourced))) | ~Exists(parts))


def unassigned_sewing_products():
    """排产要外发车缝，但还没开外协单，厂里也没建工价、领料或报工的产品。"""
    plans = TubeOutsourcingOrder.objects.filter(
        product_line_id=OuterRef('product_line_id'), is_plan=True, craft__outsourcing_code='SEWING').exclude(status='CANCELLED')
    external_crafts = ProductionScheduleProductCraft.objects.filter(
        schedule_product__product_line_id=OuterRef('product_line_id'), removed_at__isnull=True,
        schedule_product__removed_at__isnull=True, schedule_product__schedule__record_status='ACTIVE',
        craft_type_snapshot='EXTERNAL', craft__outsourcing_code='SEWING',
    )
    wages = WageSchemeLine.objects.filter(scheme__product_line_id=OuterRef('product_line_id'),
                                          scheme__scope_craft__plan_category='SEWING', status='ACTIVE')
    reports = WorkReport.objects.filter(product_line_id=OuterRef('product_line_id'),
                                        scheme__scope_craft__plan_category='SEWING')
    issues = MaterialIssueAuditEvent.objects.filter(
        issue__product_line_id=OuterRef('product_line_id'), action='CREATED',
        issue__status__in=['ISSUED', 'PENDING_REVIEW'], snapshot__plan_source__plan_category='SEWING',
    )
    return ProductionScheduleProduct.objects.filter(
        Exists(external_crafts), ~Exists(plans), ~Exists(wages), ~Exists(reports), ~Exists(issues))


def _product_scopes(product_line_ids):
    """{任务单行: {车缝能做的部位: 数量}}；不在里面的没有外发，全归车缝自己算。"""
    outsourced, kept = defaultdict(set), defaultdict(dict)
    plans = {}
    for pk, product_id, assignment in _sewing_plans().filter(product_line_id__in=product_line_ids).values_list(
            'pk', 'product_line_id', 'source_snapshot__sewing_part_assignments'):
        if assignment is None:  # 没有部位分工的旧单，车缝照原来的办
            continue
        plans[pk] = product_id
        kept[product_id].update({row['component_identity']: row['quantity'] for row in assignment['internal']})
    for order_id, part in TubeOutsourcingLine.objects.filter(order_id__in=plans).values_list('order_id', 'component_identity'):
        outsourced[plans[order_id]].add(str(part))
    if not outsourced:
        return {}
    parts = _current_parts(outsourced)
    scopes = {}
    for product_id, taken in outsourced.items():
        scope = dict(kept[product_id])
        for line in parts.get(product_id, []):
            identity = str(line.component_identity)
            if identity in taken or identity in scope:
                continue
            try:
                scope[identity] = required_component_quantity(line)
            except ValidationError:  # BOM 还没填每件几个，填好才能做
                continue
        scopes[product_id] = scope
    return scopes


def sewing_part_scopes(schedule_product_ids):
    """{排产产品: 车缝能做的部位和数量}；None 是没有外发，{} 是全外发了。"""
    products = dict(ProductionScheduleProduct.objects.filter(pk__in=schedule_product_ids).values_list('pk', 'product_line_id'))
    scopes = _product_scopes(set(products.values())) if products else {}
    return {pk: scopes.get(product_line_id) for pk, product_line_id in products.items()}


def sewing_part_scope(schedule_product_id=None, *, product_line_id=None):
    if product_line_id is None:
        scopes = sewing_part_scopes([schedule_product_id])
    else:
        scopes = _product_scopes([product_line_id])
    return next(iter(scopes.values()), None)
