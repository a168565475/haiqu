"""该开还没开丝印外发单的任务。"""
from django.db.models import Exists, OuterRef

from apps.boms.models import Bom, BomLine
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft

from .models import TubeOutsourcingInput, TubeOutsourcingOrder
from .sewing_workbench import unordered_rows
from .tube_selectors import printing_product_lines


def unordered_printing_tasks(request, today):
    """排产写了外发丝印、还没有丝印单的任务；本人能开哪些，就列哪些。

    丝印在车缝前做：裁片都已经发去车缝的，不能再安排丝印，不列。
    """
    crafts = ProductionScheduleProductCraft.objects.filter(
        schedule_product_id=OuterRef('pk'), removed_at__isnull=True, craft_type_snapshot='EXTERNAL',
        craft__outsourcing_code='SCREEN_PRINTING')
    ordered = TubeOutsourcingOrder.objects.filter(
        product_line_id=OuterRef('product_line_id'), is_plan=True, craft__outsourcing_code='SCREEN_PRINTING',
    ).exclude(status='CANCELLED')
    sent = TubeOutsourcingInput.objects.filter(
        order__product_line_id=OuterRef('section__bom__product_line_id'), component_identity=OuterRef('component_identity'),
        order__status__in=('PROCESSING', 'COMPLETED'))
    newer = Bom.objects.filter(product_line_id=OuterRef('section__bom__product_line_id'), archived_at__isnull=True,
                               version_number__gt=OuterRef('section__bom__version_number'))
    pieces = BomLine.objects.filter(
        ~Exists(sent), ~Exists(newer), section__bom__product_line_id=OuterRef('product_line_id'),
        section__bom__archived_at__isnull=True, section__bom__status='VERIFIED', component_kind='CUT_PIECE')
    return unordered_rows(ProductionScheduleProduct.objects.filter(
        Exists(crafts), ~Exists(ordered), Exists(pieces), removed_at__isnull=True, schedule__record_status='ACTIVE',
        product_line_id__in=printing_product_lines(request).order_by().values('pk')), today)
