"""把采购的实际情况给做 BOM 的人看。都是系统里已有的数，采购不用另外填。只读，不带供应商和单价。"""
from collections import defaultdict

from apps.boms.material_attributes import bom_attribute_fields
from apps.boms.models import Bom, BomLine
from apps.production_tasks.models import ProductionTask

from .group_selectors import purchase_group_progress, purchase_groups_with_context
from .models import PurchaseGroup, PurchaseGroupLine, PurchaseScope, PurchaseSkipReason
from .selectors import production_tasks_with_purchase_sources
from .task_order_selectors import line_balances, quantity_text
from .task_ordering import problem_text, product_sources

COLOR_FIELDS = ("fabric_color_card", "fabric_color_name", "fabric_color_code", "hardware_color", "plastic_color",
                "accessory_color", "packaging_color", "spray_color")


def _groups(**filters):
    return PurchaseGroup.objects.filter(purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
                                        combined_into_sources__isnull=True, **filters)


def _latest_boms(product_line_ids):
    return Bom.objects.filter(product_line_id__in=product_line_ids, archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-id").distinct("product_line_id")


def purchase_flags(boms):
    """采购标了“有问题”、还没解决的行，按 BOM 列出：{BOM 编号: [{行编号, 一句话}]}。一行采购合并了几张 BOM 的，每张都有。"""
    flagged = defaultdict(list)
    for line in PurchaseGroupLine.objects.exclude(problem_reason="").filter(purchase_group__in=_groups(
            production_task_id__in=boms.order_by().values("production_task_id"), manual_completed_at__isnull=True,
    )).select_related("problem_by_employee"):
        who = f"（{line.problem_by_employee.display_name}）" if line.problem_by_employee_id else ""
        for part in line.source_snapshot.get("source_contributions", []):
            flagged[part["product_line_id"], part["component_identity"]].append(f"采购说{problem_text(line)}{who}")
    if not flagged:
        return {}
    found = defaultdict(list)
    latest = _latest_boms(boms.order_by().values("product_line_id")).values("pk")  # 旧版本不用改，不提示
    lines = BomLine.objects.filter(section__bom__in=boms.order_by().values("pk"), component_identity__in={key[1] for key in flagged}).filter(section__bom__in=latest)
    for line in lines.select_related("section__bom").order_by("section__line_number", "line_number"):
        for text in flagged.get((str(line.section.bom.product_line_id), str(line.component_identity)), []):
            name = (line.material_selection_snapshot or {}).get("name") or line.part_name or "未命名物料"
            found[line.section.bom_id].append({
                "bom_line_id": line.pk, "message": f"{line.section.title}第 {line.line_number} 行「{name}」：{text}"})
    return dict(found)


def _result(row, balance, closed):
    """这一行办完以后和 BOM 差在哪；一样的、还在办的返回空。"""
    if row["problem_reason"]:
        return f"采购说{row['problem_text']}"
    if row["skip_reason"]:
        return f"不买：{PurchaseSkipReason(row['skip_reason']).label}"
    if balance is None or balance.required is None or not balance.parts:
        return ""
    if balance.enough:
        return f"多下 {quantity_text(balance.extra, balance.unit)}" if balance.extra else ""
    # 整张已经人工完成，剩下的不会再买了，才算少下。
    return f"少下 {quantity_text(balance.required - balance.bought, balance.unit)}" if closed else ""


def purchase_results(bom):
    """这张 BOM 里，采购实际和 BOM 不一样的行。旧版本的 BOM 不列，免得拿旧用量去比。"""
    latest = _latest_boms([bom.product_line_id]).first()
    group = purchase_groups_with_context(_groups(production_task_id=bom.production_task_id)).order_by("created_at", "id").first()
    if group is None or latest is None or latest.pk != bom.pk:
        return []
    task = production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=bom.production_task_id)).get()
    saved = {line.pk: line for line in group.lines.all()}
    rows = [{**row, "skip_reason": saved[row["id"]].skip_reason, "problem_reason": saved[row["id"]].problem_reason,
             "problem_text": problem_text(saved[row["id"]])} for row in purchase_group_progress(group)["lines"]]
    balances = line_balances(group, rows, product_sources(task))
    lines = {str(line.component_identity): line for line in BomLine.objects.filter(section__bom=bom).select_related("section")}
    product, result = str(bom.product_line_id), []
    # 整张标为已采购的是在系统外买的，买了多少系统不知道，不能说少下。
    closed = bool(group.manual_completed_at) and not group.ordered_offline
    for row in rows:
        parts = row["source_snapshot"].get("source_contributions", [])
        line = next((lines[part["component_identity"]] for part in parts
                     if part["product_line_id"] == product and part["component_identity"] in lines), None)
        balance = balances.get(row["id"])
        text = _result(row, balance, closed) if line else ""
        if not text:
            continue
        others = len({part["product_line_id"] for part in parts} - {product})
        fields = {item["key"]: item["value"] for item in bom_attribute_fields(line)}
        unit = row["source_unit_text"]
        required = balance.required if balance else row["required_quantity"]
        result.append({
            "bom_line_id": line.pk, "section": line.section.title.strip(),
            "name": (line.part_name if line.section.section_type == "PROFILE" else
                     (line.material_selection_snapshot or {}).get("name") or line.part_name) or "未命名物料",
            "specification": fields.get("specification", ""),
            "color": " ".join(dict.fromkeys(fields[key] for key in COLOR_FIELDS if key in fields)),
            "required": quantity_text(required, unit) if required is not None else "",
            "ordered": quantity_text(balance.bought, unit) if balance and balance.bought else "",
            "result": text + (f"（和另外 {others} 款合并下单）" if others else ""),
        })
    return result
