"""按任务读取仓库可收物料。采购数量和历史收货不参与需求计算。"""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import json

from django.db.models import F, Q
from django.db.models.functions import Trim

from apps.boms.models import Bom, BomLine, BomStatus
from apps.procurement.group_services import SOURCE_FIELDS, bom_group_line_snapshot, source_issues
from apps.procurement.models import PurchaseGroup, PurchaseOrderStatus, PurchaseScope
from apps.procurement.set_pricing import material_calculation_snapshot
from apps.procurement.multi_bom_sources import merge_purchase_snapshots, purchase_merge_key
from apps.procurement.purchase_scope import is_packaging_snapshot
from apps.procurement.services import NON_PURCHASABLE_BOM_SECTION_TITLES, _source_line

from .models import PURCHASE_RECEIVING_SECTION_NAMES
from .purchase_receiving_sections import with_receiving_section


def line_key_for_snapshot(snapshot):
    """采购合并身份与数量、来源顺序、供应商无关。小数经数据库回读后精度可能不同。"""
    key = purchase_merge_key(snapshot)
    encoded = json.dumps(key, ensure_ascii=False, separators=(",", ":"),
                         default=lambda number: format(number.normalize(), "f"))
    return sha256(encoded.encode()).hexdigest()


def _packaging_sources(task_ids):
    # 已经建立包材需求的产品以保存的规格和实际保留量为准，零保留量也要覆盖原 BOM。
    groups = PurchaseGroup.objects.filter(
        production_task_id__in=task_ids, purchase_scope=PurchaseScope.PACKAGING,
        archived_at__isnull=True, combined_into_sources__isnull=True,
    ).prefetch_related("bom_sources", "lines").order_by("created_at", "pk")
    covered, sources = set(), []
    for group in groups:
        covered.update(member.product_line_id_snapshot for member in group.bom_sources.all())
        if group.product_line_id_snapshot:
            covered.add(group.product_line_id_snapshot)
        if group.compatibility_issues:
            continue
        for line in group.lines.all():
            saved = line.source_snapshot
            if line.compatibility_issues or not is_packaging_snapshot(saved) or saved.get("purchase_required") is False:
                continue
            quantity = saved.get("packaging_required_quantity", saved.get("required_quantity", line.required_quantity))
            if quantity is None or Decimal(str(quantity)) <= 0:
                continue
            # 人工新增或替换包材可以没有 BOM 行，保留采购需求行号及实际关联的产品。
            snapshot = {**saved, "required_quantity": str(quantity), "purchase_group_line_id": str(line.pk)}
            snapshot.setdefault("component_identity", None)
            sources.append((group.production_task_id, snapshot))
    return covered, sources


def _source_rows(task_ids, categories):
    sections = set(PURCHASE_RECEIVING_SECTION_NAMES)
    if categories is not None:
        sections.intersection_update(categories)
    if not task_ids or not sections:
        return BomLine.objects.none(), []
    covered, packaging = _packaging_sources(task_ids) if "PACKAGING" in sections else (set(), [])
    # 先找各款最新版本，再校验状态和订单数量，不能退回旧的已确认版。
    latest = Bom.objects.filter(
        production_task_id__in=task_ids, archived_at__isnull=True,
    ).order_by("product_line_id", "-version_number", "-pk").distinct("product_line_id").values("pk")
    rows = BomLine.objects.filter(
        Q(raw_values__purchase_required__isnull=True) | ~Q(raw_values__purchase_required=False),
        section__bom_id__in=latest, section__bom__status=BomStatus.VERIFIED,
        section__bom__product_line__production_task_id=F("section__bom__production_task_id"),
        section__bom__order_quantity=F("section__bom__product_line__quantity"),
    ).alias(
        section_type_snapshot=F("section__section_type"), section_title_snapshot=Trim("section__title"),
        category_snapshot=F("category"),
    ).exclude(section_title_snapshot__in=NON_PURCHASABLE_BOM_SECTION_TITLES)
    rows = with_receiving_section(rows).filter(receiving_section__in=sections)
    if covered:
        rows = rows.exclude(receiving_section="PACKAGING", section__bom__product_line_id__in=covered)
    return rows, packaging


def task_section_choices(tasks, categories):
    """搜索只取任务和分区，不为列表中每个任务构造完整采购快照。"""
    rows, packaging = _source_rows([task.pk for task in tasks], categories)
    choices = defaultdict(set)
    for task_id, section in rows.order_by().values_list("section__bom__production_task_id", "receiving_section").distinct():
        choices[task_id].add(section)
    for task_id, _ in packaging:
        choices[task_id].add("PACKAGING")
    return dict(choices)


def _merged_source(section, key, sources):
    result = merge_purchase_snapshots(sources)
    # 保存直收时会剔除嵌套快照，人工调整的包材需要保留需求行和对应产品。
    if section == "PACKAGING":
        for item in result["source_contributions"]:
            source = item["source_snapshot"]
            if "purchase_group_line_id" in source:
                item["purchase_group_line_id"] = source["purchase_group_line_id"]
            if source.get("packaging_product_ids"):
                item["packaging_product_ids"] = source["packaging_product_ids"]
            elif source.get("source_contributions"):
                item["packaging_product_ids"] = [part["product_line_id"] for part in source["source_contributions"]]
                item["bom_line_ids"] = [part["bom_line_id"] for part in source["source_contributions"]]
    return {**result, "receiving_section": section, "line_key": key}


def task_sources(task, categories, *, warnings=None):
    materials, issues = sources_by_task([task.pk], categories)
    if warnings is not None:
        warnings.extend(issues.get(task.pk, []))
    return materials.get(task.pk, [])


def sources_by_task(task_ids, categories):
    """同一任务的分区填写页和整单列表使用相同的来源、合并规则和计量依据。"""
    rows, packaging = _source_rows(task_ids, categories)
    materials = defaultdict(list)
    issues = defaultdict(list)
    for line in rows.select_related("section__bom__product_line").order_by(
        "section__bom__product_line__line_number", "section__line_number", "line_number", "pk",
    ):
        bom = line.section.bom
        item = _source_line(bom, line.section, line, bom.product_line)
        calculation = item.get("calculation_snapshot") or {}
        if item["quantity_parse_status"] != "READY" or not item["required_quantity"]:
            missing_weight = (calculation.get("measurement_kind") == "HARDWARE_WEIGHT"
                              and not calculation.get("hardware_unit_weight_kg")
                              and str(line.unit).upper() not in {"KG", "千克", "公斤"})
            reason = "缺少单重，无法按公斤换算件数" if missing_weight else "请核对 BOM 用量和计量依据"
        else:
            snapshot = bom_group_line_snapshot(item)
            if not source_issues(snapshot):
                materials[bom.production_task_id, line.receiving_section, line_key_for_snapshot(snapshot)].append(snapshot)
                continue
            reason = "请核对 BOM 材料档案和单位"
        issues[bom.production_task_id].append(f"{bom.bom_number} 第{line.line_number}行 {line.part_name} {reason}")
    for task_id, snapshot in packaging:
        key = (task_id, "PACKAGING", line_key_for_snapshot(snapshot))
        # 未调整过的合并需求仍按每款原始用量追溯。人工调整的保留量只记一次。
        if snapshot.get("source_contributions") and "packaging_required_quantity" not in snapshot:
            for part in snapshot["source_contributions"]:
                materials[key].append({**part["source_snapshot"], "purchase_group_line_id": snapshot["purchase_group_line_id"]})
        else:
            materials[key].append(snapshot)
    result = defaultdict(list)
    for (task_id, section, key), sources in materials.items():
        result[task_id].append(_merged_source(section, key, sources))
    return result, issues

def add_saved_sources(materials, lines, roots):
    """BOM 变更后仍能按原采购保存的材料收货，不按名称猜测、也不重复增加需求量。"""
    known = {task_id: {row["line_key"] for row in rows} for task_id, rows in materials.items()}
    for line in lines:
        if (line.purchase_order.status not in (PurchaseOrderStatus.PURCHASING, PurchaseOrderStatus.SUBMITTED)
                or not line.actual_purchase_quantity or not line.source_unit_text
                or line.receiving_section not in PURCHASE_RECEIVING_SECTION_NAMES
                or line.section_type_snapshot == "PROFILE" and line.pk not in roots):
            continue
        from .direct_receipt_totals import _identity
        key = _identity(line)
        task_id = line.purchase_order.production_task_id
        keys = known.setdefault(task_id, set())
        if not key or key in keys:
            continue
        source = {field: getattr(line, field) for field in SOURCE_FIELDS}
        source.update(line_key=key, receiving_section=line.receiving_section,
                      calculation_snapshot=material_calculation_snapshot(line.calculation_snapshot),
                      source_contributions=line.calculation_snapshot.get("group_source_contributions", []))
        materials[task_id].append(source)
        keys.add(key)
