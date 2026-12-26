"""旧写法清理：按用户同意的批次改选项和单据里的文字，一个事务里改完并自己核对，有一条不对就整笔撤回。

只改写法，不动数量、金额、来源关系。财务应付、日志和已经导出的文件保留当时的原样。
"""
from collections import defaultdict
import re
import uuid

from django.apps import apps
from django.db import connection, transaction
from django.db.models import JSONField
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.core.audit import write_audit_log
from apps.organizations.models import Employee

from .models import MaterialAttributeValue, MaterialCatalog
from .writing import compare_key, display_value
from .writing_cleanup import DUPLICATES, NAME, NAME_TEXTS, NAMES, build_plan, chosen, document_uses, rewritten


# 逐个看过、知道怎么改的表。清单里冒出别的表就停下，先弄清楚它有没有另存的摘要或校验码。
KNOWN = ("boms.BomLine", "inventory.MaterialInboundLine", "inventory.MaterialTransferLine", "inventory.PublicStockBalance",
         "inventory.PublicStockMovement", "material_issues.MaterialIssueLine", "material_issues.OrderMaterialRequirement",
         "material_issues.RequirementContribution", "outsourcing.TubeOutsourcingMaterial", "procurement.PurchaseGroupLine",
         "procurement.PurchaseOrderLine", "procurement.SupplierPurchaseSheet")
TEXTS = {"material", "specification", "material_snapshot", "specification_snapshot", *NAME_TEXTS}


class CleanupStopped(Exception):
    """没有改，或者已经整笔撤回。"""


def _require(problems, message):
    if problems:
        shown = "；".join(str(item) for item in list(problems)[:10])
        raise CleanupStopped(f"{message}（{len(problems)} 处）：{shown}")


def _lock():
    from apps.boms.models import BomAttributeAlias, BomConfirmation
    from apps.inventory.public_stock_cutover import lock_stock_writes, require_business_stock_write
    lock_stock_writes(exclusive=True)  # 带 10 秒等锁上限，等不到就放弃
    require_business_stock_write()
    models = [MaterialCatalog, MaterialAttributeValue, BomAttributeAlias, BomConfirmation, *map(apps.get_model, KNOWN)]
    with connection.cursor() as cursor:
        # 别人照常能看，只是这几秒里存不进去，免得改到一半又写进旧写法。
        cursor.execute(f"LOCK TABLE {', '.join(model._meta.db_table for model in models)} IN SHARE ROW EXCLUSIVE MODE")


def _open_issue_lines(ids):
    from apps.material_issues.models import MaterialIssueLine
    return MaterialIssueLine.objects.filter(pk__in=ids, issue__status__in=["DRAFT", "PENDING_REVIEW"]).values_list("issue__issue_number", flat=True)


def _stop_if_unsafe(plan, rows, mapping):
    _require([f"{name}：{text}" for name, found in plan["clashes"].items() for text in found], "改完会撞在一起")
    used = defaultdict(set)
    for row in rows:
        for table, ids in row["uses"].items():
            used[table] |= set(ids)
    _require(sorted(set(used) - set(KNOWN)), "这些表还没核对过怎么改")
    _require(_open_issue_lines(used["material_issues.MaterialIssueLine"]), "这些领料单还没发完，发完再改")
    from apps.inventory.models import PublicStockBalance
    _require(PublicStockBalance.objects.filter(pk__in=used["inventory.PublicStockBalance"]).exclude(
        stock_kind="CATALOG_RAW").values_list("pk", flat=True), "这些是加工后的库存，身份里另存了加工属性")
    _require(_fabric_pieces(mapping, copied=True), "这些裁片的选料里也带着面料的旧写法")
    return used


def _fabric_pieces(mapping, *, copied=False):
    """跟着面料走的裁片。材质文字存在裁片行上，选料里正常不带。"""
    from apps.boms.models import BomLine
    result = []
    for piece in BomLine.objects.filter(fabric_source_line__isnull=False).select_related("fabric_source_line"):
        fabric = piece.fabric_source_line.material_selection_snapshot or {}
        texts = {(key, text): mapping[str(fabric.get("catalog_id")), key, text] for key, text in (fabric.get("attributes") or {}).items()
                 if (str(fabric.get("catalog_id")), key, text) in mapping}
        if copied:
            attributes = (piece.material_selection_snapshot or {}).get("attributes") or {}
            result += [piece.pk for (key, text) in texts if attributes.get(key) == text]
        elif new := texts.get(("material", piece.material)):
            result.append((piece, new))
    return result


def _rename_options(rows, operator):
    from apps.boms.models import BomAttributeAlias
    options = {str(option.pk): option for option in MaterialAttributeValue.objects.select_related("catalog").filter(
        pk__in=[row["option_id"] for row in rows])}
    archived, groups = [], defaultdict(list)
    for row in rows:
        if row["batch"] == NAMES:
            _rename_catalog(row)
            continue
        option = options[row["option_id"]]
        if row["after"] is None:
            _archive(option, row["note"], operator)
            archived.append(str(option.pk))
        elif row["batch"] == DUPLICATES:
            groups[option.catalog_id, option.scope, option.field_key, option.parent_id, option.color_card, option.color_code,
                   row["after"]].append((row, option))
        else:
            _rename(option, row["after"])
    for (catalog, scope, key, parent, card, code, text), members in groups.items():
        # 留下的那个本来就是规范写法时不在清单里；单据只认文字，留哪一条选项记录都一样。
        keep = MaterialAttributeValue.objects.filter(
            catalog_id=catalog, scope=scope, field_key=key, parent_id=parent, color_card=card, color_code=code, value=text,
            product_color__isnull=True, archived_at__isnull=True).first()
        keep = keep or next(option for row, option in members if row["note"].startswith("留下"))
        for _, option in members:
            if option.pk == keep.pk:
                continue
            _require(option.dimensions.values_list("value", flat=True), f"“{option.value}”下面还有截面尺寸，不能直接合并")
            _archive(option, f"和“{text}”是同一个，只差写法", operator)
            BomAttributeAlias.objects.filter(option=option, value=option.value).update(option=keep, value=text)
            archived.append(str(option.pk))
        if keep.value != text:
            _rename(keep, text)
    for catalog in MaterialCatalog.objects.filter(pk__in={option.catalog_id for option in options.values()}):
        catalog.save(update_fields=["updated_at"])  # 正开着的编辑页要重新读选项
    return archived


def _archive(option, reason, operator):
    if option.archived_at is None:
        option.archived_at, option.archived_by_employee, option.archive_reason = timezone.now(), operator, reason
        option.save(update_fields=["archived_at", "archived_by_employee", "archive_reason", "updated_at"])


def _rename_catalog(row):
    from apps.boms.models import BomAttributeAlias
    MaterialCatalog.objects.filter(pk=row["option_id"], name=row["before"]).update(name=row["after"], updated_at=timezone.now())
    BomAttributeAlias.objects.filter(option__catalog_id=row["option_id"], catalog_name=row["before"]).update(catalog_name=row["after"])


def _rename(option, text):
    from apps.boms.models import BomAttributeAlias
    BomAttributeAlias.objects.filter(option=option, value=option.value).update(value=text)
    option.value = text
    option.save(update_fields=["value", "updated_at"])


def _rewrite_documents(used, mapping):
    from apps.inventory.services import _material_search_text
    from apps.reference_data.pinyin_search import build_pinyin_search
    changed = defaultdict(list)
    for table, ids in used.items():
        model = apps.get_model(table)
        fields = [field.name for field in model._meta.concrete_fields
                  if isinstance(field, JSONField) or field.name in TEXTS or field.name == "identity_key"]
        for record in model._base_manager.filter(pk__in=ids):
            before = {field: getattr(record, field) for field in fields}
            after = rewritten({**before, "material_catalog_id": getattr(record, "material_catalog_id", None)}, mapping)
            values = {field: after[field] for field in fields if after[field] != before[field]}
            if not values:
                raise CleanupStopped(f"{table} {record.pk} 在清单里，却没有要改的内容。")
            if table == "inventory.MaterialInboundLine":
                for field, value in values.items():
                    setattr(record, field, value)
                values["material_pinyin_search"] = build_pinyin_search(_material_search_text(record))
            if table == "procurement.SupplierPurchaseSheet":
                values["updated_at"] = timezone.now()  # 正开着的采购表要重新读
            model._base_manager.filter(pk=record.pk).update(**values)
            entry = {"id": str(record.pk), "fields": sorted(values)}
            if "identity_key" in values:
                entry["identity_key"] = [before["identity_key"], values["identity_key"]]
            changed[table].append(entry)
    return changed


def _rewrite_confirmations(mapping):
    """BOM 确认留底也跟着换，不然下次确认会把换写法当成换料，要人填原因。"""
    from apps.boms.models import BomConfirmation
    by_catalog = defaultdict(list)
    for (catalog, key, text), new in mapping.items():
        by_catalog[catalog].append((key, text, new))
    changed = []
    for record in BomConfirmation.objects.all():
        lines = [_confirmed_line(line, by_catalog.get(line["material_key"][0], ())) for line in record.content.get("lines", [])]
        if lines != record.content.get("lines", []):
            BomConfirmation.objects.filter(pk=record.pk).update(content={**record.content, "lines": lines})
            changed.append(str(record.pk))
    return changed


def _confirmed_line(line, changes):
    for key, text, new in changes:
        if key == NAME:
            if text in (line["name"], line["material"][:len(text)]):
                line = {**line, "name": new if line["name"] == text else line["name"],
                        "material": f"{new}{line['material'][len(text):]}" if line["material"].startswith(text) else line["material"]}
            continue
        old = f"{key}={compare_key(text, key)}"
        # 留底是按当时的规则存的，“配19圆管”那时还不会补 ∅，所以原文也认。
        if part := next((part for part in line["material_key"] if part in (old, f"{key}={text.lower()}")), None):
            parts = [f"{key}={compare_key(new, key)}" if item == part else item for item in line["material_key"] if new or item != part]
            shown = f" {line['material']} ".replace(f" {text} ", f" {new} " if new else " ", 1)[1:-1]
            line = {**line, "material_key": parts, "material": shown}
    return line


def _stock():
    from apps.inventory.models import PublicStockBalance
    return {str(pk): values for pk, *values in PublicStockBalance.objects.values_list(
        "pk", "stock_kind", "unit_id", "zone_id", "quality", "quantity", "meter_quantity", "weight_quantity")}


def _broken_identities():
    from apps.inventory.catalog_stock_identity import CATALOG_STOCK_KINDS, validate_catalog_stock_identity
    from apps.inventory.models import PublicStockBalance
    broken = set()
    for row in PublicStockBalance.objects.filter(stock_kind__in=CATALOG_STOCK_KINDS):
        try:
            validate_catalog_stock_identity({
                "stock_kind": row.stock_kind, "identity_key": row.identity_key, "identity_snapshot": row.identity_snapshot,
                "raw_material_id": None, "raw_bar_length_m": row.raw_bar_length_m, "unit_id": str(row.unit_id)})
        except (ValidationError, ValueError, KeyError, TypeError):
            broken.add(str(row.pk))
    return broken


class _Undo(Exception):
    pass


def _purchases_after_refresh(operator):
    """每张还开着的采购单和 BOM 对一遍，看会变成什么样，然后撤回。清理前后两次应当一模一样。"""
    from apps.procurement.models import PurchaseGroup, PurchaseScope
    from apps.procurement.task_ordering import product_sources, production_tasks_with_purchase_sources, refresh_group
    from apps.production_tasks.models import ProductionTask
    result = {}
    groups = PurchaseGroup.objects.filter(purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
                                          manual_completed_at__isnull=True, combined_into_sources__isnull=True)
    for pk, task_id in groups.order_by("created_at", "id").values_list("pk", "production_task_id"):
        try:
            with transaction.atomic():
                task = production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=task_id)).get()
                group = PurchaseGroup.objects.get(pk=pk)
                changed = refresh_group(group, task, product_sources(task), actor_employee=operator, request=None)
                result[str(pk)] = (changed, [tuple(map(str, row)) for row in group.lines.order_by("line_number").values_list(
                    "line_number", "required_quantity", "source_unit_text", "order_terms", "skip_reason", "problem_reason")])
                raise _Undo
        except _Undo:
            continue
        except (APIException, ValueError, KeyError) as error:
            result[str(pk)] = type(error).__name__
    return result


def _leftovers(value, old, catalog=""):
    """选料和它旁边另存的文字里，还剩下的这个品名的旧写法。"""
    if isinstance(value, dict):
        if "catalog_id" in value and "attributes" in value:
            catalog = str(value["catalog_id"])
        for _, own, _ in chosen(value):
            catalog = own
        for item in value.values():
            yield from _leftovers(item, old, catalog)
    elif isinstance(value, list):
        for item in value:
            yield from _leftovers(item, old, catalog)
    elif isinstance(value, str) and old.get(catalog):
        yield from (text for text in old[catalog] if text == value or f" / {text} / " in f" / {value} / ")


def _check(changed, mapping, before, operator):
    _require([f"{table} {text}" for (catalog, key, text), tables in document_uses().items() if (catalog, key, text) in mapping
              for table in tables], "改完还能搜到旧写法")
    old = defaultdict(set)
    for catalog, _, text in mapping:
        # “2.0”“4*25”这类短数字可能就是数量，旁边的文字里不按字查；选料本身上一步已经全查过。
        if len(text) >= 4 and re.search(r"[^\d.]", text) and display_value(text) != text:
            old[catalog].add(text)
    found = []
    for table, entries in changed.items():
        model = apps.get_model(table)
        for record in model._base_manager.filter(pk__in=[entry["id"] for entry in entries]).values():
            for text in _leftovers(record, old, str(record.get("material_catalog_id") or "")):
                found.append(f"{table} {record['id']} {text}")
    _require(found, "单据旁边的文字没改干净")
    _require([pk for pk, values in _stock().items() if before["stock"].get(pk) != values] + list(before["stock"].keys() - _stock().keys()),
             "库存的条数或数量变了")
    _require(_broken_identities() - before["broken"], "库存身份重算对不上")
    purchases = _purchases_after_refresh(operator)
    _require([pk for pk, values in purchases.items() if before["purchases"].get(pk) != values], "采购单会被当成换了料")
    return {"stock_rows": len(before["stock"]), "purchase_orders": len(purchases)}


@transaction.atomic
def apply_cleanup(*, batches, fingerprint, operator_code):
    """batches 是批次开头的数字，例如 "1234678"。没有要改的返回 None。"""
    from apps.inventory.public_stock_cutover import require_cutover_operator
    operator = require_cutover_operator(Employee.objects.filter(employee_code=operator_code).first())
    _lock()
    plan = build_plan()
    rows = [row for row in plan["rows"] if row["batch"][0] in batches]
    if not rows:
        return None
    if plan["fingerprint"] != fingerprint:
        raise CleanupStopped("试跑以后数据又变过，指纹对不上。请重新试跑、核对清单再执行。")
    mapping = {(row["catalog_id"], row["field_key"], row["before"]): row["after"] for row in rows if row["before"] != row["after"]}
    used = _stop_if_unsafe(plan, rows, mapping)
    before = {"stock": _stock(), "broken": _broken_identities(), "purchases": _purchases_after_refresh(operator)}

    pieces = _fabric_pieces(mapping)
    archived = _rename_options(rows, operator)
    changed = _rewrite_documents(used, mapping)
    confirmations = _rewrite_confirmations(mapping)
    for piece, text in pieces:
        type(piece).objects.filter(pk=piece.pk).update(material=text)
    checked = _check(changed, mapping, before, operator)

    texts = [{key: row[key] for key in ("batch", "option_id", "catalog_id", "field_key", "before", "after", "note")} for row in rows]
    audit = write_audit_log(
        object_type="MATERIAL_WRITING", object_id=uuid.uuid5(uuid.NAMESPACE_OID, fingerprint), action="NORMALIZED", actor_employee=operator,
        before_data={"fingerprint": fingerprint, "batches": batches, "options": texts},
        after_data={"archived_options": archived, "documents": changed, "fabric_pieces": [str(piece.pk) for piece, _ in pieces],
                    "confirmations": confirmations, "checked": checked})
    return {"options": len(rows) - len(archived), "archived": len(archived), "documents": {table: len(items) for table, items in changed.items()},
            "fabric_pieces": len(pieces), "confirmations": len(confirmations), **checked, "audit_id": str(getattr(audit, "pk", ""))}
