"""D2来源和保存结果；只使用外发操作本身的数据权限。"""
import re
from collections import defaultdict
from types import SimpleNamespace

from django.conf import settings
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.access_control.resource_scopes import filter_crafts, require_craft
from apps.access_control.module_operations import CUT_PIECE_PRINTING, DISPATCH_CUT_PIECES, PICKUP_PRINTED_PIECES
from apps.access_control.module_policy import has_permission
from apps.access_control.role_policy import role_scopes
from apps.boms.models import Bom, BomStatus
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.inventory.models import WarehouseZone
from apps.inventory.public_stock_mode import public_flow_enabled
from apps.inventory.public_stock_services import raw_pipe_warehouse_filter
from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
from apps.production_tasks.selectors import production_task_product_image
from apps.sales_orders.presentation import specification_display
from apps.workshop_config.models import Craft

from .models import OutsourcingFactory, TubeOutsourcingOrder, TubeSourceKind
from .selectors import outsourcing_source_schedules
from .tube_prices import line_area_data, line_price_data, planned_amount, total_area
from .component_source_snapshots import frozen_component_source_materials
from .tube_kinds import CUTTING_SOURCES, CUTTING_CRAFT_CODES, CUTTING_FIELDS, DIRECT_SOURCES, output_unit, source_category, display_operations


VIEW_PERMISSION = 'outsourcing.view_outsourcingorder'
CREATE_PERMISSION = 'outsourcing.add_outsourcingorder'
DISPATCH_PERMISSION = 'outsourcing.confirm_dispatch_outsourcingorder'
CANCEL_PERMISSION = 'outsourcing.cancel_outsourcingorder'
RETURN_PERMISSION = 'outsourcing.confirm_return_outsourcingorder'
PICKUP_PERMISSION = PICKUP_PRINTED_PIECES
CUT_DISPATCH_PERMISSION = DISPATCH_CUT_PIECES
SOURCE_LABELS = {'RAW_PIPE': '原材料', 'PUBLIC_SEMI': '未喷塑半成品', 'METAL': '未入库半成品',
                 'PUBLIC_CUTTING': '已入库裁片半成品', 'SEWING': '未入库车缝完成件',
                 'CUTTING': '车间裁片直发', 'PUBLIC_PIECE': '裁片库存', 'PUBLIC_PART': '车缝部位库存',
                 'PROCESSOR': '加工点发出'}


def require_tube_feature():
    if not getattr(settings, 'TUBE_OUTSOURCING_ENABLED', False):
        raise NotFound('外发单保存入口尚未启用。')
    if not public_flow_enabled():
        raise Conflict('外发单保存须使用已启用的公共库存模式。')


def powder_crafts(request, permission=VIEW_PERMISSION, *, category='tube'):
    if permission == CUT_PIECE_PRINTING:
        return Craft.objects.filter(craft_type='EXTERNAL', status='ACTIVE', outsourcing_code='SCREEN_PRINTING')
    codes = CUTTING_CRAFT_CODES if category == 'cutting' else {'POWDER_COATING'}
    if category == 'all':
        codes = codes | CUTTING_CRAFT_CODES
    return filter_crafts(Craft.objects.filter(craft_type='EXTERNAL', status='ACTIVE',
        outsourcing_code__in=codes), request, permission, 'pk')


def visible_products(request, permission=VIEW_PERMISSION, *, category='tube', crafts=None):
    queryset = ProductionScheduleProduct.objects.filter(schedule__record_status='ACTIVE', removed_at__isnull=True,
        product_line__production_task__archived_at__isnull=True
    ).select_related('schedule__production_task', 'product_line__unit', 'unit',
        'product_line__production_task', 'product_line__image_file',
        'product_line__sales_order_delivery_batch_line__sales_order_line__product_image'
    ).prefetch_related('product_line__images__image_file').order_by('schedule_id', 'line_number', 'pk')
    if permission == CUT_PIECE_PRINTING:
        return queryset.filter(product_line_id__in=printing_product_lines(request).values('pk'))
    if crafts is None:
        crafts = powder_crafts(request, permission, category=category)
    links = ProductionScheduleProductCraft.objects.filter(craft__in=crafts,
                                                          craft_type_snapshot='EXTERNAL', removed_at__isnull=True)
    queryset = queryset.filter(pk__in=links.values('schedule_product_id'))
    schedules = outsourcing_source_schedules(request, permission=permission)
    from .source_access import filter_source_products
    return filter_source_products(queryset.filter(schedule__in=schedules), request, permission)


def followed_printing_scope(queryset, request, task_field):
    if not has_permission(request, CUT_PIECE_PRINTING):
        return queryset.none()
    if request.user.is_superuser or role_scopes(request, CUT_PIECE_PRINTING) & {'MODULE', 'ALL'}:
        return queryset
    return queryset.filter(**{f'{task_field}__followers': request.employee}).distinct()


def printing_product_lines(request):
    from apps.boms.models import BomLine
    from apps.production_tasks.models import ProductionTaskProduct
    latest_bom = Bom.objects.filter(product_line_id=OuterRef('pk'), archived_at__isnull=True).order_by('-version_number', '-pk')
    piece_boms = BomLine.objects.filter(component_kind='CUT_PIECE', section__bom__status='VERIFIED').values('section__bom_id')
    lines = ProductionTaskProduct.objects.filter(production_task__archived_at__isnull=True,
        production_task__status__in=['READY', 'IN_PRODUCTION']).alias(print_bom_id=Subquery(latest_bom.values('pk')[:1])
        ).filter(print_bom_id__in=piece_boms).select_related('production_task', 'unit', 'image_file',
        'sales_order_delivery_batch_line__sales_order_line__product_image').prefetch_related('images__image_file',
        Prefetch('schedule_products', queryset=ProductionScheduleProduct.objects.filter(removed_at__isnull=True,
            schedule__record_status='ACTIVE').select_related('schedule'), to_attr='active_print_schedules')
        ).order_by('production_task__task_number', 'line_number', 'pk')
    return followed_printing_scope(lines, request, 'production_task')


def printing_source(request, data):
    lines = printing_product_lines(request)
    if data.get('product_line_id'):
        lines = lines.filter(pk=data['product_line_id'])
    schedule_id = data.get('schedule_product_id')
    if schedule_id:
        lines = lines.filter(schedule_products__pk=schedule_id, schedule_products__removed_at__isnull=True,
                             schedule_products__schedule__record_status='ACTIVE')
    line = get_object_or_404(lines)
    schedules = line.active_print_schedules
    if schedule_id:
        schedule = next((product for product in schedules if product.pk == schedule_id), None)
        if schedule is None:
            raise NotFound('所选排产已变更，请重新选择产品。')
    else:
        schedule = schedules[0] if len(schedules) == 1 else None
    craft = powder_crafts(request, CUT_PIECE_PRINTING).filter(pk=data['craft_id']).first()
    if not craft:
        raise ValidationError({'craft_id': '请选择已启用的丝印外协工艺。'})
    return line, schedule, craft


def source_product(request, schedule_product_id, permission=VIEW_PERMISSION, *, source_kind='RAW_PIPE', craft_id=None):
    from .source_access import require_source
    require_source(request, permission, source_kind)
    category = source_category(source_kind)
    product = get_object_or_404(visible_products(request, permission, category=category), pk=schedule_product_id)
    from .source_access import require_source_product
    require_source_product(request, permission, source_kind, product)
    active_count = ProductionScheduleProduct.objects.filter(product_line_id=product.product_line_id,
        removed_at__isnull=True, schedule__record_status='ACTIVE').count()
    _require_open_schedule(product, active_count)
    links_query = product.crafts.filter(removed_at__isnull=True, craft_type_snapshot='EXTERNAL',
        craft__in=powder_crafts(request, permission, category=category))
    if category == 'cutting' and not craft_id:
        raise ValidationError({'craft_id': '裁片外发请选择刺绣、丝印、裁剪或车缝工艺。'})
    if craft_id:
        links_query = links_query.filter(craft_id=craft_id)
    return product, _only_craft(request, permission, list(links_query.select_related('craft')))


def _require_open_schedule(product, active_count):
    if active_count != 1:
        raise ValidationError({'schedule_product_id': '同一产品存在多个有效排产，请先整理为唯一有效计划。'})
    if product.schedule.production_task.status not in {'READY', 'IN_PRODUCTION'}:
        raise ValidationError({'schedule_product_id': '当前生产任务状态不能新建外发单。'})


def _only_craft(request, permission, links):
    if len(links) != 1:
        raise ValidationError({'schedule_product_id': '未找到所选有效外发工艺，请先完善计划。'})
    require_craft(request, permission, links[0].craft_id)
    return links[0].craft


def source_products(request, schedule_product_ids, permission, *, source_kind, craft_id):
    """一次查几款，口径同 source_product：{排产产品编号: (产品, 工艺)}，办不了的那一款是它的错误。查几次不随款数变。"""
    from .source_access import require_source, require_source_product
    require_source(request, permission, source_kind)
    category = source_category(source_kind)
    products = {product.pk: product for product in
                visible_products(request, permission, category=category).filter(pk__in=schedule_product_ids)}
    active = dict(ProductionScheduleProduct.objects.filter(removed_at__isnull=True, schedule__record_status='ACTIVE',
        product_line_id__in=[product.product_line_id for product in products.values()]
    ).order_by().values_list('product_line_id').annotate(Count('pk')))
    links = defaultdict(list)
    for link in ProductionScheduleProductCraft.objects.filter(schedule_product_id__in=products, removed_at__isnull=True, craft_id=craft_id,
            craft_type_snapshot='EXTERNAL', craft__in=powder_crafts(request, permission, category=category)).select_related('craft'):
        links[link.schedule_product_id].append(link)
    result = {}
    for pk in schedule_product_ids:
        try:
            product = products.get(pk)
            if product is None:
                raise NotFound('排产已变更，请在电脑上核对。')
            require_source_product(request, permission, source_kind, product)
            _require_open_schedule(product, active[product.product_line_id])
            result[pk] = product, _only_craft(request, permission, links[pk])
        except APIException as error:
            result[pk] = error
    return result


def source_zone(source_kind, zone_id):
    if source_kind in DIRECT_SOURCES:
        if zone_id:
            raise ValidationError({'zone_id': '未入库半成品不从仓库库存选择库区。'})
        return None
    if not zone_id:
        raise ValidationError({'zone_id': '请选择来源仓库和库区。'})
    warehouse_type = 'MATERIAL' if source_kind == TubeSourceKind.RAW_PIPE else 'SEMI_FINISHED'
    locations = Q(warehouse__warehouse_type=warehouse_type)
    if source_kind == TubeSourceKind.PUBLIC_SEMI:
        locations |= raw_pipe_warehouse_filter()
    zone = WarehouseZone.objects.select_related('warehouse').filter(
        locations, pk=zone_id, status='ACTIVE', warehouse__status='ACTIVE').first()
    if zone is None:
        raise ValidationError({'zone_id': '来源库区已停用或与所选材料来源不符。'})
    return zone


def source_factories(request, craft=None, permission=VIEW_PERMISSION, *, category='tube'):
    if craft is not None and craft.outsourcing_code in CUTTING_CRAFT_CODES:
        category = 'cutting'
    crafts = powder_crafts(request, permission, category=category)
    if craft is not None:
        crafts = crafts.filter(pk=craft.pk)
    return OutsourcingFactory.objects.filter(status='ACTIVE', craft_links__craft__in=crafts).distinct().order_by('name', 'pk')


def source_factory_options(request, craft=None, permission=VIEW_PERMISSION, *, category='tube'):
    factories = source_factories(request, craft, permission, category=category)
    return [{'id': str(factory_id), 'name': name, 'remark': remark}
            for factory_id, name, remark in factories.values_list('id', 'name', 'remark')]


def product_summary(product, *, product_line=None):
    line = product_line if product_line is not None else product.product_line
    task = line.production_task
    return {'schedule_product_id': str(product.pk) if product else None, 'product_line_id': str(line.pk),
        'task_id': str(task.pk), 'task_number': task.task_number, 'order_number': task.order_number,
        'schedule_number': product.schedule.schedule_number if product else '', 'product_number': line.product_number_snapshot,
        'item_number': line.item_number_snapshot, 'product_name': line.product_name_snapshot,
        'quantity': str(line.quantity), 'unit': line.unit.unit_name, 'color': line.color_name_snapshot}


def powder_stock_fields(identity):
    frozen = (identity or {}).get('identity_snapshot') or {}
    if frozen.get('semi_kind') != 'PIPE' or frozen.get('completed_craft', {}).get('code') != 'POWDER_COATING':
        return {}
    fields = [frozen.get(k) for k in ('material', 'tube_shape', 'tube_diameter', 'hardness')]
    return {'powder_stock_key': identity['identity_key'],
            'powder_specification': ' '.join(str(v) for v in fields if v)}


def product_color_display(line, bom=None):
    name = line.color_name_snapshot or line.customer_color_snapshot
    code = line.color_code_snapshot
    if bom is None and line.latest_option_boms:
        bom = line.latest_option_boms[0]
    if bom and bom.status == BomStatus.VERIFIED and (bom.product_color_name_snapshot or bom.product_color_code_snapshot):
        name, code = bom.product_color_name_snapshot, bom.product_color_code_snapshot
    name, code = name.strip(), code.strip()
    # 导入资料常把潘通号和中文色名写在同一个名称字段。
    pantone = re.fullmatch(r'(?:潘通(?:色号|色卡)?|PANTONE)\s*[:：]?\s*(\d+(?:-\d+)?)\s*(TCX|TPG|TPX|C|U)?\s*(.*)',
        name, re.IGNORECASE)
    if pantone:
        number, suffix, color = pantone.groups()
        embedded_code = number + (suffix or '').upper()
        if not code or code.upper() == embedded_code:
            name, code = color.strip(), embedded_code
    if code and name and not re.search(rf'(?<![a-z0-9_-]){re.escape(code)}(?![a-z0-9_-])', name, re.IGNORECASE):
        return f'{name}（{code}）'
    return name or code


def product_display(product, *, printing=False, product_line=None):
    line = product_line if product_line is not None else product.product_line
    image = production_task_product_image(line)
    if image is not None and not image.content_type.startswith('image/'):
        image = None
    return {'specification': line.specification_snapshot,
        'specification_display': specification_display(SimpleNamespace(
            specification_snapshot=line.specification_snapshot,
            customer_specification_snapshot=line.customer_specification_snapshot,
            color_snapshot=line.color_name_snapshot, customer_color_snapshot=line.customer_color_snapshot,
            material_snapshot=line.material_snapshot)),
        'material': line.material_snapshot, 'image_file_id': str(image.pk) if image else None,
        'image_url': (reverse('cut-piece-printing-line-image', kwargs={'product_line_id': line.pk, 'file_id': image.pk})
            if printing else reverse('tube-outsourcing-order-product-image',
                kwargs={'schedule_product_id': product.pk, 'file_id': image.pk})) if image else ''}


def tube_options(request, *, category='tube', permission=VIEW_PERMISSION, for_creation=False):
    printing = permission == CUT_PIECE_PRINTING
    if category not in ({'screen_printing'} if printing else {'tube', 'cutting'}):
        raise ValidationError({'category': '外发类别只能是管材或裁片。'})
    tasks = {}
    seen_products = set()
    crafts = powder_crafts(request, permission, category=category)
    if for_creation:
        entry_craft = {'tube': 'POWDER_COATING', 'cutting': 'SEWING', 'screen_printing': 'SCREEN_PRINTING'}[category]
        crafts = crafts.filter(outsourcing_code=entry_craft)
        # 保存时按任务产品及工艺查重，已完成的总单也占用该组合。车缝按部位查，见 creatable_bom_products。
        planned_products = TubeOutsourcingOrder.objects.none().values('product_line_id') if category == 'cutting' else (
            TubeOutsourcingOrder.objects.filter(is_plan=True, craft__in=crafts).exclude(status='CANCELLED').values('product_line_id'))
    printing_craft_ids = [str(craft.pk) for craft in crafts] if printing else []
    latest_bom = Bom.objects.filter(archived_at__isnull=True).only('product_line_id', 'status',
        'order_quantity', 'product_color_name_snapshot', 'product_color_code_snapshot').order_by('-version_number', '-pk')[:1]
    option_boms = Prefetch('boms' if printing else 'product_line__boms', queryset=latest_bom, to_attr='latest_option_boms')
    if printing:
        lines = printing_product_lines(request)
        if for_creation:
            lines = lines.exclude(pk__in=planned_products) if printing_craft_ids else lines.none()
        candidates = ((line, line.active_print_schedules[0] if len(line.active_print_schedules) == 1 else None)
                      for line in lines.prefetch_related(option_boms))
    else:
        products = visible_products(request, permission, category=category, crafts=crafts).prefetch_related(option_boms)
        if for_creation:
            other_schedules = ProductionScheduleProduct.objects.filter(product_line_id=OuterRef('product_line_id'),
                removed_at__isnull=True, schedule__record_status='ACTIVE').exclude(pk=OuterRef('pk'))
            products = products.exclude(product_line_id__in=planned_products).filter(~Exists(other_schedules),
                product_line__production_task__status__in=['READY', 'IN_PRODUCTION'])
        elif category == 'cutting':
            visible = TubeOutsourcingOrder.objects.none()
            if has_permission(request, VIEW_PERMISSION):
                visible = filter_crafts(saved_orders_for_permission(request), request, VIEW_PERMISSION)
            plans = TubeOutsourcingOrder.objects.filter(is_plan=True, craft__outsourcing_code='SEWING').exclude(
                status='CANCELLED').select_related('sewing_group').only(
                    'product_line_id', 'order_number', 'sewing_group__order_number').annotate(
                    can_view=Exists(visible.filter(pk=OuterRef('pk'))))
            products = products.prefetch_related(Prefetch('product_line__tube_outsourcing_orders', queryset=plans,
                to_attr='active_sewing_plans'))
        candidates = ((product.product_line, product) for product in products)
    if for_creation:
        from .plan_creation_candidates import creatable_bom_products
        candidates = list(candidates)
        available_products = creatable_bom_products(candidates, next(iter(crafts), None))
    for line, product in candidates:
        if for_creation and line.pk not in available_products:
            continue
        if line.production_task.status not in {'READY', 'IN_PRODUCTION'}:
            continue
        if line.pk in seen_products:
            continue
        seen_products.add(line.pk)
        row = product_summary(product, product_line=line)
        task = tasks.setdefault(row['task_id'], {'id': row['task_id'], 'task_number': row['task_number'],
                                                'order_number': row['order_number'], 'products': []})
        option = {'id': row['product_line_id'], 'line_number': line.line_number,
            'product_color_display': product_color_display(line), **{key: row[key] for key in (
            'schedule_product_id', 'schedule_number', 'product_number', 'item_number', 'product_name',
            'quantity', 'unit', 'color')}, **product_display(product, printing=printing, product_line=line),
            'craft_ids': printing_craft_ids if printing else [str(value) for value in product.crafts.filter(removed_at__isnull=True,
                craft_type_snapshot='EXTERNAL', craft__in=crafts).values_list('craft_id', flat=True)]}
        if category == 'cutting' and not for_creation:
            option['active_sewing_plan'] = None
            if line.active_sewing_plans:
                plan = line.active_sewing_plans[0]
                option['active_sewing_plan'] = {'id': str(plan.pk) if plan.can_view else None,
                    'order_number': plan.public_order_number if plan.can_view else None}
        task['products'].append(option)
    zones = WarehouseZone.objects.filter(status='ACTIVE', warehouse__status='ACTIVE',
        warehouse__warehouse_type__in=['MATERIAL', 'SEMI_FINISHED']).select_related('warehouse').order_by('warehouse_id', 'zone_name', 'pk')
    kinds = ([TubeSourceKind.CUTTING, TubeSourceKind.PUBLIC_PIECE, TubeSourceKind.PUBLIC_PART,
              TubeSourceKind.SEWING, TubeSourceKind.PUBLIC_CUTTING] if category == 'cutting' else
             [TubeSourceKind.RAW_PIPE, TubeSourceKind.PUBLIC_SEMI, TubeSourceKind.METAL])
    from .source_access import allowed_source_kinds
    kinds = [] if printing else [kind for kind in kinds if kind in allowed_source_kinds(request, permission)]
    return {'category': category, 'crafts': [{'id': str(craft.pk), 'name': craft.name,
        'outsourcing_code': craft.outsourcing_code} for craft in crafts],
        'tasks': list(tasks.values()), 'factories': source_factory_options(request, permission=permission, category=category),
        'zones': [{'id': str(zone.pk), 'name': zone.zone_name,
        'warehouse_id': str(zone.warehouse_id), 'warehouse_name': zone.warehouse.warehouse_name,
        'warehouse_type': zone.warehouse.warehouse_type} for zone in ([] if printing else zones)],
        'source_kinds': [{'value': value, 'label': SOURCE_LABELS[value]} for value in kinds]}


def saved_orders_for_permission(request, permission=VIEW_PERMISSION):
    from apps.access_control.resource_scopes import craft_access_union, has_resource_grant
    from apps.production_scheduling.selectors import accessible_production_schedules
    # 已保存单按自身冻结工艺鉴权，不能因当前计划移除工艺/产品而失去取消或回查入口。
    # 与既有外发单相同：新工艺范围只授权对应原单，旧权限仍受旧任务可见范围约束。
    queryset = TubeOutsourcingOrder.objects.all()
    if permission == CUT_PIECE_PRINTING:
        printing = queryset.filter(Q(is_plan=True) | Q(plan__source_snapshot__screen_print_pieces=True),
            craft__outsourcing_code='SCREEN_PRINTING', source_snapshot__screen_print_pieces=True)
        return followed_printing_scope(printing, request, 'product_line__production_task')
    if permission in {PICKUP_PERMISSION, CUT_DISPATCH_PERMISSION}:
        if not has_permission(request, permission):
            return queryset.none()
        reach = Q(craft__outsourcing_code='SEWING', source_snapshot__sewing_inputs=True)
        if permission == PICKUP_PERMISSION:  # 拉货有两头：车缝单是送到哪，丝印单是从哪拉
            reach |= Q(craft__outsourcing_code='SCREEN_PRINTING', source_snapshot__screen_print_pieces=True)
        return queryset.filter(reach, is_plan=True)
    if permission not in {DISPATCH_PERMISSION, RETURN_PERMISSION} and not request.user.is_superuser:
        queryset = queryset.exclude(source_snapshot__contains={'screen_print_pieces': True})
    legacy = queryset.filter(schedule_product__schedule_id__in=accessible_production_schedules(request).values('id'))
    from apps.access_control.resource_scopes import enforcing
    from .source_access import scoped_tube_orders
    if enforcing(request, permission):
        return scoped_tube_orders(queryset, request, permission, legacy)
    return (craft_access_union(queryset, legacy, request, permission)
               if has_resource_grant(request, permission, 'CRAFT') else filter_crafts(legacy, request, permission))


def require_saved_order_access(request, order, permission=VIEW_PERMISSION):
    if permission != CUT_PIECE_PRINTING:
        require_craft(request, permission, order.craft_id)
    get_object_or_404(saved_orders_for_permission(request, permission), pk=order.pk)


def _saved_pieces_per_product(order, line, snapshot):
    if 'pieces_per_product' in snapshot or order.source_kind in CUTTING_SOURCES or not line.bom_line_id:
        return snapshot.get('pieces_per_product')
    # 旧喷塑单漏存单耗，只能使用建单以来未改动的原 BOM 明细。
    original = line.bom_line
    if (original.section.bom_id == order.bom_id and original.component_identity == line.component_identity
            and original.updated_at <= order.created_at):
        return original.pieces_per_product
    return None


def saved_order_data(order, *, created=False, request=None, action_record=None, include_metal_basis=True,
                     group_permission=VIEW_PERMISSION):
    include_metal_basis = include_metal_basis and not order.is_plan and not order.plan_id
    from decimal import Decimal, InvalidOperation
    from apps.access_control import module_policy
    from rest_framework.exceptions import APIException
    from apps.inventory.tube_processing_services import metal_component_limits
    basis = metal_component_limits(order.product_line) if order.source_kind == 'METAL' and include_metal_basis and order.status != 'COMPLETED' else None
    if order.source_kind == 'SEWING' and include_metal_basis and order.status != 'COMPLETED':
        from apps.inventory.sewing_processing_services import sewing_component_limits
        basis = sewing_component_limits(order.product_line)
    actions = {row.kind: row for row in order.actions.all()}
    dispatch, cancel = actions.get('DISPATCH'), actions.get('CANCEL')
    permissions = {'can_dispatch': False, 'can_cancel': False}
    if request is not None and order.status == 'PENDING_DISPATCH':
        for field, permission in [('can_dispatch', DISPATCH_PERMISSION), ('can_cancel', CANCEL_PERMISSION)]:
            if module_policy.has_permission(request, permission):
                try:
                    require_saved_order_access(request, order, permission)
                except (APIException, Http404):  # 这一项权限管不到本单，按没有算
                    continue
                permissions[field] = True
    lines, total_quantity, total_stock, total_meters = [], 0, 0, Decimal('0')
    input_batch = bool(order.plan_id and order.source_snapshot.get('sewing_inputs'))
    default_return = order.plan.expected_return_date if order.plan_id else order.expected_return_date
    order_lines = list(order.inputs.select_related('parent_line') if input_batch else order.lines.all())
    for line in order_lines:
        snapshot = line.snapshot if isinstance(line.snapshot, dict) else {}
        output_identity = snapshot.get('public_output_identity')
        output_snapshot = output_identity.get('identity_snapshot') if isinstance(output_identity, dict) else None
        tube_diameter = output_snapshot.get('tube_diameter') if isinstance(output_snapshot, dict) else None
        pieces_per_product = _saved_pieces_per_product(order, line, snapshot)
        meters = snapshot.get('meters')
        component = basis['components'].get(str(line.component_identity)) if basis else None
        lines.append({'id': str(line.pk), 'component_identity': str(line.component_identity),
            **powder_stock_fields(output_identity),
            'expected_return_date': str((line.parent_line.expected_return_date if input_batch else line.expected_return_date)
                or default_return),
            'input_material_catalog_id': str(line.input_material_catalog_id) if getattr(line, 'input_material_catalog_id', None) else None,
            'output_material_catalog_id': str(line.output_material_catalog_id) if getattr(line, 'output_material_catalog_id', None) else None,
            'input_material_selection_snapshot': getattr(line, 'input_material_selection_snapshot', {}),
            'output_material_selection_snapshot': getattr(line, 'output_material_selection_snapshot', {}),
            'component_material_selection_snapshot': snapshot.get('component_material_selection_snapshot', {}),
            'component_source_materials': frozen_component_source_materials(snapshot, line.input_identity),
            **({'price_unit': 'PIECE', 'unit_area_sqm': None, 'line_area_sqm': None,
                'unit_price': None, 'planned_amount': None} if input_batch else {**line_area_data(line), **line_price_data(line)}),
            **{key: snapshot.get(key) for key in CUTTING_FIELDS},
            **({'parent_name': snapshot.get('parent_name', '')} if snapshot.get('screen_print_pieces') else {}),
            'part_name': snapshot.get('part_name', ''), 'factory_id': str(line.factory_id),
            'factory_name': snapshot.get('factory_name', ''), 'quantity': str(line.quantity),
            'stock_quantity': str(line.stock_quantity) if line.stock_quantity is not None else None,
            'meters': str(meters) if meters is not None else None,
            **{key: snapshot.get(key) for key in ('material', 'specification', 'thickness',
                'cutting_length_mm', 'raw_color', 'spray_color', 'order_required', 'pieces_per_bar', 'raw_bar_length_m')},
            'pieces_per_product': str(pieces_per_product) if pieces_per_product is not None else None,
            'tube_diameter': str(tube_diameter) if tube_diameter is not None else None,
            'current_reported_minimum': str(component['allowance']['reported_minimum'])
                if component and component['basis_ready'] else None,
            'report_as_of': basis['as_of'] if basis else None,
            'operations': display_operations(order.source_kind, component['operations']) if component else [],
            'basis_blockers': component['blockers'] if component else (['当前BOM已不包含该部位。'] if basis else [])})
        total_quantity += line.quantity
        total_stock += line.stock_quantity or 0
        try:
            meter_value = Decimal(str(meters or 0))
            if meter_value.is_finite():
                total_meters += meter_value
        except (InvalidOperation, TypeError, ValueError, ArithmeticError):
            pass  # 只读详情保留原值；动作门禁会阻断不完整换算凭证。
    summary = product_summary(order.schedule_product, product_line=order.product_line)
    task_order_number = summary.pop('order_number')
    from .tube_materials import material_data
    result = {**summary, 'task_order_number': task_order_number,
        'part_flow': bool(order.source_snapshot.get('part_flow')),
        'sewing_inputs': bool(order.source_snapshot.get('sewing_inputs')),
        'fees_deferred': bool(order.source_snapshot.get('fees_deferred')),
        'billing_basis': order.source_snapshot.get('billing_basis'),
        'id': str(order.pk), 'order_number': order.public_order_number, 'status': order.status,
        'is_plan': order.is_plan, 'plan_id': str(order.plan_id) if order.plan_id else None,
        'version': order.version, 'etag': etag_for_instance(order), 'created': created,
        'client_request_id': str(order.client_request_id), 'source_kind': order.source_kind,
        'source_label': SOURCE_LABELS[order.source_kind], 'zone_id': str(order.zone_id) if order.zone_id else None,
        'zone_name': order.zone.zone_name if order.zone_id else '',
        'warehouse_name': order.zone.warehouse.warehouse_name if order.zone_id else '',
        'craft_name': order.craft.name, 'craft_id': str(order.craft_id), 'remark': order.remark,
        'category': source_category(order.source_kind), 'output_unit': output_unit(order.source_kind),
        'material_category': '辅料' if order.source_kind in CUTTING_SOURCES else '五金',
        'created_at': order.created_at.isoformat(), 'created_by_name': order.created_by_employee.display_name,
        'updated_at': order.updated_at.isoformat(),
        'planned_quantity': str(order.schedule_product.planned_quantity if order.schedule_product_id else order.product_line.quantity),
        'specification': order.product_line.specification_snapshot, 'material': order.product_line.material_snapshot,
        'actual_dispatch_date': str(dispatch.actual_dispatch_date) if dispatch else None,
        'dispatched_at': dispatch.created_at.isoformat() if dispatch else None,
        'dispatched_by_name': dispatch.actor_employee.display_name if dispatch else '',
        'cancelled_at': cancel.created_at.isoformat() if cancel else None,
        'cancelled_by_name': cancel.actor_employee.display_name if cancel else '',
        'cancel_remark': cancel.remark if cancel else '', 'permissions': permissions,
        'planned_dispatch_date': str(order.planned_dispatch_date), 'expected_return_date': str(order.expected_return_date),
        'total_quantity': str(total_quantity), 'total_stock_quantity': None if order.source_kind in DIRECT_SOURCES else str(total_stock),
        'total_meters': format(total_meters, '.2f') if order.source_kind == 'RAW_PIPE' else None, 'lines': lines,
        'total_area_sqm': None if input_batch else total_area(order_lines),
        'planned_amount': None if input_batch else planned_amount(order_lines),
        'materials': [{**material_data(value), 'unit_consumption': None} for value in order.materials.all()]}
    if action_record:
        result['action'] = {'id': str(action_record.pk), 'kind': action_record.kind,
            'client_request_id': str(action_record.client_request_id),
            'confirmed_at': action_record.created_at.isoformat(), 'actor_name': action_record.actor_employee.display_name}
    if result['part_flow']:
        units = {line.snapshot.get('unit') for line in order_lines}
        result['output_unit'] = next(iter(units)) if len(units) == 1 else ''
    if order.is_plan:
        from .plan_selectors import plan_detail_data
        result = plan_detail_data(order, result, request)
        if request is not None:
            from .sewing_groups import group_can_cancel, group_detail
            result.update(group_detail(order, request, permission=group_permission))
            if result['sewing_group_id'] and result['permissions']['can_cancel']:
                result['permissions']['can_cancel'] = group_can_cancel(order, request)
    return result


def tube_order_queryset():
    from .models import TubeOutsourcingAction, TubeOutsourcingLine
    return TubeOutsourcingOrder.objects.select_related('schedule_product__schedule', 'sewing_group',
        'product_line__production_task', 'product_line__unit', 'craft', 'zone__warehouse', 'created_by_employee')\
        .prefetch_related(Prefetch('lines', queryset=TubeOutsourcingLine.objects.select_related('bom_line__section')),
            'materials__order_line',
            Prefetch('actions', queryset=TubeOutsourcingAction.objects.select_related('actor_employee')))
