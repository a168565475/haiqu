"""公共库存领料事务；不读采购批次，不切换委外或历史单据入口。"""

import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.db.models import Q, Sum
from rest_framework.exceptions import ValidationError

from apps.inventory.models import MaterialStockBalance, PublicStockBalance, WarehouseZone
from apps.inventory.public_stock_identity import build_pipe_stock_identity, validate_public_identity
from apps.inventory.public_bom_snapshot import freeze_bom_line
from apps.inventory.public_stock_mode import public_flow_enabled
from apps.inventory.public_stock_services import _lock_source, debit_public_stock, lock_public_stock_locations, stock_warehouse_filter
from apps.boms.material_attributes import bom_attribute_fields, merge_bom_attribute_fields
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct

from .models import (
    MaterialIssueLine, MaterialIssuePublicStockAllocation, OrderMaterialRequirement,
    OrderSemiFinishedRequirement,
)
from .material_flow import allocation_plan, pipe_line_snapshot, pipe_specs, sync_selected_pipes
from .public_semi_requirements import (
    build_public_semi_specs, legacy_pending_semi_quantities,
    public_semi_identity, sewing_print_limits, sync_public_semi_requirements,
)
from .requirements import build_requirement_specs, issue_raw_sources, sync_order_requirements
from .catalog_requirements import catalog_issue_line_values, sync_catalog_requirements
from .scopes import filter_blockers_for_scope, material_section_codes_for_issue


PUBLIC_MODE = "PUBLIC_V2"
ALLOCATION_NAMESPACE = uuid.UUID("8c3bcb42-e71a-4599-916c-613bc67cd728")


def _fail(code, detail, *, lines=None):
    from .services import MaterialIssueValidationError
    raise MaterialIssueValidationError({"detail": detail, "lines": lines or []}, code=code,
                                       meta={"retryable": True, "lines": lines or []})


def _json(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def _lines(issue):
    return list(issue.lines.select_related(
        "issue", "requirement__raw_material__unit", "requirement__raw_material__category",
        "raw_material__unit", "unit", "semi_requirement__unit", "semi_requirement__completed_craft",
        "semi_requirement__bom_line__section__bom",
    ).order_by("line_number", "id"))


def _identity(line):
    value = line.conversion_snapshot.get("public_identity")
    return validate_public_identity(value) if value else None


def _cutting_direct(line):
    return line.conversion_snapshot.get('source_kind') == 'CUTTING_DIRECT'


def _direct_available(line, *, exclude_issue_id=None):
    from apps.inventory.part_flow_quantities import first_output_available
    bom_line = line.semi_requirement.bom_line
    return first_output_available(line.issue.product_line_id, bom_line,
        bom_line.section.bom.order_quantity, exclude_issue_id=exclude_issue_id)


def _validate_direct_source(issue, requirement):
    from .scopes import issue_plan_category, semi_plan_category
    if (requirement is None or requirement.bom_line.component_kind != 'CUT_PIECE'
            or semi_plan_category(issue.workshop.name, issue_plan_category(issue)) != 'SEWING'):
        _fail('DIRECT_SOURCE_INVALID', '只有车缝计划的裁片可以从裁剪车间直接交接。')
    if requirement.identity_snapshot['completed_craft']['code'] != 'CUTTING':
        _fail('DIRECT_SOURCE_INVALID', '已安排丝印的裁片只能从仓库领取丝印完成的裁片。')


def _frozen_requirement_bom(requirement):
    source = requirement.contributions.filter(is_current=True).select_related(
        "bom_line__section").order_by("-created_at", "id").first()
    if source is None:
        _fail("SOURCE_CHANGED", "管材的 BOM 部位来源已失效。")
    return freeze_bom_line(source.bom_line)


def _pipe_bom_error(line, current_bom):
    frozen = line.conversion_snapshot.get("public_bom_snapshot")
    if frozen is None:
        return "该待审管材单缺少加工实物属性快照，请退回并刷新明细后重新提交。" if public_flow_enabled() else ""
    if frozen != current_bom:
        return "管材 BOM 实物属性已变化，请刷新明细后重新领料。"
    return ""


def _pool(line):
    identity = _identity(line)
    return (identity["stock_kind"], identity["identity_key"], identity["unit_id"]) if identity else (
        "OTHER", str(line.raw_material_id), str(line.unit_id),
    )


def _stock_quantity(line):
    if line.conversion_snapshot.get("kind") == "PIPE":
        return Decimal(allocation_plan(line.requested_quantity, line.conversion_snapshot)["bar_count"])
    return line.requested_quantity


def _issue_quantity(line, quantity):
    if line.conversion_snapshot.get("kind") == "PIPE":
        return quantity * Decimal(line.conversion_snapshot["pieces_per_bar"])
    return quantity


def _public_filter(identities):
    result = Q(pk__in=[])
    for identity in identities.values():
        current = Q(stock_kind=identity["stock_kind"], identity_key=identity["identity_key"],
                    unit_id=identity["unit_id"])
        if identity["stock_kind"] not in {"CATALOG_RAW", "CATALOG_SEMI"}:
            current &= Q(unit__unit_name=identity["identity_snapshot"]["unit_name"])
        if identity["stock_kind"] == "RAW_PIPE":
            current &= Q(raw_material_id=identity["raw_material_id"],
                         raw_bar_length_m=identity["raw_bar_length_m"],
                         raw_material__archived_at__isnull=True, raw_material__unit_id=identity["unit_id"],
                         raw_material__item_type="MATERIAL", raw_material__category__category_name="管材",
                         raw_material__category__status="ACTIVE", raw_material__category__archived_at__isnull=True)
        result |= current & stock_warehouse_filter(identity)
    return result


def _balances(identities):
    return PublicStockBalance.objects.filter(
        _public_filter(identities), quality="AVAILABLE", zone__status="ACTIVE",
        zone__warehouse__status="ACTIVE", unit__status="ACTIVE", unit__archived_at__isnull=True,
    ).select_related("zone__warehouse", "unit").order_by("zone_id", "id")


def public_ordinary_pending_quantities(raw_material_ids, *, exclude_issue_id=None):
    """普通原料继续共用原余额，预占量应统计所有订单的新旧待审单。"""
    rows = MaterialIssueLine.objects.filter(issue__status="PENDING_REVIEW", line_type="RAW",
        requirement__measurement_kind__in=["OTHER", "PACKAGING"], raw_material_id__in=raw_material_ids)
    if exclude_issue_id:
        rows = rows.exclude(issue_id=exclude_issue_id)
    return {(row["raw_material_id"], row["unit_id"]): row["total"] for row in rows.values(
        "raw_material_id", "unit_id").annotate(total=Sum("requested_quantity"))}


def public_issue_quantity_context(issue, *, exclude_issue_id=None, lines=None, exclude_tube_order_id=None):
    """一次读取全单公共余额和待审占用，供详情逐行复用。"""
    from .services import pending_issue_quantities
    lines = lines if lines is not None else _lines(issue)
    identities = {_pool(line): _identity(line) for line in lines if _identity(line)}
    balances = list(_balances(identities)) if identities else []
    stock, by_pool = defaultdict(Decimal), defaultdict(list)
    for balance in balances:
        key = (balance.stock_kind, balance.identity_key, str(balance.unit_id))
        stock[key] += balance.quantity
        by_pool[key].append(balance)
    ordinary = {(_pool(line)) for line in lines if not _identity(line)}
    raw_filter = Q(pk__in=[])
    for _, raw_id, unit_id in ordinary:
        raw_filter |= Q(raw_material_id=raw_id, unit_id=unit_id)
    if ordinary:
        rows = MaterialStockBalance.objects.filter(
            raw_filter, measurement_kind="OTHER", quality="AVAILABLE", zone__status="ACTIVE",
            zone__warehouse__status="ACTIVE", zone__warehouse__warehouse_type="MATERIAL",
        ).values("raw_material_id", "unit_id").annotate(total=Sum("quantity"))
        for row in rows:
            stock[("OTHER", str(row["raw_material_id"]), str(row["unit_id"]))] = row["total"]
    raw_pending, _ = pending_issue_quantities(
        requirement_ids=[line.requirement_id for line in lines if line.requirement_id],
        exclude_issue_id=exclude_issue_id,
        exclude_tube_order_id=exclude_tube_order_id,
    )
    semi_requirements = {line.semi_requirement_id: line.semi_requirement for line in lines if line.semi_requirement_id}
    # 同一 BOM 部位可同时存在未喷塑、已喷塑两个公共半成品状态，
    # 订单额度按部位和单位统一计算，不能让工序各自重复拥有上限。
    all_semi_requirements = {}
    if issue.production_task_id and issue.product_line_id:
        all_semi_requirements = {
            item.pk: item for item in OrderSemiFinishedRequirement.objects.filter(
                production_task_id=issue.production_task_id,
                product_line_id=issue.product_line_id,
            )
        }
    all_semi_requirements.update(semi_requirements)
    pending_rows = MaterialIssueLine.objects.filter(issue__status="PENDING_REVIEW")
    if exclude_issue_id:
        pending_rows = pending_rows.exclude(issue_id=exclude_issue_id)
    # 共享部位额度要把同一订单、同一部位的所有工艺行一起计算，
    # 因此待审核数量不能只查当前领料单已选择的工艺行。
    semi_pending = {row["semi_requirement_id"]: row["total"] for row in pending_rows.filter(
        semi_requirement_id__in=all_semi_requirements,
    ).values("semi_requirement_id").annotate(total=Sum("requested_quantity"))}
    for key, quantity in legacy_pending_semi_quantities(list(all_semi_requirements.values()), exclude_issue_id=exclude_issue_id).items():
        semi_pending[key] = semi_pending.get(key, Decimal(0)) + quantity
    stock_pending = defaultdict(Decimal)
    if identities:
        rows = pending_rows.filter(
            Q(issue__stock_mode=PUBLIC_MODE) | Q(issue__issue_scope="TASK_PACKAGING"),
            conversion_snapshot__public_identity__identity_key__in=[identity["identity_key"] for identity in identities.values()],
        ).exclude(conversion_snapshot__contains={'source_kind': 'CUTTING_DIRECT'}).only(
            "conversion_snapshot", "requested_quantity", "raw_material_id", "unit_id")
        for row in rows:
            stock_pending[_pool(row)] += _stock_quantity(row)
    if ordinary:
        for (raw_id, unit_id), quantity in public_ordinary_pending_quantities(
                [key[1] for key in ordinary], exclude_issue_id=exclude_issue_id).items():
            stock_pending[("OTHER", str(raw_id), str(unit_id))] += quantity
    from apps.inventory.tube_outsourcing_reservations import (
        tube_public_reserved_quantities, tube_raw_reserved_quantities, tube_material_reserved_quantities,
    )
    raw_scopes = {}
    for line in lines:
        if line.requirement_id and line.conversion_snapshot.get("kind") == "PIPE":
            snapshot = line.conversion_snapshot
            raw_scopes[line.requirement_id] = (
                str(line.requirement.product_line_id or snapshot.get("product_line_id", "")),
                str(line.requirement.component_identity or snapshot.get("component_identity", "")),
            )
    tube_raw = tube_raw_reserved_quantities(raw_scopes.values(), exclude_order_id=exclude_tube_order_id)
    tube_pending_raw = {key: tube_raw.get(scope, Decimal(0)) for key, scope in raw_scopes.items()}
    for key, quantity in tube_pending_raw.items():
        raw_pending[key] = raw_pending.get(key, Decimal(0)) + quantity
    reserved_by_zone = tube_public_reserved_quantities(identities.values(), exclude_order_id=exclude_tube_order_id)
    tube_pending_stock = defaultdict(Decimal)
    material_pending_raw, material_pending_zone = tube_material_reserved_quantities(
        requirement_ids=[line.requirement_id for line in lines if line.requirement_id],
        raw_material_ids=[pool[1] for pool in ordinary], exclude_order_id=exclude_tube_order_id)
    # 普通领料和旧外发也须尊重新管材单附带五金的真实预留。
    tube_pending_raw.update(material_pending_raw)
    for (raw_id, unit_id, _zone_id), quantity in material_pending_zone.items():
        tube_pending_stock[("OTHER", raw_id, unit_id)] += quantity
    for balance in balances:
        pool = (balance.stock_kind, balance.identity_key, str(balance.unit_id))
        tube_pending_stock[pool] += reserved_by_zone.get((pool, str(balance.zone_id)), Decimal(0))
    for pool, quantity in tube_pending_stock.items():
        stock_pending[pool] += quantity
    semi_component_allowances = _semi_component_allowances(
        list(all_semi_requirements.values()), semi_pending,
    )
    task_packaging_usage = {}
    if issue.issue_scope == "TASK_PACKAGING":
        from .task_packaging import task_usage
        task_packaging_usage = task_usage(issue.production_task_id, exclude_issue_id)
    print_limits = sewing_print_limits(issue.product_line_id, identities.values()) if semi_requirements else {}
    return {"task_packaging_usage": task_packaging_usage, "lines": lines, "identities": identities, "stock": stock, "balances": by_pool,
            "print_limits": print_limits,
            "pending_stock": stock_pending, "pending_raw": raw_pending, "pending_semi": semi_pending,
            "all_semi_requirements": all_semi_requirements,
            "semi_component_allowances": semi_component_allowances,
            "tube_pending_stock": tube_pending_stock, "tube_pending_raw": tube_pending_raw,
            "tube_reserved_by_zone": reserved_by_zone}


def _semi_component_key(requirement):
    return str(requirement.component_identity), str(requirement.unit_id)


def _free_stock(context, pool):
    stock = context["stock"][pool]
    limit = context["print_limits"].get(pool[1], stock)
    return max(min(stock, limit) - context["pending_stock"][pool], Decimal(0))


def _semi_component_allowances(requirements, pending_by_requirement):
    """按 BOM 部位和单位合并半成品需求、已领和待审数量。"""
    result = {}
    for requirement in requirements:
        key = _semi_component_key(requirement)
        item = result.setdefault(key, {"required": Decimal(0), "issued": Decimal(0), "pending": Decimal(0)})
        # 同一部位的多个工序代表同一套/支需求，需求量取最大值，避免重复计算。
        item["required"] = max(item["required"], Decimal(requirement.required_quantity))
        item["issued"] += Decimal(requirement.internal_issued_quantity)
        item["pending"] += Decimal(pending_by_requirement.get(requirement.pk, Decimal(0)))
    return result


def public_line_quantities(line, *, exclude_issue_id=None, context=None, limit_to_order=True):
    if context is None:
        issue = line.issue
        cache_key = str(exclude_issue_id or "")
        cached = getattr(issue, "_public_quantity_cache", None)
        if not cached or cached[0] != cache_key:
            cached = (cache_key, public_issue_quantity_context(issue, exclude_issue_id=exclude_issue_id))
            issue._public_quantity_cache = cached
        context = cached[1]
    semi = bool(line.semi_requirement_id)
    requirement = line.semi_requirement if semi else line.requirement
    pending = context["pending_semi" if semi else "pending_raw"].get(requirement.pk, Decimal(0))
    external = Decimal(0) if semi else requirement.outsourcing_issued_quantity
    if semi:
        component = context.get("semi_component_allowances", {}).get(_semi_component_key(requirement))
        if component is None:
            component = {"required": Decimal(requirement.required_quantity),
                         "issued": Decimal(requirement.internal_issued_quantity), "pending": pending}
        remaining = max(component["required"] - component["issued"] - component["pending"], Decimal(0))
        required_quantity = component["required"]
        issued_quantity = component["issued"]
        pending_quantity = component["pending"]
    else:
        remaining = max(requirement.required_quantity - requirement.internal_issued_quantity - external - pending, Decimal(0))
        required_quantity = requirement.required_quantity
        issued_quantity = requirement.internal_issued_quantity
        pending_quantity = pending
    pool = _pool(line)
    if line.issue.issue_scope == "TASK_PACKAGING":
        usage = context["task_packaging_usage"][pool]
        issued_quantity, pending_quantity, external = usage.issued, usage.pending, usage.outsourced
        remaining = max(required_quantity - usage.occupied, Decimal(0))
        limit_to_order = True
    available = _issue_quantity(line, context["stock"][pool])
    public_pending = _issue_quantity(line, context["pending_stock"][pool])
    free = _issue_quantity(line, _free_stock(context, pool))
    result = {
        "required_quantity": str(required_quantity),
        "internal_issued_quantity": str(issued_quantity),
        "outsourcing_issued_quantity": str(external), "pending_issue_quantity": str(pending_quantity),
        "public_pending_quantity": str(public_pending),
        "order_remaining": str(remaining), "available_stock": str(available),
        "max_issue_quantity": str(max(min(remaining, free) if limit_to_order else free, Decimal(0))),
    }
    if _cutting_direct(line) or (semi and line.conversion_snapshot.get('component_kind') == 'CUT_PIECE'
            and line.semi_requirement.identity_snapshot['completed_craft']['code'] == 'CUTTING'):
        direct = _direct_available(line, exclude_issue_id=exclude_issue_id or line.issue_id)
        result['direct_available_quantity'] = str(direct)
        if _cutting_direct(line):
            result['max_issue_quantity'] = str(direct)
    return result


def public_pipe_requirement_rows(task_id, product_id, *, exclude_issue_id=None):
    from .models import MaterialIssue
    specs, blockers = pipe_specs(task_id, product_id)
    existing = {row.pk: row for row in OrderMaterialRequirement.objects.filter(pk__in=[spec["id"] for spec in specs])}
    issue = MaterialIssue(production_task_id=task_id, product_line_id=product_id, stock_mode=PUBLIC_MODE)
    lines, by_id = [], {}
    for spec in specs:
        raw, snapshot = spec["raw_material"], spec["snapshot"]
        current = existing.get(spec["id"]) or OrderMaterialRequirement(
            id=spec["id"], production_task_id=task_id, product_line_id=product_id,
            raw_material=raw, unit=spec["unit"], required_quantity=snapshot["allowance_pieces"],
        )
        # GET 展示最新已确认 BOM 的额度，只继承已领/外发计数；不保存需求行。
        current.required_quantity = Decimal(snapshot["allowance_pieces"])
        identity = build_pipe_stock_identity(raw_material=raw, raw_bar_length_m=Decimal(snapshot["raw_bar_length_m"]), unit=raw.unit)
        line = MaterialIssueLine(issue=issue, requirement=current, raw_material=raw, unit=spec["unit"],
            requested_quantity=Decimal(snapshot["pieces_per_bar"]),
            conversion_snapshot={**snapshot, "bom_attributes": bom_attribute_fields(spec["line"]),
                "public_identity": _json(identity), "source_revision_hash": spec["revision"]})
        lines.append(line)
        by_id[current.pk] = spec
    context = public_issue_quantity_context(issue, exclude_issue_id=exclude_issue_id, lines=lines)
    rows = []
    for line in lines:
        spec, raw = by_id[line.requirement_id], line.raw_material
        rows.append({"requirement_id": str(line.requirement_id), "stock_item_id": str(raw.pk),
            "line_type": "RAW", "section_code": "PROFILE", "stock_mode": PUBLIC_MODE,
            "material_number": "", "material_name": raw.material_name,
            "specification": raw.specification, "part_names": [spec["line"].part_name] if spec["line"].part_name else [],
             "bom_attributes": bom_attribute_fields(spec["line"]),
            "color": raw.color.color_name if raw.color_id else raw.color_snapshot, "unit": "支",
            **public_line_quantities(line, context=context, limit_to_order=False),
            "warehouse_zones": list(dict.fromkeys(balance.zone.zone_name for balance in context["balances"][_pool(line)])),
            "bom_version": spec["line"].section.bom.version_number, "validation_errors": [],
            "conversion_snapshot": line.conversion_snapshot, "batch_candidates": []})
    return rows, blockers


def replace_public_issue_lines(issue, inputs, *, saved_packaging=frozenset()):
    from .services import _material_color
    issue.lines.all().delete()
    if not inputs:
        return
    if issue.issue_scope == "TASK_PACKAGING":
        from .task_packaging import replace_packaging_lines
        return replace_packaging_lines(issue, inputs)
    if not issue.production_task_id or not issue.product_line_id or not issue.workshop_id:
        _fail("LINE_SCOPE_INVALID", "添加领料明细前请选择订单、产品和车间。")
    ProductionTask.objects.select_for_update().get(pk=issue.production_task_id)
    allowed = material_section_codes_for_issue(issue)
    if allowed is None:
        _fail("WORKSHOP_MATERIAL_SCOPE_INVALID", "该车间暂未开放生产领料。")
    ids = {item["requirement_id"] for item in inputs}
    semi_map = sync_public_semi_requirements(issue, ids)
    raw_map, revision = {}, ""
    if ids - semi_map.keys():
        _, requirements, _, revision = sync_order_requirements(
            issue.production_task_id, allow_excess_issue=True, issue=issue, selected_ids=ids - semi_map.keys())
        requirements += sync_selected_pipes(issue, ids)
        requirements += sync_catalog_requirements(issue, ids)
        raw_map = {item.pk: item for item in requirements}
    created, seen = [], set()
    for index, item in enumerate(inputs, 1):
        requested_id = item["requirement_id"]
        if requested_id in seen:
            _fail("DUPLICATE_LINE", "同一订单部位需求不能重复添加。")
        seen.add(requested_id)
        raw, semi = raw_map.get(requested_id), semi_map.get(requested_id)
        if raw is None and semi is None:
            _fail("SOURCE_CHANGED", f"第 {index} 行需求不存在或已失效。")
        section = "SEMI" if semi else raw.section_code
        if section == "PACKAGING" and raw.pk not in saved_packaging:
            _fail("TASK_PACKAGING_REQUIRED", "新增包材请在装配整单领料中办理。")
        if section not in allowed:
            _fail("WORKSHOP_MATERIAL_SCOPE_INVALID", f"第 {index} 行不属于所选车间。")
        if raw:
            from .scopes import raw_requirement_allowed_for_issue
            if not raw_requirement_allowed_for_issue(issue, raw):
                _fail('WORKSHOP_MATERIAL_SCOPE_INVALID', '裁片引用的原料应由裁剪计划领取，车缝、装配领取裁片或部位。')
        quantity = item["requested_quantity"]
        source_kind = item.get('source_kind', 'STOCK')
        if source_kind not in {'STOCK', 'CUTTING_DIRECT'}:
            _fail('DIRECT_SOURCE_INVALID', '领料来源无效。')
        if source_kind == 'CUTTING_DIRECT':
            _validate_direct_source(issue, semi)
            if item.get('batch_allocations'):
                _fail('DIRECT_SOURCE_INVALID', '裁剪车间直交不使用库存批次或库区分配。')
        if not quantity.is_finite() or quantity <= 0:
            _fail("QUANTITY_INVALID", "领料数量必须为大于零的有限数字。")
        if semi:
            if quantity != quantity.to_integral_value():
                _fail("INTEGER_REQUIRED", "半成品必须按对应单位的整数数量领取。")
            identity = public_semi_identity(semi)
            frozen = identity["identity_snapshot"]
            bom_attributes = bom_attribute_fields(
                semi.bom_line,
                spray_color_override=frozen.get("color") if getattr(semi.completed_craft, "outsourcing_code", "") == "POWDER_COATING" else None,
            )
            specification = (f"{frozen['tube_shape']} {frozen['tube_diameter']}×{frozen['tube_thickness']} · {frozen['cutting_length_mm']}mm"
                             if frozen.get("semi_kind") == "PIPE" else frozen.get("specification", ""))
            values = dict(
                line_type="SEMI", semi_requirement=semi, unit=semi.unit,
                material_number_snapshot="", material_name_snapshot=frozen["part_name"],
                specification_snapshot=specification,
                color_snapshot=frozen["color"], unit_snapshot=semi.unit.unit_name,
                 conversion_snapshot={"kind": "PUBLIC_SEMI", "source_kind": source_kind,
                    "component_kind": semi.bom_line.component_kind,
                    "bom_attributes": bom_attributes, "public_identity": _json(identity),
                    "source_revision_hash": semi.source_revision_hash, "component_identity": str(semi.component_identity),
                    "completed_craft": semi.completed_craft.name, "integer_required": True,
                    "raw_deducted_bar_count": "0", "raw_deducted_meters": "0.00"},
            )
        else:
            if not raw.contributions.filter(is_current=True, product_line_id=issue.product_line_id).exists():
                _fail("LINE_SCOPE_INVALID", f"第 {index} 行需求不属于所选产品。")
            if raw.material_catalog_id:
                values = catalog_issue_line_values(raw)
                if values["conversion_snapshot"]["kind"] == "PIPE":
                    allocation_plan(quantity, values["conversion_snapshot"])
                elif raw.material_selection_snapshot["unit_name"] in {"根", "支", "套"} and quantity != quantity.to_integral_value():
                    _fail("INTEGER_REQUIRED", "根、支、套数量必须为整数。")
                created.append(MaterialIssueLine(issue=issue, line_number=index, requested_quantity=quantity,
                    section_code_snapshot=section, **values))
                continue
            material = raw.raw_material
            bom_attributes = merge_bom_attribute_fields(
                bom_attribute_fields(contribution.bom_line)
                for contribution in raw.contributions.filter(
                    is_current=True, product_line_id=issue.product_line_id
                ).select_related("bom_line__section")
            )
            snapshot = pipe_line_snapshot(raw) if raw.measurement_kind == "PIPE" else {}
            snapshot["bom_attributes"] = bom_attributes
            if raw.measurement_kind == "PIPE":
                allocation_plan(quantity, snapshot)
                snapshot["public_identity"] = _json(build_pipe_stock_identity(
                    raw_material=material, raw_bar_length_m=raw.raw_bar_length_m, unit=material.unit,
                ))
                snapshot["public_bom_snapshot"] = _frozen_requirement_bom(raw)
            values = dict(line_type="RAW", requirement=raw, raw_material=material, unit=raw.unit,
                material_number_snapshot="", material_name_snapshot=material.material_name,
                specification_snapshot=material.specification, color_snapshot=_material_color(material),
                unit_snapshot=raw.unit.unit_name, conversion_snapshot=snapshot)
        created.append(MaterialIssueLine(issue=issue, line_number=index, requested_quantity=quantity,
                                        section_code_snapshot=section, **values))
    MaterialIssueLine.objects.bulk_create(created)
    issue.source_revision_hash = revision
    issue.save(update_fields=["source_revision_hash", "updated_at"])
    validate_public_issue(issue)


def sync_public_issue_sources(issue):
    from .services import MaterialIssueConflict
    if issue.issue_scope == "TASK_PACKAGING":
        from .task_packaging import verify_packaging_sources
        return verify_packaging_sources(issue, lock=True)
    ProductionTask.objects.select_for_update().get(pk=issue.production_task_id)
    ProductionTaskProduct.objects.select_for_update().get(pk=issue.product_line_id)
    lines = _lines(issue)
    blockers, revision = [], issue.source_revision_hash
    raw_lines = [line for line in lines if line.requirement_id]
    if raw_lines:
        selected_ids = {line.requirement_id for line in raw_lines}
        _, _, blockers, revision = sync_order_requirements(
            issue.production_task_id, allow_excess_issue=True, issue=issue, selected_ids=selected_ids)
        pipes = {item.pk: item for item in sync_selected_pipes(issue, selected_ids)}
        catalogs = {item.pk: item for item in sync_catalog_requirements(issue, {line.requirement_id for line in raw_lines if line.material_catalog_id})}
        for line in raw_lines:
            if line.material_catalog_id:
                current = catalogs.get(line.requirement_id)
                if current is None or current.source_revision_hash != line.conversion_snapshot.get("source_revision_hash"):
                    raise MaterialIssueConflict("新材料来源、单位或制造参数已变化，请刷新明细。", code="SOURCE_CHANGED")
                continue
            if line.conversion_snapshot.get("kind") == "PIPE":
                current = pipes.get(line.requirement_id)
                if current is None or current.source_revision_hash != line.conversion_snapshot.get("source_revision_hash"):
                    raise MaterialIssueConflict("管材部位或切割参数已变化，请刷新明细。", code="SOURCE_CHANGED")
                problem = _pipe_bom_error(line, _frozen_requirement_bom(current))
                if problem:
                    raise MaterialIssueConflict(problem, code="SOURCE_CHANGED")
    semi_lines = [line for line in lines if line.semi_requirement_id]
    current_semi = sync_public_semi_requirements(issue, {line.semi_requirement_id for line in semi_lines}) if semi_lines else {}
    for line in semi_lines:
        current = current_semi.get(line.semi_requirement_id)
        if current is None and line.conversion_snapshot.get('component_kind') == 'CUT_PIECE':
            raise MaterialIssueConflict("裁片的车缝分工或加工状态已变化，请按产品颜色重新选择裁片。", code="SOURCE_CHANGED")
        if (current is None or current.source_revision_hash != line.conversion_snapshot.get("source_revision_hash")
                or public_semi_identity(current) != _identity(line)):
            raise MaterialIssueConflict("半成品 BOM 身份或订单需求已变化，请刷新明细。", code="SOURCE_CHANGED")
    return blockers, revision


def _allocation_id(line_id, balance_id):
    return uuid.uuid5(ALLOCATION_NAMESPACE, f"{line_id}:{balance_id}")


def _lock_public_issue_stock(issue, lines):
    # 空池也必须能串行校验待审占用，不能只依靠已存在的余额行锁。
    pools = sorted({_pool(line) for line in lines})
    for pool in pools:
        value = int.from_bytes(hashlib.sha256(("public-issue-pool:" + ":".join(pool)).encode()).digest()[:8], "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [value])
    identities = {_pool(line): _identity(line) for line in lines if _identity(line)}
    balances = list(_balances(identities)) if identities else []
    # 预先锁本单可能触及的来源事件，保持与公共记账服务相同的事件→余额锁序。
    event_ids = {_allocation_id(line.pk, balance.pk) for line in lines for balance in balances
                 if _pool(line) == (balance.stock_kind, balance.identity_key, str(balance.unit_id))}
    for event_id in sorted(event_ids, key=str):
        _lock_source({"source_type": "MATERIAL_ISSUE", "source_line_id": event_id}, "OUT")
    ordinary_raw_ids = [line.raw_material_id for line in lines if not _identity(line)]
    ordinary = MaterialStockBalance.objects.filter(measurement_kind="OTHER", raw_material_id__in=ordinary_raw_ids, quality="AVAILABLE")
    zone_ids = {balance.zone_id for balance in balances} | set(ordinary.values_list("zone_id", flat=True))
    lock_public_stock_locations(zone_ids)
    list(ordinary.select_for_update().order_by("raw_material_id", "unit_id", "zone_id", "id"))
    list(PublicStockBalance.objects.select_for_update(of=("self",)).filter(pk__in=[balance.pk for balance in balances]).order_by("id"))


def validate_public_issue(issue, *, include_pending=True, lock=False):
    lines = _lines(issue)
    if not lines:
        _fail("LINES_REQUIRED", "提交前至少选择一项领料明细。")
    if lock:
        ProductionTask.objects.select_for_update().get(pk=issue.production_task_id)
        if issue.product_line_id:
            ProductionTaskProduct.objects.select_for_update().get(pk=issue.product_line_id)
        list(OrderMaterialRequirement.objects.select_for_update().filter(
            pk__in=[line.requirement_id for line in lines if line.requirement_id]).order_by("id"))
        list(OrderSemiFinishedRequirement.objects.select_for_update().filter(
            production_task_id=issue.production_task_id, product_line_id=issue.product_line_id).order_by("id"))
        # 同一部位的不同加工状态可能占用不同公共库存池，仍须串行化该部位额度。
        component_keys = sorted({
            _semi_component_key(line.semi_requirement)
            for line in lines if line.semi_requirement_id
        })
        for component, unit_id in component_keys:
            value = int.from_bytes(hashlib.sha256(
                f"public-semi-component:{component}:{unit_id}".encode()
            ).digest()[:8], "big", signed=True)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [value])
        _lock_public_issue_stock(issue, [line for line in lines if not _cutting_direct(line)])
        lines = _lines(issue)
    if issue.issue_scope != "TASK_PACKAGING":
        from .task_packaging import validate_product_packaging_quota
        validate_product_packaging_quota(issue, lines)
    context = public_issue_quantity_context(issue, exclude_issue_id=issue.pk, lines=lines)
    if not include_pending:
        # 草稿可以忽略其他待审领料，但已保存外发单的真实预留不能被此参数释放。
        context["pending_stock"] = defaultdict(Decimal, context["tube_pending_stock"])
        context["pending_raw"] = dict(context["tube_pending_raw"])
        context["pending_semi"] = {}
        context["semi_component_allowances"] = _semi_component_allowances(
            list(context.get("all_semi_requirements", {}).values()), context["pending_semi"]
        )
    allowed = material_section_codes_for_issue(issue) or set()
    required_stock, direct_needed, errors = defaultdict(Decimal), defaultdict(Decimal), []
    for line in lines:
        requirement = line.semi_requirement if line.semi_requirement_id else line.requirement
        if line.section_code_snapshot not in allowed:
            errors.append({"line_id": str(line.pk), "code": "WORKSHOP_MATERIAL_SCOPE_INVALID", "detail": "材料不属于所选车间。"})
            continue
        if line.requirement_id and issue.issue_scope != "TASK_PACKAGING":
            from .scopes import raw_requirement_allowed_for_issue
            if not raw_requirement_allowed_for_issue(issue, requirement):
                errors.append({'line_id': str(line.pk), 'code': 'WORKSHOP_MATERIAL_SCOPE_INVALID',
                    'detail': '该原料的裁剪来源与当前作业计划不匹配，请刷新领料明细。'})
                continue
        if (requirement.production_task_id != issue.production_task_id
                or (line.semi_requirement_id and requirement.product_line_id != issue.product_line_id)
                or (issue.issue_scope == "TASK_PACKAGING" and requirement.measurement_kind != "PACKAGING")
                or (issue.issue_scope != "TASK_PACKAGING" and line.requirement_id and not requirement.contributions.filter(
                    is_current=True, product_line_id=issue.product_line_id).exists())):
            errors.append({"line_id": str(line.pk), "code": "LINE_SCOPE_INVALID", "detail": "订单需求与当前领料订单不一致。"})
            continue
        if (not line.requested_quantity.is_finite() or line.requested_quantity <= 0
                or (_identity(line) and line.conversion_snapshot.get("kind") != "CATALOG"
                    and line.requested_quantity != line.requested_quantity.to_integral_value())):
            errors.append({"line_id": str(line.pk), "code": "INTEGER_REQUIRED", "detail": "公共管材或半成品数量必须是正整数。"})
            continue
        if issue.issue_scope == "TASK_PACKAGING":
            amounts = public_line_quantities(line, context=context)
            if line.requested_quantity > Decimal(amounts["order_remaining"]):
                errors.append({"line_id": str(line.pk), "code": "ORDER_QUANTITY_EXCEEDED", "detail": "超过整单包材可领量，已扣除净领用及待审占用。"})
                continue
        if _cutting_direct(line):
            _validate_direct_source(issue, line.semi_requirement if line.semi_requirement_id else None)
            component = str(line.semi_requirement.component_identity)
            direct_needed[component] += line.requested_quantity
            if direct_needed[component] > _direct_available(line, exclude_issue_id=issue.pk):
                errors.append({'line_id': str(line.pk), 'code': 'PART_FLOW_OUTPUT_RESERVED',
                    'detail': '裁片可直交数量不足，已扣除入库、外发直发及其他厂内直交占用。'})
            continue
        try:
            required_stock[_pool(line)] += _stock_quantity(line)
        except ValidationError:
            errors.append({"line_id": str(line.pk), "code": "PIPE_WHOLE_BAR_REQUIRED", "detail": "管材支数必须符合整根切割数量。"})
            continue
    for pool, needed in required_stock.items():
        pending = context["pending_stock"][pool]
        if needed > _free_stock(context, pool):
            errors.append({"code": "PENDING_ISSUE_CONFLICT" if pending else "STOCK_INSUFFICIENT",
                           "detail": "相同物料公共库存不足，已合计本单各部位及其他待审核占用。"})
    if errors:
        _fail(errors[0]["code"], errors[0]["detail"], lines=errors)
    return context


def confirm_public_issue(issue, actor_employee):
    from .services import _debit_ordinary_line
    context = validate_public_issue(issue, lock=True)
    issued_snapshots = []
    for line in context["lines"]:
        pool, identity = _pool(line), _identity(line)
        stock_before = _issue_quantity(line, context["stock"][pool])
        if _cutting_direct(line):
            requirement = line.semi_requirement
            requirement.internal_issued_quantity += line.requested_quantity
            requirement.save(update_fields=['internal_issued_quantity', 'updated_at'])
            context['semi_component_allowances'][_semi_component_key(requirement)]['issued'] += line.requested_quantity
        elif identity:
            remaining = _stock_quantity(line)
            for balance in context["balances"][pool]:
                reserved = context["tube_reserved_by_zone"].get((pool, str(balance.zone_id)), Decimal(0))
                taken = min(max(balance.quantity - reserved, Decimal(0)), remaining)
                if taken <= 0:
                    continue
                input_quantity = _issue_quantity(line, taken)
                meters = taken * balance.raw_bar_length_m if balance.raw_bar_length_m is not None else None
                allocation = MaterialIssuePublicStockAllocation.objects.create(
                    id=_allocation_id(line.pk, balance.pk), line=line, balance=balance,
                    stock_kind_snapshot=balance.stock_kind,
                    requested_quantity=input_quantity, stock_quantity=taken, meter_quantity=meters,
                    snapshot={"warehouse_zone": f"{balance.zone.warehouse.warehouse_name} / {balance.zone.zone_name}",
                              "stock_unit": balance.unit.unit_name, "identity_key": identity["identity_key"]},
                )
                bom_line_id = line.semi_requirement.bom_line_id if line.semi_requirement_id else line.conversion_snapshot.get("bom_line_id")
                movement = debit_public_stock(
                    balance_id=balance.pk, quantity=taken, source_type="MATERIAL_ISSUE", source_id=issue.pk,
                    source_line_id=allocation.pk, actor_employee=actor_employee, production_task=issue.production_task_id,
                    product_line=issue.product_line_id, bom_line=bom_line_id,
                    snapshot={"issue_number": issue.issue_number, "issue_line_id": str(line.pk),
                              "requested_quantity": str(input_quantity), "stock_quantity": str(taken),
                              "public_identity": _json(identity), "conversion": line.conversion_snapshot,
                              **({"bar_weight_kg": str(balance.bar_weight_kg) if balance.bar_weight_kg is not None else None}
                                 if balance.raw_bar_length_m is not None else {})},
                )
                allocation.movement = movement
                allocation.snapshot.update({"before_quantity": str(movement.before_quantity), "after_quantity": str(movement.after_quantity),
                    "weight_quantity": str(movement.weight_quantity) if movement.weight_quantity is not None else None,
                    "before_weight_quantity": str(movement.before_weight_quantity) if movement.before_weight_quantity is not None else None,
                    "after_weight_quantity": str(movement.after_weight_quantity) if movement.after_weight_quantity is not None else None,
                    "before_meter_quantity": str(movement.before_meter_quantity) if movement.before_meter_quantity is not None else None,
                    "after_meter_quantity": str(movement.after_meter_quantity) if movement.after_meter_quantity is not None else None})
                allocation.save(update_fields=["movement", "snapshot", "updated_at"])
                balance.quantity = movement.after_quantity
                balance.meter_quantity = movement.after_meter_quantity
                balance.weight_quantity = movement.after_weight_quantity
                context["stock"][pool] -= taken
                remaining -= taken
                if remaining == 0:
                    break
            if remaining:
                _fail("STOCK_INSUFFICIENT", "公共库区余额已变化，本次出库全部回滚。")
            requirement = line.semi_requirement if line.semi_requirement_id else line.requirement
            requirement.internal_issued_quantity += line.requested_quantity
            requirement.save(update_fields=["internal_issued_quantity", "updated_at"])
            if line.semi_requirement_id:
                context["semi_component_allowances"][_semi_component_key(requirement)]["issued"] += line.requested_quantity
        else:
            _debit_ordinary_line(issue, line, actor_employee)
            context["stock"][pool] -= line.requested_quantity
        if issue.issue_scope == "TASK_PACKAGING":
            context["task_packaging_usage"][pool].issued += line.requested_quantity
        line.issued_quantity = line.requested_quantity
        if line.material_catalog_id:
            line.conversion_snapshot["physical_issued_quantity"] = str(_stock_quantity(line))
            # 只有根制整根切割有已验证的支数依据；公斤等单位不得借计划支数冒充实际发料支数。
            if line.conversion_snapshot.get("kind") == "PIPE":
                line.conversion_snapshot["manufacturing_issued_pieces"] = str(line.requested_quantity)
        if line.semi_requirement_id:
            quantity_key = ('issued_pieces' if line.unit_snapshot in {'支', '片'} else
                'issued_quantity' if line.conversion_snapshot.get('component_kind') else 'issued_sets')
            line.conversion_snapshot[quantity_key] = str(line.requested_quantity)
        line.save(update_fields=["issued_quantity", "conversion_snapshot", "updated_at"])
        issued_snapshots.append({"line_id": str(line.pk),
            "stock_before": str(stock_before), "stock_after": str(_issue_quantity(line, context["stock"][pool])),
            **public_line_flow_data(line)})
    # 同部位多工艺混领时，各行均冻结本单全部扣减后的共享剩余额度。
    for line, snapshot in zip(context["lines"], issued_snapshots):
        snapshot.update(public_line_quantities(line, context=context, limit_to_order=False))
        if _cutting_direct(line):
            remaining = max(_direct_available(line, exclude_issue_id=issue.pk) - line.requested_quantity, Decimal(0))
            snapshot.update(direct_available_quantity=str(remaining), max_issue_quantity=str(remaining))
    return issued_snapshots


def public_line_flow_data(line):
    allocations = []
    for record in line.public_stock_allocations.all():
        allocations.append({"id": str(record.pk), "balance_id": str(record.balance_id),
            "requested_quantity": str(record.requested_quantity), "stock_quantity": str(record.stock_quantity),
            "meter_quantity": str(record.meter_quantity) if record.meter_quantity is not None else None,
            **record.snapshot})
    is_pipe = line.conversion_snapshot.get("kind") == "PIPE"
    if is_pipe:
        plan = allocation_plan(line.requested_quantity, line.conversion_snapshot)
        bars, meters = str(plan["bar_count"]), str(plan["meters"])
    else:
        bars, meters = "0", "0.00"
    return {"conversion_snapshot": line.conversion_snapshot,
            "source_kind": line.conversion_snapshot.get('source_kind', 'STOCK'),
            "component_kind": line.conversion_snapshot.get('component_kind', ''), "batch_allocations": [],
            "public_stock_allocations": allocations, "bar_count": bars, "meters": meters}


def preview_public_issue(issue):
    from .services import _validate_relations
    errors, context = [], None
    try:
        _validate_relations(issue, require_complete=True)
        context = validate_public_issue(issue)
    except ValidationError as error:
        errors.extend(getattr(error, "error_meta", {}).get("lines", []) or [
            {"code": getattr(error, "api_error_code", "VALIDATION_ERROR"), "detail": str(error.detail)}])
    if context is None:
        context = public_issue_quantity_context(issue, exclude_issue_id=issue.pk)
    if issue.status != "PENDING_REVIEW":
        errors.append({"code": "INVALID_STATE", "detail": "只有待审核领料单可以确认出库。"})
    if issue.issue_scope == "TASK_PACKAGING":
        from .task_packaging import verify_packaging_sources
        from .services import MaterialIssueConflict
        try:
            blockers, _ = verify_packaging_sources(issue, lock=False)
            errors.extend(blockers)
        except MaterialIssueConflict as exc:
            errors.append({"code": "SOURCE_CHANGED", "detail": str(exc.detail)})
    elif any(line.requirement_id for line in context["lines"]):
        _, specs, blockers, revision = build_requirement_specs(issue.production_task_id)
        selected_ids = {line.requirement_id for line in context["lines"] if line.requirement_id}
        blockers, revision = issue_raw_sources(issue, selected_ids, specs, blockers, revision)
        errors.extend(filter_blockers_for_scope(blockers,
            product_line_id=issue.product_line_id, section_codes=material_section_codes_for_issue(issue) or ()))
        if revision != issue.source_revision_hash:
            errors.append({"code": "SOURCE_CHANGED", "detail": "BOM 来源已变化。"})
        specs, _ = pipe_specs(issue.production_task_id, issue.product_line_id)
        current = {row["id"]: row for row in specs}
        for line in context["lines"]:
            if line.material_catalog_id or line.conversion_snapshot.get("kind") != "PIPE":
                continue
            spec = current.get(line.requirement_id)
            if not spec or spec["revision"] != line.conversion_snapshot.get("source_revision_hash"):
                errors.append({"code": "SOURCE_CHANGED", "detail": "管材切割来源已变化。"})
                continue
            problem = _pipe_bom_error(line, freeze_bom_line(spec["line"]))
            if problem:
                errors.append({"code": "SOURCE_CHANGED", "detail": problem})
        if any(line.material_catalog_id for line in context["lines"]):
            from .catalog_requirements import catalog_requirement_specs
            specs, _ = catalog_requirement_specs(issue.production_task_id, issue.product_line_id)
            current = {row["id"]: row for row in specs}
            for line in context["lines"]:
                if line.material_catalog_id and (line.requirement_id not in current or
                        current[line.requirement_id]["revision"] != line.conversion_snapshot.get("source_revision_hash")):
                    errors.append({"code": "SOURCE_CHANGED", "detail": "保存材料需求来源已变化。"})
    if any(line.semi_requirement_id for line in context["lines"]):
        from .scopes import issue_plan_category, semi_plan_category
        specs, blockers = build_public_semi_specs(issue.production_task_id, issue.product_line_id,
            allow_excess_issue=True, plan_category=semi_plan_category(issue.workshop.name, issue_plan_category(issue)))
        selected_ids = {str(line.semi_requirement_id) for line in context["lines"] if line.semi_requirement_id}
        errors.extend(row for row in blockers if not row.get("requirement_id") or str(row["requirement_id"]) in selected_ids)
        current = {row["id"]: row for row in specs}
        for line in context["lines"]:
            if line.semi_requirement_id and (line.semi_requirement_id not in current or
                current[line.semi_requirement_id]["source_revision_hash"] != line.conversion_snapshot.get("source_revision_hash")):
                errors.append({"code": "SOURCE_CHANGED", "detail": "半成品订单需求来源已变化。"})
    from apps.production_scheduling.models import ProductionScheduleProduct, ProductionScheduleProductCraft
    event = issue.audit_events.filter(action="CREATED").order_by("created_at", "id").first()
    source = event.snapshot.get("plan_source") if event else None
    if source:
        plan = ProductionScheduleProduct.objects.filter(pk=source.get("schedule_product_id"), removed_at__isnull=True,
            schedule__record_status="ACTIVE", schedule__production_task_id=issue.production_task_id,
            product_line_id=issue.product_line_id).first()
        if not plan or not ProductionScheduleProductCraft.objects.filter(schedule_product=plan, removed_at__isnull=True,
                craft_type_snapshot="INTERNAL", plan_category=source.get("plan_category")).exists():
            errors.append({"code": "SOURCE_CHANGED", "detail": "作业计划来源已失效。"})
    rows = [{"line_id": str(line.pk), "requirement_id": str(line.semi_requirement_id or line.requirement_id),
             **public_line_quantities(line, context=context, limit_to_order=False), **public_line_flow_data(line),
             "validation_errors": [error["code"] for error in errors]} for line in context["lines"]]
    return {"can_confirm": bool(rows) and not errors, "lines": rows, "errors": errors}
