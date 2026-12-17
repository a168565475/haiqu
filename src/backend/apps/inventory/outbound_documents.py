"""仓库出库查询。只从已授权的流水归并凭证，保留每一笔实际扣库。"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Case, CharField, F, Max, OuterRef, Q, Subquery, UUIDField, Value, When
from django.db.models.functions import Cast, Coalesce, JSONArray, JSONObject

from apps.core.task_products import product_detail
from apps.material_issues.models import MaterialIssue
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.plan_models import SewingGroupRecord
from apps.outsourcing.sewing_group_materials import GROUP_MATERIAL_SOURCE
from apps.outsourcing.tube_models import TubeOutsourcingInput, TubeOutsourcingLine


PLAN_DISPATCH = ("TUBE_OUTSOURCING_DISPATCH", "TUBE_OUTSOURCING_MATERIAL_DISPATCH")
DOCUMENT_SOURCES = (*PLAN_DISPATCH, GROUP_MATERIAL_SOURCE, "MATERIAL_ISSUE", "OUTSOURCING_DISPATCH")
KEY = ("document_kind", "document_id", "production_task_id")


def _dispatch_id(plan_id, child_id):
    return Subquery(SewingGroupRecord.objects.filter(
        kind="DISPATCH", order_id=plan_id,
        product_records__contains=JSONArray(JSONObject(record_id=Cast(child_id, CharField()))),
    ).order_by().values("pk"))


def with_outbound_document(rows):
    # 子单号和发出批次号有明确的关联。绝不按相近的时间、总单号或产品推算批次。
    issue = MaterialIssue.objects.filter(
        pk=OuterRef("source_id"), assembly_root__production_task_id=OuterRef("production_task_id"),
    ).order_by().values("assembly_root_id")
    plan = TubeOutsourcingOrder.objects.filter(
        pk=OuterRef(OuterRef("source_id")), product_line__production_task_id=OuterRef(OuterRef("production_task_id")),
    ).order_by().values(root=Coalesce("plan__sewing_group_id", "plan_id"))
    dispatch = _dispatch_id(Subquery(plan), OuterRef("source_id"))
    return rows.annotate(
        document_kind=Case(
            When(source_type__in=(*PLAN_DISPATCH, GROUP_MATERIAL_SOURCE), then=Value("PLAN_DISPATCH")),
            default=F("source_type"), output_field=CharField(),
        ),
        document_id=Case(
            When(source_type="MATERIAL_ISSUE", then=Coalesce(Subquery(issue), "source_id", output_field=UUIDField())),
            When(source_type__in=PLAN_DISPATCH, then=Coalesce(dispatch, "source_id")),
            When(source_type__in=(GROUP_MATERIAL_SOURCE, "OUTSOURCING_DISPATCH"), then="source_id"),
            # 普通发出、样品、采购退货和冲销仍按原流水追溯。
            default=F("pk"), output_field=UUIDField(),
        ),
    )


def outbound_number_matches(value, *, dispatch_actions=None, visible_issues=None):
    issue_scope = visible_issues if visible_issues is not None else MaterialIssue.objects.all()
    issues = issue_scope.filter(issue_number__icontains=value).order_by().values(
        root=Coalesce("assembly_root_id", "pk"))
    records = SewingGroupRecord.objects.filter(kind="DISPATCH").filter(
        Q(record_number__icontains=value) | Q(order__order_number__icontains=value)
    ).order_by().values("pk")
    batches = TubeOutsourcingOrder.objects.filter(
        Q(order_number__icontains=value) | Q(plan__order_number__icontains=value)
        | Q(plan__sewing_group__order_number__icontains=value)
    ).order_by().values("pk")
    matches = (Q(source_type="MATERIAL_ISSUE", document_id__in=issues)
               | Q(document_kind="PLAN_DISPATCH", document_id__in=records)
               | Q(source_type__in=PLAN_DISPATCH, source_id__in=batches))
    if dispatch_actions is not None:
        # 共用辅料只记在批次上。可见子单只能定位到包含它的发出批次，不能命中同总单的其他发出。
        children = dispatch_actions.filter(order__order_number__icontains=value).order_by().values(
            batch=_dispatch_id(Coalesce(OuterRef("order__plan__sewing_group_id"), OuterRef("order__plan_id")),
                               OuterRef("order_id")))
        matches |= Q(document_kind="PLAN_DISPATCH", document_id__in=children)
    return matches


def document_key(row):
    return tuple(row[k] for k in KEY)


def document_page(matches, page, size):
    """先选整张单，再回到同一权限范围读该页明细。新旧库存同时存在时去重后分页。"""
    start, stop = (page - 1) * size, page * size
    keys = [rows.order_by().values(*KEY) for rows in matches]
    total = keys[0].union(*keys[1:]).count() if len(keys) > 1 else keys[0].distinct().count()
    if start >= total:
        return [], total
    latest = {}
    for query in keys:
        headers = query.annotate(day=Max("business_date"), stamp=Max("occurred_at")).order_by(
            "-day", "-stamp", "-document_id", "-document_kind", "-production_task_id")
        if len(keys) == 1:
            return [document_key(row) for row in headers[start:stop]], total
        for row in headers[:stop]:
            key = document_key(row)
            timestamp = row["day"], row["stamp"]
            if key not in latest or timestamp > latest[key]:
                latest[key] = timestamp
    ordered = sorted(latest, key=lambda k: (latest[k], k[1], k[0], str(k[2])), reverse=True)
    return ordered[start:stop], total


def document_filter(keys):
    # 不同任务的流水即使出自同一张凭证，也只能合并在各自任务下。
    by_scope = defaultdict(list)
    for kind, document_id, task_id in keys:
        by_scope[kind, task_id].append(document_id)
    query = Q(pk__in=[])
    for (kind, task_id), ids in by_scope.items():
        query |= Q(document_kind=kind, production_task_id=task_id, document_id__in=ids)
    return query


def document_info(keys):
    issues = [pk for kind, pk, _ in keys if kind == "MATERIAL_ISSUE"]
    dispatches = [pk for kind, pk, _ in keys if kind == "PLAN_DISPATCH"]
    result = {}
    for pk, task, number, workshop in MaterialIssue.objects.filter(pk__in=issues).order_by().values_list(
            "pk", "production_task_id", "issue_number", "workshop__name"):
        result["MATERIAL_ISSUE", pk, task] = {"number": number, "workshop": workshop or ""}
    for pk, task, number, order, date in SewingGroupRecord.objects.filter(
            pk__in=dispatches, kind="DISPATCH").order_by().values_list(
                "pk", "order__product_line__production_task_id", "record_number", "order__order_number", "business_date"):
        result["PLAN_DISPATCH", pk, task] = {"number": number, "order_number": order, "business_date": str(date)}
    return result


def distinct_text(values):
    return "、".join(dict.fromkeys(value for value in values if value))


def outbound_summary(info, number, entries):
    """库存身份包含库区和计量单位。裁片和部位还须保留产品归属，管材按实物跨款合计。"""
    lines = {}
    for identity, line, movement in entries:
        key = (identity, line["unit"], line["item_name"], line["specification"], line["color"],
               line.get("spray_color"), line.get("stage"), line.get("counterparty"))
        item = lines.setdefault(key, {**line, "quantity": Decimal(0), "movements": []})
        item["quantity"] += Decimal(movement["quantity"])
        item["movements"].append(movement)
    for item in lines.values():
        item["quantity"] = format(item["quantity"], "f")
    return {"number": number, **info, "lines": list(lines.values())}


def semi_documents(rows, keys):
    documents = defaultdict(list)
    targets = {}
    movements = rows.filter(document_filter(keys)).order_by("product_line__line_number", "occurred_at", "pk")
    for movement in movements:
        key = movement.document_kind, movement.document_id, movement.production_task_id
        documents[key].append(movement)
        if movement.source_type == "TUBE_OUTSOURCING_DISPATCH":
            targets[movement.source_line_id] = movement.source_id
    # 丝印和喷塑记外发明细，车缝的实际出库裁片记在部位投入明细上。
    destinations = {}
    for model in (TubeOutsourcingLine, TubeOutsourcingInput):
        for pk, order, factory_id, factory, craft, snapshot in model.objects.filter(pk__in=targets).order_by().values_list(
                "pk", "order_id", "factory_id", "factory__name", "order__craft__outsourcing_code", "snapshot"):
            if targets[pk] == order:
                destinations[pk] = (factory_id, snapshot.get("factory_name") or factory, craft, snapshot.get("spray_color") or "")
    info = document_info(keys)
    for key in keys:
        if documents[key]:
            yield documents[key], info.get(key, {}), destinations


def semi_summary(movements, records, info, destinations):
    entries, products = [], {}
    crafts = {"POWDER_COATING": "喷塑", "SEWING": "车缝", "SCREEN_PRINTING": "丝印"}
    for row, record in zip(movements, records):
        attrs = record["attributes"]
        kind = attrs.get("semi_kind") or "OTHER"
        unit = record["unit"]
        voucher = record["receipt_number"]
        factory_id, factory, craft, spray = destinations.get(row.source_line_id, (None, "", "", ""))
        if craft in crafts:
            record["source_display"] = crafts[craft] + "外发出库"
        color = ""
        if row.product_line_id:
            product = row.product_line
            if product.pk not in products:
                products[product.pk] = {**product_detail(product, None, ""), "vouchers": [], "totals": {}}
            data = products[product.pk]
            color = data["color"]
            data["vouchers"].append(voucher)
            data["totals"][unit] = data["totals"].get(unit, Decimal(0)) + row.quantity
        specification = attrs.get("specification") or ""
        if not specification and attrs.get("tube_diameter"):
            specification = str(attrs["tube_diameter"])
            if attrs.get("cutting_length_mm"):
                specification += f' × {attrs["cutting_length_mm"]}mm'
        entries.append((
            (row.balance_id, kind, None if kind == "PIPE" else row.product_line_id, factory_id),
            {"item_name": attrs.get("part_name") or "", "specification": specification, "kind": kind,
             "unit": unit, "warehouse": record["warehouse"], "zone": record["zone"], "stage": record["stage"],
             "product": record["product"] if kind != "PIPE" else "", "product_color": color if kind != "PIPE" else "",
             "color": attrs.get("color") or "", "category": attrs.get("category") or "",
             "thickness": attrs.get("tube_thickness") or attrs.get("thickness") or "",
             "material": attrs.get("material") or "", "spray_color": spray,
             "counterparty": row.snapshot.get("factory_name") or factory,
             "input_material_selection_snapshot": record["input_material_selection_snapshot"]},
            {"number": voucher, "product": record["product"], "product_color": color, "actor": record["actor"],
             "quantity": record["quantity"], "before_quantity": str(row.before_quantity),
             "after_quantity": str(row.after_quantity)},
        ))
    summary = outbound_summary(info, records[0]["receipt_number"], entries)
    for product in products.values():
        product["voucher"] = distinct_text(product.pop("vouchers"))
        product["totals"] = [{"unit": unit, "quantity": str(qty)} for unit, qty in product["totals"].items()]
    summary["products"] = list(products.values())
    # 同一部位按产品顺序相邻显示，保留每款的实际数量。
    lines = summary["lines"]
    names = {name: i for i, name in enumerate(dict.fromkeys(line["item_name"] for line in lines))}
    lines.sort(key=lambda line: names[line["item_name"]])
    return summary
