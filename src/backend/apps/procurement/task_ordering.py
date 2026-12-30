"""一张生产任务单一张采购单：打开时自动建好，没下单的行跟着最新确认的 BOM 走，按一次“下单”完成确认和发布。

底层仍是 PurchaseGroup、PurchaseOrder、SupplierPurchaseSheet 三张表，这里只管采购员看到的这一层。
包材需求、打样采购不走这里。
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.boms.models import Bom, BomLine, BomStatus
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.material_catalog.snapshots import renamed_catalogs
from apps.production_tasks.models import ProductionTask, ProductionTaskProduct
from apps.products.material_identity import lock_bom_line_material_identities

from .group_services import (
    _combined_revision, _confirm_orders_with_default_sheets, _group_members, _save_group_line, _task_groups,
    create_purchase_batch,
)
from .models import (
    PurchaseBatchType, PurchaseGroup, PurchaseGroupBomSource, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine,
    PurchaseOrderStatus, PurchaseScope, Supplier, SupplierPurchaseSheet, SupplierPurchaseSheetStatus,
)
from .multi_bom_sources import merge_purchase_snapshots, purchase_merge_key
from .purchase_line_check import check_bom_purchase_lines
from .purchase_scope import is_packaging_snapshot
from .selectors import production_tasks_with_purchase_sources
from .services import _latest_bom_for_product, _purchase_source_revision, next_purchase_order_number, purchasable_task_statuses
from .tracking_hooks import defer_supplier_tracking, wake_supplier_tracking_worker


ORDERED_STATUSES = (PurchaseOrderStatus.SUBMITTED, PurchaseOrderStatus.PURCHASING, PurchaseOrderStatus.COMPLETED)
OFFLINE_REMARK = "标为已采购"
QUANTITY_TERMS = ("actual_purchase_quantity", "actual_bar_count", "extra")


@dataclass
class ProductSource:
    """一款产品当前能不能采购，以及逐行检查的结果。"""
    product: object
    bom: object | None
    blocked: str = ""
    lines: list = field(default_factory=list)


def product_sources(task):
    """task 须带 production_tasks_with_purchase_sources 的预取。整款的问题只挡这一款。"""
    # 最早的采购单没有归到任务单名下，认不出买的是哪一行，这一款不能当作没买过。
    legacy = {line.product_line_id_snapshot: order.order_number for order in task.purchase_source_orders
              if not order.purchase_group_id and not order.archived_at for line in order.lines.all()}
    result = []
    for product in task.purchase_source_products:
        bom = _latest_bom_for_product(product)
        source = ProductSource(product, bom)
        if product.pk in legacy:
            source.blocked = f"以前已经在采购单 {legacy[product.pk]} 里买过"
        elif bom is None:
            source.blocked = "还没有 BOM"
        elif bom.status != BomStatus.VERIFIED:
            source.blocked = "BOM 还没确认"
        elif Decimal(bom.order_quantity) != Decimal(product.quantity):
            source.blocked = "BOM 数量和订单数量不一致"
        else:
            source.lines = check_bom_purchase_lines(bom, product)
        result.append(source)
    return result


def ordered_quantities(line, orders=None):
    """已正式下单的数量和根数。草稿和归档的不算。"""
    quantity, bars = Decimal(0), 0
    for item in (line.batch_lines.select_related("purchase_order") if orders is None else orders):
        if item.purchase_order.archived_at or item.purchase_order.status not in ORDERED_STATUSES:
            continue
        quantity += item.actual_purchase_quantity or 0
        bars += item.actual_bar_count or 0
    return quantity, bars


def fully_ordered(required, suggested_bars, quantity, bars):
    # 管材按根数看有没有买够，公斤数四舍五入的尾数不该把整张单子留在待下单里。
    return required is not None and quantity > 0 and (quantity >= required or bool(suggested_bars) and bars >= int(suggested_bars))


def _suggested_bars(snapshot):
    return snapshot.get("suggested_bar_count") if snapshot.get("section_type_snapshot") == "PROFILE" else None


def _own_line(line):
    """包材和人工添加的行有自己的办理入口。"""
    snapshot = line.source_snapshot
    return isinstance(snapshot, dict) and snapshot.get("packaging_origin") != "MANUAL" and not is_packaging_snapshot(snapshot)


def _lock_task(task_id, allowed_task_ids):
    task = ProductionTask.objects.select_for_update().filter(
        pk=task_id, pk__in=allowed_task_ids, archived_at__isnull=True).first()
    if task is None:
        raise NotFound("生产任务单不存在或不在当前账号的数据范围内。")
    list(ProductionTaskProduct.objects.select_for_update().filter(production_task=task).order_by("id"))
    list(Bom.objects.select_for_update().filter(production_task=task).order_by("id"))
    lock_bom_line_material_identities(list(
        BomLine.objects.select_for_update().filter(section__bom__production_task=task).order_by("id")))
    return production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=task.pk)).get()


def _task_group(task):
    groups = list(_task_groups(task, PurchaseScope.STANDARD))
    if len(groups) > 1:
        raise Conflict("这张任务单以前建过多张采购单，请联系管理员合并后再下单。")
    return groups[0] if groups else None


def _fold_drafts(group, actor_employee, request):
    """旧页面留下的草稿采购单并回采购单，已填的供应商、数量、单价、交期一样不丢。"""
    drafts = list(PurchaseOrder.objects.select_for_update(of=("self",)).filter(
        purchase_group=group, status=PurchaseOrderStatus.DRAFT, archived_at__isnull=True,
        supplier_purchase_sheets__isnull=True, material_inbounds__isnull=True, returns__isnull=True,
    ).order_by("created_at", "id"))
    for order in drafts:
        lines = list(order.lines.select_for_update(of=("self",)).select_related("purchase_group_line").order_by("line_number"))
        if any(line.purchase_group_line_id is None for line in lines):
            continue
        for line in lines:
            source = line.purchase_group_line
            source.order_terms = _terms_from_order_line(line)
            source.save(update_fields=["order_terms", "updated_at"])
        before = {
            "order_number": order.order_number, "status": order.status, "batch_number": order.batch_number,
            "purchase_group_id": str(group.pk), "line_count": len(lines), "folded_into_task_order": True,
            "batch_request_id": str(order.batch_request_id) if order.batch_request_id else None,
            "batch_session_id": str(order.batch_session_id) if order.batch_session_id else None,
            "lines": [{"purchase_group_line_id": str(line.purchase_group_line_id), **line.purchase_group_line.order_terms}
                      for line in lines],
        }
        order_id = order.pk
        order.delete()
        write_audit_log(object_type="PURCHASE_ORDER", object_id=order_id, action="DELETED", context_type="PRODUCTION_TASK",
                        context_id=group.production_task_id, actor_employee=actor_employee, before_data=before, request=request)
    return bool(drafts)


def _terms_from_order_line(line):
    pricing = (line.calculation_snapshot or {}).get("set_pricing")
    by_weight = line.source_unit_text == "KG"
    return _clean_terms({
        "supplier_id": line.supplier_id, "delivery_date": line.delivery_date,
        "actual_purchase_quantity": line.actual_purchase_quantity,
        "actual_bar_count": None if by_weight else line.actual_bar_count,
        "unit_price": None if pricing else line.unit_price, "set_pricing": pricing,
    })


def _clean_terms(terms):
    result = {}
    for key, value in terms.items():
        if value in (None, "", False):
            continue
        if isinstance(value, Decimal):
            value = format(value.normalize(), "f")
        elif key == "set_pricing":
            value = {"anchor_id": str(value["anchor_id"]), "quantity": value["quantity"], "unit_price": str(value["unit_price"])}
        elif key in ("supplier_id", "delivery_date"):
            value = str(value)
        result[key] = value
    return result


def _drop_broken_sets(lines):
    """套餐里的部件被 BOM 删掉或换掉后，剩下的不能再按原套价。"""
    members = defaultdict(list)
    for line in lines:
        if pricing := line.order_terms.get("set_pricing"):
            members[pricing["anchor_id"]].append(line)
    for anchor, rows in members.items():
        if len(rows) >= 2 and any(str(row.pk) == anchor for row in rows):
            continue
        for row in rows:
            row.order_terms = {key: value for key, value in row.order_terms.items() if key != "set_pricing"}
            row.save(update_fields=["order_terms", "updated_at"])


def _upgrade_single_group(group, lines, products, components):
    """早期单款需求补上逐款来源，之后和多款走同一套规则。数量和已有采购都不变。"""
    for line in lines:
        saved = line.source_snapshot
        if "source_contributions" in saved:
            continue
        original = dict(saved)
        original["bom_line_id"] = str(line.source_bom_line_id_snapshot)
        original.setdefault("component_identity", components.get(line.source_bom_line_id_snapshot))
        product = products.get(str(line.product_line_id_snapshot))
        original.setdefault("product_color", product.color_name_snapshot if product else "")
        if not original.get("bom_id") or not line.source_bom_line_id_snapshot or not original["component_identity"]:
            return False
        if saved.get("purchase_required") is False:
            line.source_snapshot = {**saved, "source_contributions": [],
                                    "external_source_snapshots": [{**original, "purchase_required": True}]}
        else:
            line.source_snapshot = {**saved, **merge_purchase_snapshots([original])}
        line.save(update_fields=["source_snapshot", "updated_at"])
    members = _group_members(group)
    PurchaseGroupBomSource.objects.bulk_create([member for member in members if member._state.adding])
    group.product_line_id_snapshot = group.source_bom_id_snapshot = None
    group.save(update_fields=["product_line_id_snapshot", "source_bom_id_snapshot", "updated_at"])
    return True


def follows_bom(line, orders):
    """这一行能不能跟着 BOM 改。来源对不上的旧数据、下单时没记来源清单的老采购单保持原样。"""
    return not line.compatibility_issues and all(
        (item.calculation_snapshot or {}).get("group_source_contributions") for item in orders)


MATERIAL_FIELDS = ("material_catalog_id", "material_selection_snapshot", "material_attributes_snapshot", "part_name_snapshot",
                   "specification_snapshot", "material_snapshot", "category_snapshot", "raw_material_snapshot")


def _current_key(snapshot, renamed):
    """按现在的品名档案算的物料身份。旧品名归档改名后，料还是同一种。"""
    catalog_id = renamed.get(str(snapshot.get("material_catalog_id")))
    if catalog_id:
        snapshot = {**snapshot, "material_catalog_id": catalog_id,
                    "material_selection_snapshot": {**snapshot["material_selection_snapshot"], "catalog_id": catalog_id}}
    return purchase_merge_key(snapshot)


def renamed_materials(lines, checked):
    return renamed_catalogs({line.source_snapshot.get("material_catalog_id") for line in lines}
                            | {item.snapshot.get("material_catalog_id") for item in checked})


def same_material(line, checked, renamed):
    """采购行和 BOM 这一行是不是同一种料。旧数据算不出来的，当作没换。"""
    try:
        return _current_key(checked.snapshot, renamed) == _current_key(line.source_snapshot, renamed)
    except ValidationError:
        return True


def _keep_ordered_name(saved, fresh):
    """下过单的料，BOM 只是换成了新品名：量跟新 BOM，品名档案沿用下单时的，补买和收货才会记到同一种料上。"""
    old, new = saved["calculation_snapshot"], fresh["calculation_snapshot"]
    return {**fresh, **{key: saved[key] for key in MATERIAL_FIELDS if key in saved},
            "calculation_snapshot": {**new, **{key: old[key] for key in MATERIAL_FIELDS if key in old and key in new}}}


def _dropped_components(snapshot, rows):
    """这一行下过单、现在 BOM 里已经没有的部件，采购页的修改记录要写明已经下了多少。"""
    left = {(row["product_line_id_snapshot"], row["component_identity"]) for row in rows}
    before = [*snapshot.get("dropped_components", []),
              *([item["product_line_id"], item["component_identity"]] for item in snapshot["source_contributions"])]
    return [list(part) for part in dict.fromkeys(map(tuple, before)) if part not in left]


def _refresh_lines(group, sources):
    """让每一行等于最新确认的 BOM。返回变过的行数。

    下过单的行，物料没换时更新需求量：加了就还要买差额，少了就算多下，已经下出去的单不动。
    BOM 正在改（没确认）的产品保持原样，页面上另外挡住。
    """
    ready = {str(item.product.pk): item for item in sources if not item.blocked}
    desired = {(pk, line.component): line for pk, item in ready.items() for line in item.lines if not line.problem}
    lines = [line for line in group.lines.select_for_update().order_by("line_number") if _own_line(line)]
    order_lines = defaultdict(list)
    for item in PurchaseOrderLine.objects.filter(purchase_group_line__in=lines).select_related("purchase_order"):
        order_lines[item.purchase_group_line_id].append(item)

    renamed = renamed_materials(lines, desired.values())
    claimed = set()
    plans = []
    for line in lines:
        saved = line.source_snapshot
        active = [item["source_snapshot"] for item in saved.get("source_contributions", [])]
        orders = order_lines[line.pk]
        if not follows_bom(line, orders):
            for key in ((item["product_line_id_snapshot"], item["component_identity"]) for item in active):
                # 老采购单的行不动；但 BOM 换了料，新料还是要买。
                if line.compatibility_issues or key not in desired or same_material(line, desired[key], renamed):
                    claimed.add(key)
        else:
            plans.append((line, active, orders))

    pool = dict(desired)
    for key in claimed:
        pool.pop(key, None)
    kept = {}
    for line, active, orders in plans:
        ordered = ordered_quantities(line, orders)[0]
        # 旧数据的物料身份算不出来时，当作换了物料，由最新 BOM 重新生成。
        try:
            line_key = purchase_merge_key(line.source_snapshot) if active else None
        except ValidationError:
            line_key = None
        rows = kept[line.pk] = []
        for item in active:
            source_key = (item["product_line_id_snapshot"], item["component_identity"])
            if source_key[0] not in ready:
                rows.append(item)
                continue
            fresh = pool.get(source_key)
            if fresh is None or line_key is None:
                continue
            if fresh.key == line_key:
                rows.append(fresh.snapshot)
                del pool[source_key]
            elif ordered and same_material(line, fresh, renamed):
                rows.append(_keep_ordered_name(item, fresh.snapshot))
                del pool[source_key]
    by_key = {}
    for line, active, _ in plans:
        if kept[line.pk]:
            by_key.setdefault(purchase_merge_key(kept[line.pk][0]), kept[line.pk])
    bought = {}
    for line, _, orders in plans:
        if ordered_quantities(line, orders)[0]:
            try:
                bought.setdefault(_current_key(line.source_snapshot, renamed), line)
            except ValidationError:
                continue
    added = {}
    for fresh in pool.values():
        rows, snapshot = by_key.get(fresh.key), fresh.snapshot
        if rows is None and (line := bought.get(_current_key(snapshot, renamed))):
            # 删了又加回来、换了又换回来的料：接着用已经下过单的那一行，只买差额，不能按全量再买一遍。
            rows, snapshot = kept[line.pk], _keep_ordered_name(line.source_snapshot, snapshot)
        if rows is None:
            rows = by_key[fresh.key] = added[fresh.key] = []
        rows.append(snapshot)

    updates, closed, removed = [], [], []
    for line, active, orders in plans:
        rows = kept[line.pk]
        if rows == active:
            continue
        ordered = ordered_quantities(line, orders)[0]
        if rows:
            updates.append((line, rows))
        elif ordered:
            closed.append((line, ordered))
        else:
            removed.append((line, orders))
    if not updates and not closed and not removed and not added:
        return 0
    # 来源行号在一张采购单里唯一，先全部让出来再写，避免换来换去时撞上。
    PurchaseGroupLine.objects.filter(pk__in=[line.pk for line, _ in updates]).update(source_bom_line_id_snapshot=None)
    for line, ordered in closed:
        # 下过单后 BOM 换掉或删掉了这个料：已买的照常收货，剩下的不再买。
        line.source_snapshot = {**line.source_snapshot, "source_contributions": [], "required_quantity": str(ordered),
                                "dropped_components": _dropped_components(line.source_snapshot, [])}
        line.required_quantity, line.order_terms, line.source_bom_line_id_snapshot = ordered, {}, None
        line.save(update_fields=["source_snapshot", "required_quantity", "order_terms", "source_bom_line_id_snapshot", "updated_at"])
    for line, orders in removed:
        if orders or line.source_snapshot.get("external_source_snapshots"):
            line.source_snapshot = {**line.source_snapshot, "source_contributions": [], "purchase_required": False}
            line.source_bom_line_id_snapshot = None
            line.save(update_fields=["source_snapshot", "source_bom_line_id_snapshot", "updated_at"])
        else:
            line.delete()
    taken = {str(pk) for pk in group.lines.filter(source_bom_line_id_snapshot__isnull=False).values_list(
        "source_bom_line_id_snapshot", flat=True)}
    for line, rows in updates:
        merged = merge_purchase_snapshots(rows)
        if external := line.source_snapshot.get("external_source_snapshots"):
            merged["external_source_snapshots"] = external
        if order_lines[line.pk] and (dropped := _dropped_components(line.source_snapshot, rows)):
            merged["dropped_components"] = dropped
        required = Decimal(merged["required_quantity"])
        if required != line.required_quantity:
            line.order_terms = {key: value for key, value in line.order_terms.items() if key not in QUANTITY_TERMS}
        line.source_snapshot, line.required_quantity = merged, required
        source_line_id = merged["source_bom_line_id_snapshot"]
        line.source_bom_line_id_snapshot = None if source_line_id in taken else source_line_id
        line.product_line_id_snapshot = merged["product_line_id_snapshot"]
        line.save()
    number = max(group.lines.values_list("line_number", flat=True), default=0)
    for rows in added.values():
        number += 1
        _save_group_line(group, number, merge_purchase_snapshots(rows), taken=taken)
    _drop_broken_sets(group.lines.all())
    return len(updates) + len(closed) + len(removed) + len(added)


def _sync_members(group, task, sources):
    members = {member.product_line_id_snapshot: member for member in _group_members(group)}
    for item in sources:
        if item.blocked:
            continue
        member = members.get(item.product.pk)
        revision = _purchase_source_revision(task, [item.product])
        if member is None:
            PurchaseGroupBomSource.objects.create(
                purchase_group=group, product_line_id_snapshot=item.product.pk, bom_id_snapshot=item.bom.pk, source_revision=revision)
        elif member.bom_id_snapshot != item.bom.pk or member.source_revision != revision:
            member.bom_id_snapshot, member.source_revision = item.bom.pk, revision
            member.save(update_fields=["bom_id_snapshot", "source_revision", "updated_at"])
    group.source_revision = _combined_revision(dict(sorted(
        (str(bom), revision) for bom, revision in group.bom_sources.values_list("bom_id_snapshot", "source_revision"))))


def refresh_group(group, task, sources, *, actor_employee, request):
    """返回采购单内容有没有变。已合并过旧需求的历史单据保持原样，不自动改。"""
    if group.compatibility_issues or any(member.previous_group_id for member in group.bom_sources.all()):
        return False
    if group.product_line_id_snapshot:
        products = {str(product.pk): product for product in task.purchase_source_products}
        components = {pk: str(value) for pk, value in BomLine.objects.filter(
            pk__in=group.lines.values("source_bom_line_id_snapshot")).values_list("pk", "component_identity")}
        lines = [line for line in group.lines.select_for_update().order_by("line_number") if _own_line(line)]
        if not _upgrade_single_group(group, lines, products, components):
            return False
    joined = set(group.bom_sources.values_list("product_line_id_snapshot", flat=True))
    new_products = [item for item in sources if not item.blocked and item.product.pk not in joined]
    changed = _refresh_lines(group, sources)
    if not changed and not new_products:
        return False
    before = {"source_revision": group.source_revision}
    _sync_members(group, task, sources)
    group.save(update_fields=["source_revision", "updated_at"])
    write_audit_log(
        object_type="PURCHASE_GROUP", object_id=group.pk, action="BOM_SYNCED", context_type="PRODUCTION_TASK",
        context_id=task.pk, actor_employee=actor_employee, before_data=before, request=request,
        after_data={"source_revision": group.source_revision, "changed_line_count": changed,
                    "added_product_count": len(new_products)})
    return bool(changed)


def _create_group(task, actor_employee, request):
    group = PurchaseGroup.objects.create(
        group_number="CGZD" + next_purchase_order_number()[4:], production_task=task,
        production_task_number_snapshot=task.task_number, sales_order_number_snapshot=task.order_number,
        customer_name_snapshot=task.customer_account.account_name if task.customer_account_id else "",
        source_revision=_combined_revision({}), created_by_employee=actor_employee,
        bom_changes_seen_at=timezone.now())  # 建单以前改过的，建出来就已经是改后的样子，不用提示
    write_audit_log(object_type="PURCHASE_GROUP", object_id=group.pk, action="CREATED", context_type="PRODUCTION_TASK",
                    context_id=task.pk, actor_employee=actor_employee, request=request,
                    after_data={"group_number": group.group_number, "opened_from_task": True})
    return group


@transaction.atomic
def open_task_order(*, task_id, allowed_task_ids, actor_employee, request):
    """第一次点开时建采购单，以后每次打开都先跟最新确认的 BOM 对齐。"""
    task = _lock_task(task_id, allowed_task_ids)
    group = _task_group(task)
    sources = product_sources(task)
    if group is None:
        if task.status not in purchasable_task_statuses():
            raise Conflict("生产任务当前状态不能下采购单。")
        if all(item.blocked for item in sources):
            raise Conflict("；".join(dict.fromkeys(item.blocked for item in sources)) + "，不能下采购单。" if sources else "这张任务单没有产品，不能下采购单。")
        group = _create_group(task, actor_employee, request)
    if not group.manual_completed_at:
        folded = _fold_drafts(group, actor_employee, request)
        if not refresh_group(group, task, sources, actor_employee=actor_employee, request=request) and folded:
            group.save(update_fields=["updated_at"])
    return group.pk


def refresh_after_bom_confirmed(bom, *, actor_employee, request, changes=()):
    """BOM 确认后，已打开过的采购单马上跟着变。没打开过的等采购员点开时再建。调用方已锁任务。

    changes 是这次确认列出的改动，改到了的行，采购标的“有问题”自动清掉。
    """
    group = PurchaseGroup.objects.select_for_update(of=("self",)).filter(
        production_task_id=bom.production_task_id, purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
        manual_completed_at__isnull=True, combined_into_sources__isnull=True).order_by("created_at", "id")
    groups = list(group[:2])
    if len(groups) != 1:
        return
    task = production_tasks_with_purchase_sources(ProductionTask.objects.filter(pk=bom.production_task_id)).get()
    flagged = {line.pk: _line_components(line) for line in groups[0].lines.exclude(problem_reason="")}
    _fold_drafts(groups[0], actor_employee, request)
    refresh_group(groups[0], task, product_sources(task), actor_employee=actor_employee, request=request)
    if changed := {(str(bom.product_line_id), item["component"]) for item in changes if flagged and item["component"]}:
        _clear_answered_problems(groups[0], flagged, changed, actor_employee=actor_employee, request=request)


@transaction.atomic
def release_unordered_groups(task_id, bom_ids):
    """删除 BOM 前，把还没下过单的采购单里属于它的部分撤掉。采购单是系统自动建的，不该挡住删 BOM。"""
    bom_ids = {str(pk) for pk in bom_ids}
    groups = PurchaseGroup.objects.select_for_update(of=("self",)).filter(
        production_task_id=task_id, purchase_scope=PurchaseScope.STANDARD, archived_at__isnull=True,
        product_line_id_snapshot__isnull=True, combined_into_sources__isnull=True, batches__isnull=True)
    for group in groups:
        members = list(group.bom_sources.all())
        dropped = [member for member in members if str(member.bom_id_snapshot) in bom_ids]
        if not dropped or any(member.previous_group_id for member in members):
            continue
        product_ids = {str(member.product_line_id_snapshot) for member in dropped}
        for line in group.lines.select_for_update():
            if not _own_line(line):
                continue
            saved = line.source_snapshot
            rows = [item["source_snapshot"] for item in saved.get("source_contributions", [])
                    if item["product_line_id"] not in product_ids]
            external = [item for item in saved.get("external_source_snapshots", [])
                        if item["product_line_id_snapshot"] not in product_ids]
            if rows:
                line.source_snapshot = {**merge_purchase_snapshots(rows), "external_source_snapshots": external}
                line.required_quantity = Decimal(line.source_snapshot["required_quantity"])
                line.source_bom_line_id_snapshot = line.source_snapshot["source_bom_line_id_snapshot"]
                line.product_line_id_snapshot = line.source_snapshot["product_line_id_snapshot"]
                line.save()
            else:
                line.delete()
        for member in dropped:
            member.delete()
        if len(dropped) == len(members) and not group.lines.exists():
            group.delete()
        else:
            _drop_broken_sets(group.lines.all())
            group.save(update_fields=["updated_at"])


def _locked_order(task_id, allowed_task_ids, request):
    task = _lock_task(task_id, allowed_task_ids)
    group = _task_group(task)
    if group is None:
        raise NotFound("这张任务单还没有采购单，请重新打开。")
    require_matching_etag(request, group)
    return task, group


def _open_for_change(task_id, allowed_task_ids, request):
    task, group = _locked_order(task_id, allowed_task_ids, request)
    if group.manual_completed_at:
        raise Conflict("这张任务单已经标为已采购，要改请先撤销。" if group.ordered_offline else "这张采购单已经完成，不能再改。")
    return task, group


def _save_terms(group, inputs):
    lines = {line.pk: line for line in group.lines.select_for_update()}
    if not {item["id"] for item in inputs} <= lines.keys():
        raise Conflict("有的行已经不在这张采购单里，请刷新后再试。")
    supplier_ids = {item["supplier_id"] for item in inputs if item.get("supplier_id")}
    if len(supplier_ids) != Supplier.objects.filter(pk__in=supplier_ids, archived_at__isnull=True, is_disabled=False).count():
        raise ValidationError({"lines": "选的供应商已停用或不存在，请重新选择。"})
    for item in inputs:
        line = lines[item["id"]]
        terms = _clean_terms({key: value for key, value in item.items() if key != "id"})
        if terms != line.order_terms:
            line.order_terms = terms
            line.save(update_fields=["order_terms", "updated_at"])
    return lines


@transaction.atomic
def save_task_order(*, task_id, inputs, allowed_task_ids, actor_employee, request):
    _, group = _open_for_change(task_id, allowed_task_ids, request)
    _save_terms(group, inputs)
    group.save(update_fields=["updated_at"])
    return group.pk


def blocked_products(sources):
    return {str(item.product.pk): item for item in sources if item.blocked}


def line_block(line, blocked):
    """共用料只要有一款的 BOM 没确认就先不下，否则数量是错的。"""
    for item in line.source_snapshot.get("source_contributions", []):
        if source := blocked.get(item["product_line_id"]):
            name = " ".join(filter(None, (source.product.product_name_snapshot, source.product.color_name_snapshot)))
            return f"{name}：{source.blocked}"
    return ""


def _missing_terms(terms):
    filled = {**terms, "quantity": terms.get("actual_purchase_quantity") or terms.get("actual_bar_count")}
    missing = [label for key, label in (("supplier_id", "供应商"), ("quantity", "数量"), ("delivery_date", "交期"))
               if not filled.get(key)]
    if not terms.get("set_pricing") and not Decimal(terms.get("unit_price") or 0):
        missing.append("单价")
    return missing


@transaction.atomic
@defer_supplier_tracking()
def place_task_order(*, task_id, data, allowed_task_ids, actor_employee, request):
    """下单：保存本页内容，把选中的行确认采购、按供应商生成采购表并发布。任何一步不成立，整次都不生效。"""
    task = _lock_task(task_id, allowed_task_ids)
    group = _task_group(task)
    if group is None:
        raise NotFound("这张任务单还没有采购单，请重新打开。")
    if previous := group.batches.filter(batch_request_id=data["request_id"], archived_at__isnull=True).first():
        return group.pk, previous.pk  # 上次其实已经下成功，只是没收到结果
    require_matching_etag(request, group)
    if group.manual_completed_at:
        raise Conflict("这张采购单已经完成，不能再下单。")
    sources = product_sources(task)
    if refresh_group(group, task, sources, actor_employee=actor_employee, request=request):
        raise Conflict("BOM 刚刚改过，待下单的行有变化，请刷新后核对再下单。")
    lines = _save_terms(group, data["lines"])
    blocked = blocked_products(sources)
    order_lines = []
    supplement = True
    for line_id in data["line_ids"]:
        line = lines.get(line_id)
        if line is None or line.skip_reason or line.source_snapshot.get("purchase_required") is False:
            raise Conflict("有的行已经不用买了，请刷新后再试。")
        name = line.source_snapshot.get("part_name_snapshot") or "未命名物料"
        if line.problem_reason:
            raise Conflict(f"「{name}」标了有问题，先不能下单。要下单请先撤销。")
        if reason := line_block(line, blocked):
            raise Conflict(f"「{name}」先不能下单。{reason}。")
        terms = line.order_terms
        if missing := _missing_terms(terms):
            raise ValidationError({"lines": f"「{name}」还差{'、'.join(missing)}。"})
        quantity, bars = ordered_quantities(line)
        done = fully_ordered(line.required_quantity, _suggested_bars(line.source_snapshot), quantity, bars)
        if done and not terms.get("extra"):
            raise Conflict(f"「{name}」已经下过单了，请刷新后再试。")
        supplement = supplement and done
        order_lines.append(line)
    from .api.group_serializers import PurchaseBatchReadySerializer
    payload = PurchaseBatchReadySerializer(data={
        "request_id": data["request_id"], "currency_id": data["currency_id"],
        "batch_type": PurchaseBatchType.SUPPLEMENT if supplement else PurchaseBatchType.NORMAL,
        "lines": [{"purchase_group_line_id": line.pk, **{key: value for key, value in line.order_terms.items() if key != "extra"}}
                  for line in order_lines],
    })
    payload.is_valid(raise_exception=True)
    order, _ = create_purchase_batch(
        group_id=group.pk, validated_data=payload.validated_data, allowed_task_ids=allowed_task_ids,
        actor_employee=actor_employee, request=request, group_version_checked=True)
    _confirm_orders_with_default_sheets([order.pk], allowed_task_ids, actor_employee, request)
    if data["publish"]:
        from .purchase_sheet_services import publish_supplier_purchase_sheets
        sheet_ids = list(SupplierPurchaseSheet.objects.filter(
            purchase_order=order, is_current=True, archived_at__isnull=True, status=SupplierPurchaseSheetStatus.DRAFT,
        ).order_by("sheet_number", "pk").values_list("pk", flat=True))
        publish_supplier_purchase_sheets(
            sheet_ids=sheet_ids, allowed_task_ids=allowed_task_ids, actor_employee=actor_employee, request=request)
    PurchaseGroupLine.objects.filter(pk__in=data["line_ids"]).update(order_terms={}, updated_at=timezone.now())
    _drop_broken_sets(group.lines.all())
    PurchaseGroup.objects.get(pk=group.pk).save(update_fields=["updated_at"])
    wake_supplier_tracking_worker(task.pk)
    return group.pk, order.pk


PROBLEM_FIELDS = ("problem_reason", "problem_note", "problem_by_employee", "problem_at")


def _clear_problem(line):
    line.problem_reason = line.problem_note = ""
    line.problem_by_employee = line.problem_at = None


def problem_text(line):
    """“用量不对。少了两颗”，采购页和 BOM 页写法一样。"""
    return "。".join(filter(None, (line.get_problem_reason_display() if line.problem_reason else "", line.problem_note)))


def _lines_to_mark(group, line_ids):
    lines = list(group.lines.select_for_update(of=("self",)).filter(pk__in=line_ids).order_by("pk"))
    if len(lines) != len(line_ids):
        raise NotFound(f"{'有的行' if len(line_ids) > 1 else '这一行'}已经不在采购单里，请刷新后再试。")
    return lines


def _which(line, lines):
    """整类一起标时要说清楚是哪一样。"""
    return f"「{line.source_snapshot.get('part_name_snapshot') or '未命名物料'}」" if len(lines) > 1 else "这一行"


@transaction.atomic
def flag_task_order_lines(*, task_id, line_ids, reason, note, allowed_task_ids, actor_employee, request):
    """采购说这些行有问题，先不下单；reason 为空就是撤销。已填的供应商、单价留着，撤销后接着用。"""
    _, group = _open_for_change(task_id, allowed_task_ids, request)
    lines = _lines_to_mark(group, line_ids)
    for line in lines:
        if reason and line.skip_reason:
            raise Conflict(f"{_which(line, lines)}标了不买，请先撤销。")
        if reason and fully_ordered(line.required_quantity, _suggested_bars(line.source_snapshot), *ordered_quantities(line)):
            raise Conflict(f"{_which(line, lines)}已经下完单了，请刷新后再看。")
        before = problem_text(line)
        _clear_problem(line)
        if reason:
            line.problem_reason, line.problem_note = reason, note.strip()
            line.problem_by_employee, line.problem_at = actor_employee, timezone.now()
            line.order_terms = {key: value for key, value in line.order_terms.items() if key != "set_pricing"}
        line.save(update_fields=["order_terms", *PROBLEM_FIELDS, "updated_at"])
        write_audit_log(
            object_type="PURCHASE_GROUP", object_id=group.pk, action="LINE_FLAGGED" if reason else "LINE_FLAG_CANCELLED",
            context_type="PRODUCTION_TASK", context_id=task_id, actor_employee=actor_employee, request=request,
            before_data={"line_id": str(line.pk), "problem": before}, after_data={"line_id": str(line.pk), "problem": problem_text(line)})
    _drop_broken_sets(group.lines.all())
    group.save(update_fields=["updated_at"])
    return group.pk


def _line_components(line):
    return {(item["product_line_id"], item["component_identity"]) for item in line.source_snapshot.get("source_contributions", [])}


def _clear_answered_problems(group, flagged, changed, *, actor_employee, request):
    """BOM 这次改到了的行，采购标的“有问题”自动清掉，行回到采购明细。没改到的留着。"""
    for line in group.lines.filter(pk__in=flagged).exclude(problem_reason=""):
        if not (flagged[line.pk] | _line_components(line)) & changed:
            continue
        before = problem_text(line)
        _clear_problem(line)
        line.save(update_fields=[*PROBLEM_FIELDS, "updated_at"])
        write_audit_log(
            object_type="PURCHASE_GROUP", object_id=group.pk, action="LINE_FLAG_ANSWERED", context_type="PRODUCTION_TASK",
            context_id=group.production_task_id, actor_employee=actor_employee, request=request,
            before_data={"line_id": str(line.pk), "problem": before}, after_data={"line_id": str(line.pk), "problem": ""})


@transaction.atomic
def skip_task_order_lines(*, task_id, line_ids, reason, allowed_task_ids, actor_employee, request):
    """这些行不买；reason 为空就是撤销。"""
    _, group = _open_for_change(task_id, allowed_task_ids, request)
    for line in _lines_to_mark(group, line_ids):
        before = line.skip_reason
        line.skip_reason = reason
        if reason:
            line.order_terms = {}
            _clear_problem(line)
        line.save(update_fields=["skip_reason", "order_terms", *PROBLEM_FIELDS, "updated_at"])
        write_audit_log(
            object_type="PURCHASE_GROUP", object_id=group.pk, action="LINE_SKIPPED" if reason else "LINE_SKIP_CANCELLED",
            context_type="PRODUCTION_TASK", context_id=task_id, actor_employee=actor_employee, request=request,
            before_data={"line_id": str(line.pk), "skip_reason": before}, after_data={"line_id": str(line.pk), "skip_reason": reason})
    _drop_broken_sets(group.lines.all())
    group.save(update_fields=["updated_at"])
    return group.pk


@transaction.atomic
def mark_bom_changes_seen(*, task_id, until, allowed_task_ids, actor_employee, request):
    """“知道了”：收起看过的提示。只记时间，不算改采购单，别人正在填的内容不受影响。"""
    group = _task_group(_lock_task(task_id, allowed_task_ids))
    if group is None:
        raise NotFound("这张任务单还没有采购单，请重新打开。")
    if group.bom_changes_seen_at is None or group.bom_changes_seen_at < until:
        PurchaseGroup.objects.filter(pk=group.pk).update(bom_changes_seen_at=until)
    return group.pk


@transaction.atomic
def set_task_ordered_offline(*, task_id, offline, allowed_task_ids, actor_employee, request):
    """整张标为已采购，用于在系统外已经买过的。沿用手动完成的记录，另记一个标记以便撤销。列表上直接点，不要求先打开。"""
    if offline:
        open_task_order(task_id=task_id, allowed_task_ids=allowed_task_ids, actor_employee=actor_employee, request=request)
    task = _lock_task(task_id, allowed_task_ids)
    group = _task_group(task)
    if group is None or bool(group.manual_completed_at) == offline or (not offline and not group.ordered_offline):
        raise Conflict("这张任务单的状态已经变了，请刷新后再试。")
    before = {"manual_completed_at": group.manual_completed_at, "ordered_offline": group.ordered_offline}
    group.ordered_offline = offline
    group.manual_completed_at = timezone.now() if offline else None
    group.manual_completed_by_employee = actor_employee if offline else None
    group.manual_completion_remark = OFFLINE_REMARK if offline else ""
    group.save(update_fields=["ordered_offline", "manual_completed_at", "manual_completed_by_employee",
                              "manual_completion_remark", "updated_at"])
    write_audit_log(
        object_type="PURCHASE_GROUP", object_id=group.pk, action="ORDERED_OFFLINE" if offline else "ORDERED_OFFLINE_CANCELLED",
        context_type="PRODUCTION_TASK", context_id=task.pk, actor_employee=actor_employee, request=request, before_data=before,
        after_data={"manual_completed_at": group.manual_completed_at, "ordered_offline": offline})
    return group.pk
