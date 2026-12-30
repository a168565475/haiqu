"""建单下拉只核对最新 BOM 的可加工部件，不使用仓库库存或车间报工。"""
from collections import Counter

from django.db.models import Exists, OuterRef, Prefetch, Q
from rest_framework.exceptions import ValidationError

from apps.boms.component_parts import required_component_quantity
from apps.boms.component_sources import component_source_materials
from apps.boms.models import BomLine
from apps.inventory.part_flow_receipts import component_stock_craft
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.tube_processing_quantities import TubeQuantityError, whole_pieces
from apps.reference_data.models import ProductionUnit

from .models import TubeOutsourcingInput


def creatable_bom_products(candidates, craft):
    boms = {bom.pk: line.pk for line, _ in candidates for bom in line.latest_option_boms
            if bom.status == 'VERIFIED' and bom.order_quantity == line.quantity}
    if not boms or not craft:
        return set()
    lines = BomLine.objects.filter(section__bom_id__in=boms)
    if craft.outsourcing_code == 'POWDER_COATING':
        from apps.inventory.tube_outsourcing_limits import tube_plan_has_parts
        profile_products = set(lines.filter(section__section_type='PROFILE', pieces_per_product__gt=0)
            .values_list('section__bom__product_line_id', flat=True))
        return {line.pk for line, product in candidates if line.pk in profile_products and tube_plan_has_parts(product)}

    printing = craft.outsourcing_code == 'SCREEN_PRINTING'
    if printing:
        sent = TubeOutsourcingInput.objects.filter(order__product_line_id=OuterRef('section__bom__product_line_id'),
            component_identity=OuterRef('component_identity'), order__status__in=['PROCESSING', 'COMPLETED'])
        lines = lines.filter(component_kind='CUT_PIECE').filter(~Exists(sent))
    else:
        # 建单入口有新版部位时走部位/裁片；旧版 BOM 走裁剪明细（套）。
        structured_products = set(BomLine.objects.filter(section__bom__product_line_id__in=boms.values(),
            section__bom__archived_at__isnull=True, component_kind='SEWN_PART')
            .values_list('section__bom__product_line_id', flat=True))
        lines = lines.filter(Q(component_kind='SEWN_PART') | (
            Q(section__section_type='FABRIC', section__title='裁剪明细')
            & ~Q(section__bom__product_line_id__in=structured_products)))
        pieces = BomLine.objects.select_related('section', 'parent_part', 'fabric_source_line__section')
        lines = lines.prefetch_related(Prefetch('cut_pieces', queryset=pieces))
    lines = list(lines.select_related('section__bom', 'parent_part', 'fabric_source_line__section'))
    if not printing:
        from .sewing_assignments import outsourceable_sewing_products, taken_sewing_parts
        free, taken = outsourceable_sewing_products(boms.values()), taken_sewing_parts(boms.values())
        lines = [line for line in lines if boms[line.section.bom_id] in free
                 and not (line.component_kind and str(line.component_identity) in taken[boms[line.section.bom_id]])]
    legacy_keys = Counter((line.section.bom_id, line.component_identity) for line in lines if not line.component_kind)
    duplicate_boms = {bom_id for (bom_id, _), count in legacy_keys.items() if count > 1}
    units = {unit.unit_name: unit for unit in ProductionUnit.objects.filter(status='ACTIVE', archived_at__isnull=True)}
    try:
        cutting = component_stock_craft('CUTTING')
    except ValidationError:
        cutting = None
    available = set()
    for line in lines:
        bom = line.section.bom
        product_id = boms[bom.pk]
        if product_id in available or bom.pk in duplicate_boms:
            continue
        if _can_plan_fabric_line(line, bom.order_quantity, craft, cutting, units):
            available.add(product_id)
    return available


def _can_plan_fabric_line(line, order_quantity, craft, cutting, units):
    try:
        if not line.component_kind:
            if '套' not in units or not line.cutting_sets_per_product:
                return False
            build_semi_finished_identity(bom_line=line, completed_craft=craft, unit=units['套'])
            return whole_pieces(order_quantity * line.cutting_sets_per_product) > 0
        if not cutting or line.unit not in units:
            return False
        required_component_quantity(line, order_quantity)
        component_source_materials(line)
        build_semi_finished_identity(bom_line=line, completed_craft=craft, unit=units[line.unit])
        if line.component_kind == 'CUT_PIECE':
            build_semi_finished_identity(bom_line=line, completed_craft=cutting, unit=units[line.unit])
            return True
        for piece in line.cut_pieces.all():
            if piece.unit not in units:
                return False
            required_component_quantity(piece, order_quantity)
            component_source_materials(piece)
            build_semi_finished_identity(bom_line=piece, completed_craft=cutting, unit=units[piece.unit])
        return True
    except (ValidationError, TubeQuantityError):
        return False
