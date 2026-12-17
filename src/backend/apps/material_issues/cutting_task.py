"""整单领用。原材料和装配管材按实物合并，裁片与车缝部位保留产品款色。"""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from uuid import NAMESPACE_URL, UUID, uuid5

from rest_framework.exceptions import ValidationError

from apps.boms.material_attributes import bom_attribute_fields, merge_bom_attribute_fields
from apps.inventory.hardware_receipts import PIECE_UNITS
from apps.inventory.models import MaterialStockBalance

from .catalog_requirements import catalog_requirement_rows
from .material_flow import legacy_semi_rows, ordinary_pending_stock_quantities, pipe_requirement_rows
from .models import MaterialIssueStatus, OrderMaterialRequirement
from .requirements import build_requirement_specs, issue_set_usage, product_material_usage_parts
from .scopes import (
    PLAN_MATERIAL_SECTION_CODES, TASK_CATEGORIES, cutting_source_line_ids, raw_line_allowed_for_plan,
    visible_new_issue_requirements,
)
from .services import MaterialIssueConflict, _payload_hash, pending_issue_quantities


SCOPE = "TASK_CUTTING"
USAGE_FIELDS = ("internal_issued_quantity", "outsourcing_issued_quantity", "pending_issue_quantity")


def source_key(product_id, requirement_id):
    # 旧原料的 requirement_id 是整单共用的，不能只用它索引各款实领凭证。
    return f"{product_id}:{requirement_id}"


def _color(card, code, name):
    return " / ".join(filter(None, (card, code, name)))


def _amounts(required, internal, external, pending):
    return dict(required_quantity=str(required), internal_issued_quantity=str(internal),
                outsourcing_issued_quantity=str(external), pending_issue_quantity=str(pending),
                order_remaining=str(max(required - internal - external - pending, Decimal(0))))


def _ordinary_rows(specs, plans, cutting_sources, category, sections):
    """旧库存一项需求可能有多款贡献，只取本次厂内工艺适用的部分。"""
    eligible = {s["id"]: s for s in specs if s["section_code"] in sections}
    if not eligible:
        return
    material_ids = {s["raw_material"].pk for s in eligible.values()}
    pending_stock = ordinary_pending_stock_quantities(material_ids)
    stock, zones = defaultdict(Decimal), defaultdict(list)
    for balance in MaterialStockBalance.objects.filter(
        raw_material_id__in=material_ids, measurement_kind="OTHER", quality="AVAILABLE", quantity__gt=0,
        zone__status="ACTIVE", zone__warehouse__status="ACTIVE", zone__warehouse__warehouse_type="MATERIAL",
    ).select_related("zone").order_by("zone__zone_name", "id"):
        key = (balance.raw_material_id, balance.unit_id)
        stock[key] += balance.quantity
        if balance.zone.zone_name not in zones[key]:
            zones[key].append(balance.zone.zone_name)
    for plan in plans:
        product_id = plan.product_line_id
        usage = product_material_usage_parts(product_id, eligible.keys())
        for req_id, spec in eligible.items():
            parts = [p for p in spec["contributions"] if p["product_line"].pk == product_id
                     and p["bom_line"].purchase_required and raw_line_allowed_for_plan(
                         p["bom_line"].pk, spec["section_code"], category, cutting_sources[product_id])]
            if not parts:
                continue
            raw, unit = spec["raw_material"], spec["unit"]
            key = (raw.pk, unit.pk)
            attributes = merge_bom_attribute_fields(bom_attribute_fields(p["bom_line"]) for p in parts)
            fields = {field["key"]: field["value"] for field in attributes}
            color = fields.get("fabric_color_name") or fields.get("accessory_color") or (
                raw.color.color_name if raw.color_id else raw.color_snapshot)
            required = sum(p["quantity"] for p in parts)
            row = {
                "requirement_id": str(req_id), "stock_item_id": str(raw.pk), "line_type": "RAW",
                "section_code": spec["section_code"], "material_number": "", "material_name": raw.material_name,
                "specification": fields.get("specification") or raw.specification, "unit": unit.unit_name,
                "part_names": list(dict.fromkeys(p["bom_line"].part_name for p in parts if p["bom_line"].part_name)),
                "color": _color(fields.get("fabric_color_card"), fields.get("fabric_color_code"), color),
                "bom_attributes": attributes, "warehouse_zones": zones[key],
                "bom_version": max(p["bom"].version_number for p in parts), "validation_errors": [],
                "available_stock": str(stock[key]), "public_pending_quantity": str(pending_stock[key]),
                "max_issue_quantity": str(max(stock[key] - pending_stock[key], Decimal(0))),
                **_amounts(required, *(amount[req_id] for amount in usage)),
            }
            if category != "CUTTING":
                row.update(issue_set_usage([part["bom_line"] for part in parts], unit))
            revision = _payload_hash([(p["bom_line"].pk, p["quantity"]) for p in parts])
            physical = {k: v for k, v in fields.items() if k != "part_name"}
            yield plan, row, (str(req_id), _payload_hash(physical)), revision


def _product_usages(members):
    # 同一款的多个部位先加单耗。缺单耗只影响对应的款色。
    by_product = defaultdict(Decimal)
    for plan, row, _ in members:
        product_id = plan.product_line_id
        usage = row.get("quantity_per_set")
        if usage is None:
            by_product[product_id] = None
        elif by_product[product_id] is not None:
            by_product[product_id] += Decimal(usage)
    return by_product


def _common_usage(usages, plans):
    if len(usages) != len(plans) or len(set(usages.values())) != 1:
        return None
    common = next(iter(usages.values()))
    return format(common, "f") if common is not None else None


def _product_color(plan):
    product = plan.product_line
    return product.color_name_snapshot or product.customer_color_snapshot or product.color_code_snapshot


def _color_options(plans):
    counts = Counter(_product_color(p) for p in plans)
    options = {}
    for plan in plans:
        color = _product_color(plan)
        label = color or "未填色"
        if counts[color] > 1:
            label = f"{label} · 第{plan.product_line.line_number}款"
        options[plan.product_line_id] = {"id": str(plan.product_line_id), "label": label}
    return options


def _assembly_tube(task, plans, members):
    # 同一库存身份已经包含管件名、尺寸、材质、加工状态、喷塑色和单位。只合计订单量，不累加库存。
    first = members[0][1]
    item = dict(first, quantity_per_set=_common_usage(_product_usages(members), plans))
    if len(members) > 1:
        signature = [(plan.pk, row["requirement_id"], revision) for plan, row, revision in members]
        item["requirement_id"] = str(uuid5(NAMESPACE_URL, _payload_hash([
            "TASK_ASSEMBLY", task.pk, first["stock_item_id"], signature])))
        components = [(plan.product_line_id, row["conversion_snapshot"]["component_identity"])
                      for plan, row, _ in members]
        item["conversion_snapshot"] = dict(first["conversion_snapshot"],
            component_identity=str(uuid5(NAMESPACE_URL, _payload_hash(components))))
        for field in ("required_quantity", *USAGE_FIELDS, "order_remaining", "component_required_quantity",
                      "component_internal_issued_quantity", "component_pending_issue_quantity", "component_order_remaining"):
            item[field] = str(sum(Decimal(row[field]) for _, row, _ in members))
    return item, [(plan, row) for plan, row, _ in members]


def _semi_items(task, plans, category, public, blockers, options):
    from .public_semi_requirements import public_semi_requirement_rows

    tubes = defaultdict(list)
    for plan in plans:
        color = _product_color(plan)
        if public:
            rows, errors = public_semi_requirement_rows(task.pk, plan.product_line_id, plan_category=category)
            blockers.extend(errors)
        else:
            rows = legacy_semi_rows(task, plan.product_line, use_set_count=True)
        for row in rows:
            snapshot = row["conversion_snapshot"]
            is_pipe = (snapshot["public_identity"]["identity_snapshot"]["semi_kind"] == "PIPE"
                       if public else snapshot["kind"] == "SEMI_PIPE_PIECES")
            if category == "ASSEMBLY" and is_pipe and public:
                tubes[row["stock_item_id"]].append((plan, row, snapshot["source_revision_hash"]))
                continue
            # 实物颜色和成品颜色不同时同时给仓管看，库存仍按原半成品身份核销。
            if not is_pipe and color and color != row["color"]:
                row["color"] = f"{color}款 · {row['color'] or '未填色'}"
            item = dict(row, stock_mode="PUBLIC_V2" if public else "LEGACY")
            if len(plans) > 1:
                item["quantity_per_set"] = None
            # 按成品行选色，不能从“成品色款 · 实物色”反推归属。装配管材仍按管材和喷塑色领取。
            if category != "ASSEMBLY" or not is_pipe:
                item["product_color_option"] = options[plan.product_line_id]
                item["product_color_options"] = [dict(options[plan.product_line_id],
                                                       quantity_per_set=row.get("quantity_per_set"))]
            item.pop("semi_balance_allocations", None)
            yield item, [(plan, row)]
    for members in tubes.values():
        yield _assembly_tube(task, plans, members)


def candidates(task, plans, public, external, *, scope=SCOPE):
    category = TASK_CATEGORIES[scope]
    # 包材按任务汇总一次，不逐款生成。半成品与原材料分别归并。
    sections = PLAN_MATERIAL_SECTION_CODES[category] - {"SEMI", "PACKAGING"}
    _, specs, errors, _ = build_requirement_specs(task.pk)
    cutting_sources = {p.product_line_id: cutting_source_line_ids(p.product_line_id) for p in plans}
    allowed = {str(key) for key in cutting_sources}
    blockers = [b for b in errors if b["code"] != "PIPE_SERVICE_REQUIRED"
                and (not b.get("product_line_id") or b["product_line_id"] in allowed)
                and (not b.get("section_code") or b["section_code"] in sections)
                and b.get("bom_line_id") not in external]
    groups = defaultdict(list)
    for plan, row, key, revision in _ordinary_rows(specs, plans, cutting_sources, category, sections):
        groups[key].append((plan, row, revision))
    for plan in plans:
        rows, errors = catalog_requirement_rows(task.pk, plan.product_line_id, use_set_count=category != "CUTTING")
        sources = cutting_sources[plan.product_line_id]

        def eligible(section, line_id):
            return (section in sections and line_id not in external
                    and raw_line_allowed_for_plan(UUID(line_id), section, category, sources))

        blockers.extend(b for b in errors if eligible(b["section_code"], b["bom_line_id"]))
        if "PROFILE" in sections:
            pipes, pipe_errors = pipe_requirement_rows(task.pk, plan.product_line_id, public_stock=public)
            blockers.extend(pipe_errors)
            for row in pipes:
                if row["conversion_snapshot"]["bom_line_id"] not in external:
                    row["quantity_per_set"] = str(row["conversion_snapshot"]["pieces_per_product"])
                    rows.append(row)
        for row in rows:
            snapshot = row["conversion_snapshot"]
            if not eligible(row["section_code"], snapshot["bom_line_id"]):
                continue
            if snapshot["kind"] == "PIPE":
                pool = snapshot.get("public_identity", {}).get("identity_key") or row["stock_item_id"]
                key = (pool, str(snapshot["raw_bar_length_m"]), str(snapshot["cutting_length_mm"]),
                       str(snapshot["pieces_per_bar"]), tuple(row["part_names"]), row["unit"])
                groups[key].append((plan, row, snapshot.get("source_revision_hash") or _payload_hash(snapshot)))
                continue
            if not public:
                blockers.append({"code": "PUBLIC_STOCK_FLOW_DISABLED", "detail": "新材料领料须使用公共库存入口。"})
                break
            # 仓库身份已含材料、颜色/色号、门幅、材质、规格、加工状态和单位。
            identity = snapshot["public_identity"]
            key = (identity["identity_key"], identity["unit_id"])
            material = row["material_selection_snapshot"]
            row["color"] = _color(material.get("color_card"), material.get("color_code"), row["color"])
            part_name = snapshot["public_bom_snapshot"]["line"].get("part_name")
            if part_name:
                row["part_names"] = [part_name]
            groups[key].append((plan, row, snapshot["source_revision_hash"]))
    items, sources = [], {}
    options = _color_options(plans) if category != "CUTTING" else {}
    for key, members in groups.items():
        signature = [(p.pk, row["requirement_id"], revision) for p, row, revision in members]
        group_id = str(uuid5(NAMESPACE_URL, _payload_hash([scope, task.pk, key, signature])))
        rows = [row for _, row, _ in members]
        totals = [sum(Decimal(row[field]) for row in rows) for field in ("required_quantity", *USAGE_FIELDS)]
        # 同一实物的库存与全库待审占用只取一份。
        item = dict(rows[0], requirement_id=group_id, stock_mode="PUBLIC_V2" if public else "LEGACY",
                    part_names=list(dict.fromkeys(name for row in rows for name in row["part_names"])))
        item.update(_amounts(*totals))
        item["product_order_remaining"] = item["order_remaining"]
        if category != "CUTTING":
            usages = _product_usages(members)
            # 未选颜色时，仍只推算每款都使用且单耗一致的材料。
            item["quantity_per_set"] = _common_usage(usages, plans)
            item["product_color_options"] = [
                dict(options[pk], quantity_per_set=format(value, "f") if value is not None else None)
                for pk, value in usages.items()
            ]
        items.append(item)
        sources[group_id] = [(p, row) for p, row, _ in members]
    if category != "CUTTING":
        items = visible_new_issue_requirements(items, category)
        for item, origins in _semi_items(task, plans, category, public, blockers, options):
            items.append(item)
            sources[item["requirement_id"]] = origins
    return {"items": items, "blockers": blockers, "source_revision_hash": _payload_hash(sorted(sources))}, sources


def _split_by_demand(members, quantity, by_plan, cuts=None):
    # 按排产顺序抵未领量。原管按整根、计件辅料按整数分配。
    remaining, origins = quantity, []
    for index, (plan, row) in enumerate(members):
        need = Decimal(row["order_remaining"])
        if cuts:
            need = (need / cuts).to_integral_value(rounding=ROUND_CEILING) * cuts
        take = remaining if index == len(members) - 1 else min(remaining, need)
        if take:
            by_plan[plan].append({"requirement_id": UUID(row["requirement_id"]), "requested_quantity": take})
            origins.append(source_key(plan.product_line_id, row["requirement_id"]))
            remaining -= take
        if not remaining:
            break
    return origins


def _split_sewing(item, members, quantity, by_plan, counts):
    """共用辅料只领一次，按各色单耗拆回所选产品，再分至同色各部位。"""
    whole = (item["unit"].upper() in PIECE_UNITS | {"根", "套", "张"}
             or item.get("conversion_snapshot", {}).get("integer_required"))
    if whole and quantity != quantity.to_integral_value():
        raise ValidationError({"lines": f"{item['material_name']}须按整数领取。"})
    step = Decimal(1) if whole else Decimal("0.0001")
    groups = defaultdict(list)
    for plan, row in members:
        groups[str(plan.product_line_id)].append((plan, row))
    usage = {option["id"]: option["quantity_per_set"] for option in item["product_color_options"]}
    remaining = quantity
    assigned = defaultdict(Decimal)
    for key in groups:
        if counts[key] and usage[key]:
            needed = Decimal(usage[key]) * counts[key]
            take = min(remaining, needed).quantize(step, rounding=ROUND_HALF_UP)
            assigned[key] += take
            remaining -= take
    # 手填或多领的部分沿用原规则，按所选款色未领需求依次分配，最后一个款色承接超领。
    for index, (key, parts) in enumerate(groups.items()):
        if not remaining:
            break
        need = sum(Decimal(row["order_remaining"]) for _, row in parts)
        gap = max(need.quantize(step, rounding=ROUND_CEILING) - assigned[key], Decimal(0))
        take = remaining if index == len(groups) - 1 else min(remaining, gap)
        assigned[key] += take
        remaining -= take
    origins = []
    for key, parts in groups.items():
        if assigned[key]:
            origins.extend(_split_by_demand(parts, assigned[key], by_plan, 1 if whole else None))
    return origins


def _allocate_semi(line, item, members, by_plan, stock_requests):
    plan, row = members[0]
    quantity = line["requested_quantity"]
    direct = line.get("source_kind") == "CUTTING_DIRECT"
    if direct and "direct_available_quantity" not in row:
        raise ValidationError({"lines": "只有可直交的裁片可以选择裁剪直交。"})
    if quantity != quantity.to_integral_value():
        raise ValidationError({"lines": "半成品请按整数数量领取。"})
    pool = "direct:" + row["requirement_id"] if direct else row["stock_item_id"]
    stock_requests[pool] += quantity
    limit = row["direct_available_quantity"] if direct else row["max_issue_quantity"]
    if stock_requests[pool] > Decimal(limit):
        raise ValidationError({"lines": f"{row['material_name']}超过本次可领取数量。"})
    if len(members) > 1:
        return {"id": item["requirement_id"], "origins": _split_by_demand(members, quantity, by_plan),
                "quantity": str(quantity), "pool": pool, "semi": True, "source_kind": "STOCK", "color": item["color"],
                "required_quantity": item["required_quantity"],
                "tube_components": [[str(p.product_line_id), part["conversion_snapshot"]["component_identity"],
                                     part["conversion_snapshot"]["public_identity"]["unit_id"]] for p, part in members]}
    # 旧库按库区拆回原余额行，公共库存由原半成品审核流程分配。
    balances = row.get("semi_balance_allocations") or [
        {"balance_id": row["requirement_id"], "max_issue_quantity": limit}]
    origins = []
    remaining = quantity
    for balance in balances:
        take = min(remaining, Decimal(balance["max_issue_quantity"]))
        if not take:
            continue
        part = {"requirement_id": UUID(balance["balance_id"]), "requested_quantity": take}
        if direct:
            part["source_kind"] = "CUTTING_DIRECT"
        by_plan[plan].append(part)
        origins.append(source_key(plan.product_line_id, balance["balance_id"]))
        remaining -= take
        if not remaining:
            break
    return {"id": item["requirement_id"], "origins": origins, "quantity": str(quantity), "pool": pool,
            "semi": True, "source_kind": "CUTTING_DIRECT" if direct else "STOCK", "color": item["color"]}


def allocate(lines, available, sources, *, sewing_counts=None, piece_counts=None):
    by_plan, selected, stock_requests = defaultdict(list), [], defaultdict(Decimal)
    counts = {row["product_line_id"]: row["count"] for row in sewing_counts or []}
    piece_ids = {row["product_line_id"] for row in piece_counts or []}
    for line in lines:
        key, quantity = str(line["requirement_id"]), line["requested_quantity"]
        item = available.get(key)
        if not item:
            raise MaterialIssueConflict("材料或排产来源已变化，请刷新后重新选择。")
        members = sources[key] if item["section_code"] != "PACKAGING" else []
        if sewing_counts is not None:
            pieces = item["line_type"] == "SEMI" and piece_counts is not None
            allowed = piece_ids if pieces else counts
            members = [(p, r) for p, r in members if str(p.product_line_id) in allowed]
            if not members:
                field = "sewing_piece_set_counts" if pieces else "sewing_set_counts"
                raise ValidationError({field: f"{item['material_name']}不属于本次选择的产品颜色。"})
        if item["line_type"] == "SEMI":
            selected.append(_allocate_semi(line, item, members, by_plan, stock_requests))
            continue
        if line.get("source_kind") == "CUTTING_DIRECT":
            raise ValidationError({"lines": "原材料不能选择裁剪直交。"})
        if item["section_code"] == "PACKAGING":
            # 整单包材共用一份需求，保存时沿用包材的实物、库存和剩余额度校验。
            by_plan[None].append(line)
            selected.append({"id": key, "origins": [key], "quantity": str(quantity), "packaging": True})
            continue
        snapshot = item.get("conversion_snapshot", {})
        identity = snapshot.get("public_identity")
        pool = identity["identity_key"] if identity else item["stock_item_id"]
        pipe = snapshot.get("kind") == "PIPE"
        cuts = Decimal(snapshot["pieces_per_bar"]) if pipe else 1
        if pipe:
            if quantity % cuts:
                raise ValidationError({"lines": "管材请按整根可切支数领取。"})
            pool = f"{pool}:{snapshot['raw_bar_length_m']}"
        stock_requests[pool] += quantity / cuts
        if stock_requests[pool] * cuts > Decimal(item["max_issue_quantity"]):
            raise ValidationError({"lines": f"{item['material_name']}的整单领取数量超过当前可领库存。"})
        if sewing_counts is not None:
            origins = _split_sewing(item, members, quantity, by_plan, counts)
        else:
            origins = _split_by_demand(members, quantity, by_plan, cuts if pipe else None)
        selected.append({
            "id": key, "origins": origins, "quantity": str(quantity), "pool": pool,
            "catalog": bool(identity or pipe), "required_quantity": item["required_quantity"],
            "sources": [[str(plan.product_line_id), row["requirement_id"]] for plan, row in sources[key]],
            "color": item["color"], "specification": item["specification"],
        })
    return by_plan, selected


def order_amounts(root):
    """包括本次未分到数量的款。待审时排除本单，出库时冻结实发后的合计。"""
    groups = [group for group in root.assembly_batch["lines"] if not group.get("semi") and not group.get("packaging")]
    catalog_ids = set()
    ordinary = defaultdict(set)
    for group in groups:
        for product_id, req_id in group["sources"]:
            if group["catalog"]:
                catalog_ids.add(UUID(req_id))
            else:
                ordinary[product_id].add(UUID(req_id))
    usage = {}
    if catalog_ids:
        pending, _ = pending_issue_quantities(requirement_ids=catalog_ids)
        for req in OrderMaterialRequirement.objects.filter(pk__in=catalog_ids):
            usage[str(req.product_line_id), str(req.pk)] = (
                req.internal_issued_quantity, req.outsourcing_issued_quantity, pending.get(req.pk, 0))
    for product_id, ids in ordinary.items():
        parts = product_material_usage_parts(product_id, ids)
        for req_id in ids:
            usage[product_id, str(req_id)] = tuple(amount[req_id] for amount in parts)
    result = {}
    for group in groups:
        amounts = [usage.get(tuple(pair), (0, 0, 0)) for pair in group["sources"]]
        internal, external, pending = map(sum, zip(*amounts))
        if root.status == MaterialIssueStatus.PENDING_REVIEW:
            pending -= Decimal(group["quantity"])
        result[group["id"]] = _amounts(Decimal(group["required_quantity"]), internal, external, pending)
    tubes = [group for group in root.assembly_batch["lines"] if group.get("tube_components")]
    if tubes:
        from .public_semi_requirements import assembly_tube_usage
        issued, reserved = assembly_tube_usage(root, {tuple(key) for g in tubes for key in g["tube_components"]})
        for group in tubes:
            keys = [tuple(key) for key in group["tube_components"]]
            result[group["id"]] = _amounts(Decimal(group["required_quantity"]), sum(issued[k] for k in keys),
                                           0, sum(reserved[k] for k in keys))
    return result
