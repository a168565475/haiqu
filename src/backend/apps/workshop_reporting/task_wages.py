from collections import Counter, defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q, Sum
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.workshop_config.models import Craft, PlanCategory
from .models import WageScheme, WageTaskGroupColumn, WorkReportLine, task_wage_columns_available
from .selectors import reporting_source_crafts, reporting_source_products, wage_schemes_with_context
from apps.core.api.exceptions import Conflict
from .services import (
    add_cutting_summary, approve_scheme, bom_options_for_product_line, create_change_scheme, create_scheme,
    cutting_group_name, update_scheme,
)


def task_wage_products(request, task_id, craft_id=None, *, group=None):
    permission = "workshop_reporting.view_wagescheme"
    links = reporting_source_crafts(request, permission).filter(
        schedule_product__schedule__production_task_id=task_id, craft_type_snapshot="INTERNAL",
        craft__status="ACTIVE", craft__workshop__status="ACTIVE",
    )
    if craft_id:
        links = links.filter(craft_id=craft_id)
    products = reporting_source_products(request, permission).filter(
        pk__in=links.values("schedule_product_id")
    ).select_related("schedule__production_task", "product_line", "unit")
    if group:
        products = products.filter(pk__in=WageScheme.objects.filter(task_column__group_id=group).values("schedule_product_id"))
    elif craft_id:
        products = products.exclude(product_line_id__in=WageScheme.objects.filter(
            product_line__production_task_id=task_id, scope_craft_id=craft_id, parent_scheme__isnull=True,
        ).values("product_line_id"))
    return list(products.order_by("product_line__line_number", "line_number", "pk"))


def _work_signature(option):
    return (option["source_type"], option["component_kind"], option["name"], option["parent_name"],
            option["material"], option["source_material"], option["specification"], option["unit"],
            *option["processing_details"], option["parts_per_product"], option["pieces_per_part"],
            option["pieces_per_product"], option.get("piece_composition", ()))


def _wage_choice_key(option):
    # 车缝按部位名称定价，各款色的实际部位、用量和本厂分工仍分别落账。
    if option["component_kind"] == "SEWN_PART":
        return ("SEWN_PART", option["name"])
    return _work_signature(option)


def cutting_choices(options):
    """同名裁片只勾选一次。保留原选项 ID，送审和修改时仍能找回每一片。"""
    by_name = defaultdict(list)
    for item in options:
        if item["component_kind"] == "CUT_PIECE":
            by_name[item["name"]].append(item)
    for name, pieces in by_name.items():
        if len(pieces) < 2:
            continue
        fabrics = dict.fromkeys(item["fabric_name"] for item in pieces if item.get("fabric_name"))
        colors = dict.fromkeys(color for item in pieces for color in item.get("source_colors", []))
        label = f'{name}-{"、".join(fabrics)}' if fabrics else name
        if colors:
            label += f'（{"、".join(colors)}）'
        choice = {"label": label, "ids": [item["id"] for item in pieces]}
        for item in pieces:
            item["cutting_choice"] = choice
    return options


def is_cutting_craft(craft_id):
    return bool(craft_id) and Craft.objects.filter(pk=craft_id, plan_category=PlanCategory.CUTTING).exists()


def task_bom_options(products, *, cutting=False):
    by_signature = defaultdict(list)
    for product in products:
        # 外发车缝的部位，布还是厂里裁。
        options = bom_options_for_product_line(product.product_line_id, schedule_product_id=None if cutting else product.pk)
        for option in options:
            by_signature[_wage_choice_key(option)].append((product, option))
    groups = []
    for matches in by_signature.values():
        if (matches[0][1]["component_kind"] != "SEWN_PART"
                and any(count > 1 for count in Counter(product.pk for product, _ in matches).values())):
            groups.extend([[match] for match in matches])
        else:
            groups.append(matches)
    display = []
    sources = {}
    for matches in groups:
        _, first = matches[0]
        options = defaultdict(list)
        for product, item in matches:
            options[product.pk].append(item)
        option = dict(first, task_quantities={str(p.pk): p.source_quantity_snapshot for p, _ in matches})
        sewing = first["component_kind"] == "SEWN_PART"
        if sewing:
            option["internal_sewing_quantity"] = sum(
                item.get("internal_sewing_quantity", (item["parts_per_product"] or 0) * p.source_quantity_snapshot)
                for p, item in matches
            )
            if any(not item["parts_per_product"] or not (item["unit"] or "").strip() for _, item in matches):
                option["parts_per_product"] = None
                option.pop("internal_sewing_quantity")
            option["label"] = first["name"]
        # 同组裁片可能用不同布料，按品名列出对应款色，仍共用一个工价选项。
        colors = []
        colors_by_label = defaultdict(list)
        variants = defaultdict(list)
        for product, item in matches:
            color = product.product_line.color_name_snapshot or product.product_line.product_name_snapshot
            colors.append(color)
            label = option["label"] if sewing else item["display_label"]
            colors_by_label[label].append(color)
            if all(row["id"] != str(product.pk) for row in variants[label]):
                variants[label].append({
                    "id": str(product.pk), "color": color, "material": product.product_line.material_snapshot,
                    "quantity": product.source_quantity_snapshot, "unit": product.unit_name_snapshot})
        # 页面一款色一行，写明订单数量；display_label 留给只能放一行字的地方。
        option["variants"] = [{"label": label, "products": rows} for label, rows in variants.items()]
        option["source_colors"] = list(dict.fromkeys(colors))
        option["source_label"] = "、".join(option["source_colors"])
        option["display_label"] = " / ".join(
            f'{label}（{"、".join(dict.fromkeys(names))}）' for label, names in colors_by_label.items()
        )
        display.append(option)
        for _, item in matches:
            sources[item["id"]] = options
    return cutting_choices(display), sources


def one_per_order(schemes):
    """整单一起定价的几款只留代表整单的那一份。"""
    if not task_wage_columns_available():
        return schemes
    return schemes.filter(Q(task_column__group_id__isnull=True) | Q(task_column__group_id=F("pk")))


def group_versions(scheme):
    return list(wage_schemes_with_context(WageScheme.objects.filter(task_column__group_id=scheme.task_group_id))
                .order_by("product_line__line_number", "pk")) if scheme.task_group_id else [scheme]


def _source_payloads(products, data, versions):
    _, source_map = task_bom_options(products, cutting=is_cutting_craft(data["craft_ids"][0]))
    by_product = {product.pk: [] for product in products}
    old_lines = {str(line.work_item_id): line.task_line_number for version in versions for line in version.lines.all()}
    work_items = {(version.schedule_product_id, line.task_line_number): line.work_item_id
                  for version in versions for line in version.lines.all()}
    sewing_items = {(version.schedule_product_id, line.task_line_number, str(line.bom_component_identity_snapshot)):
                    line.work_item_id for version in versions for line in version.lines.all()
                    if line.bom_component_kind_snapshot == "SEWN_PART"}
    for number, item in enumerate(data["lines"], 1):
        ids = item.get("bom_line_ids") or ([item["bom_line_id"]] if item.get("bom_line_id") else [])
        if item.get("status") == "VOID" and sewing_items and any(str(pk) not in source_map for pk in ids):
            continue  # 作废的部位后来外发了，不用再留
        try:
            matches = [source_map[str(pk)] for pk in ids]
        except KeyError as exc:
            raise ValidationError({"lines": f"第 {number} 行 BOM 改过或已经外发了，请重新选。"}) from exc
        applicable = set().union(*matches) if matches else by_product.keys()
        if not matches and len({product.unit_id for product in products}) > 1:
            raise ValidationError({"lines": f"第 {number} 行适用的订单产品单位不同，请核对工序的计量范围。"})
        mixed = any(match.keys() != applicable for match in matches)
        for pk in applicable:
            line = dict(item, task_line_number=number)
            old_number = old_lines.get(str(line.pop("work_item_id", "")))
            if matches and "bom_line_ids" not in line and matches[0][pk][0]["component_kind"] == "SEWN_PART":
                for part in matches[0][pk]:
                    part_line = dict(line, bom_line_id=part["id"])
                    if old_number:
                        original = sewing_items.get((pk, old_number, part["component_identity"]))
                        if not original:
                            raise ValidationError({"lines": f"第 {number} 行车缝部位已变化，请重新选择。"})
                        part_line["work_item_id"] = original
                    by_product[pk].append(part_line)
                continue
            if old_number and (original := work_items.get((pk, old_number))):
                line["work_item_id"] = original
            if "bom_line_ids" in line:
                # 每个款色只计一套。保留原选项位置，审批和回显才能区分共用与专用裁片。
                positions = [index for index, match in enumerate(matches) if pk in match]
                line["bom_line_ids"] = [matches[index][pk][0]["id"] for index in positions]
                # 同一共用裁片在不同款色的 BOM 中有不同 ID，映射后也不能重复。
                if len(set(line["bom_line_ids"])) != len(positions):
                    raise ValidationError({"lines": f"第 {number} 行有重复的裁片，请重新选择。"})
                if mixed:
                    line["task_cutting_positions"] = positions
            elif matches:
                line["bom_line_id"] = matches[0][pk][0]["id"]
            by_product[pk].append(line)
    return by_product


@transaction.atomic
def save_task_wage(*, data, actor, request, source=None, change=False):
    if not data.pop("task_scope", False) and not (source and source.task_group_id):
        if change:
            return create_change_scheme(data=data, actor=actor, request=request, source_scheme_id=source.pk)
        if source:
            return update_scheme(data=data, actor=actor, request=request, scheme_id=source.pk)
        return create_scheme(data=data, actor=actor, request=request)
    if not task_wage_columns_available():
        from apps.core.api.exceptions import DatabaseMigrationRequired
        raise DatabaseMigrationRequired("请先完成整单工价迁移，再提交整单工价。")
    if source and "lines" not in data:
        if change or set(data) - {"remark", "task_member_ids"}:
            raise ValidationError({"lines": "请连同整单工价明细一起提交。"})
        return apply_wage_action(update_scheme, scheme_id=source.pk, actor=actor, request=request,
                                 data={"remark": data.get("remark", source.remark)})
    expected = set(data.pop("task_member_ids", []))
    anchor = ProductionScheduleProduct.objects.filter(pk=data.get("schedule_product_id")).first()
    if not anchor or anchor.product_line_id != data.get("product_line_id") or len(data.get("craft_ids", [])) != 1:
        raise ValidationError("请选择任务单及其厂内工艺。")
    if source and (not source.task_group_id or source.task_group_id != source.pk):
        raise Conflict("请从整单工价入口修改原方案。")
    products = task_wage_products(request, anchor.schedule.production_task_id, data["craft_ids"][0],
                                  group=source.task_group_id if source else None)
    if not products or anchor.pk not in {p.pk for p in products} or expected != {p.pk for p in products}:
        raise Conflict("本工艺的排产产品或已有工价已变化，请刷新任务单后再填写。")
    versions = []
    if source:
        source = WageScheme.objects.select_for_update().get(pk=source.pk)
        require_matching_etag(request, source)
        versions = group_versions(source)
        if {v.schedule_product_id for v in versions} != expected:
            raise Conflict("原方案的款色排产或厂内分工已变化，请先核对原方案。")
    by_product = _source_payloads(products, data, versions)
    current = {scheme.schedule_product_id: scheme for scheme in versions}
    saved = []
    for product in products:
        lines = by_product[product.pk]
        if not lines:
            if product.pk in current:
                raise ValidationError({"lines": "修改整单工价时，每个已有方案的款色至少需保留一个工项。"})
            continue
        payload = dict(data, schedule_product_id=product.pk, product_line_id=product.product_line_id, lines=lines)
        version = current.get(product.pk)
        if change:
            scheme = create_change_scheme(data=payload, actor=actor, request=request, source_scheme_id=version.pk, etag_owner=source)
        elif version:
            scheme = update_scheme(data=payload, actor=actor, request=request, scheme_id=version.pk, etag_owner=source)
        else:
            scheme = create_scheme(data=payload, actor=actor, request=request)
        saved.append(scheme)
    if not saved:
        raise ValidationError({"lines": "请至少选择一个适用工项。"})
    if versions and change:
        check_reported_members(versions, saved)
    leader = next((s for s in saved if source and s.schedule_product_id == source.schedule_product_id), saved[0])
    if len(saved) > 1 or any(len(rows) > len({row["task_line_number"] for row in rows}) for rows in by_product.values()):
        WageTaskGroupColumn.objects.filter(pk__in=[s.pk for s in saved]).update(group_id=leader.pk)
        leader.task_group_id = leader.pk
    return leader


@transaction.atomic
def apply_wage_action(action, *, scheme_id, actor, request, **fields):
    scheme = WageScheme.objects.select_for_update().get(pk=scheme_id)
    if not scheme.task_group_id:
        return action(scheme_id=scheme.pk, actor=actor, request=request, **fields)
    if scheme.task_group_id != scheme.pk:
        raise Conflict("请从整单工价入口处理这份申请。")
    require_matching_etag(request, scheme)
    versions = group_versions(scheme)
    if action is approve_scheme:
        check_group_components(versions)
    for version in versions:
        action(scheme_id=version.pk, actor=actor, request=request, etag_owner=scheme, **fields)
    scheme.refresh_from_db()
    return scheme


def check_reported_members(previous, current):
    def by_work_item(versions):
        jobs = defaultdict(set)
        for scheme in versions:
            for line in scheme.lines.filter(status="ACTIVE"):
                jobs[line.task_line_number].add(line.work_item_id)
        return {pk: members for members in jobs.values() for pk in members}

    before, after = by_work_item(previous), by_work_item(current)
    reported = WorkReportLine.objects.filter(work_item_id__in=before).values_list("work_item_id", flat=True).distinct()
    for pk in reported:
        if any(after[item] != before[pk] for item in before[pk] if item in after):
            raise Conflict("这道工序已产生整单工资，变更时须保留原报工的款色范围。")


def check_group_components(versions):
    from .selectors import wage_line_cutting_components
    jobs = {}
    for member in versions:
        catalog = {row["component_identity"]: row for row in bom_options_for_product_line(
            member.product_line_id,
            schedule_product_id=None if member.scope_craft.plan_category == PlanCategory.CUTTING else member.schedule_product_id)}
        lines = [line for line in member.lines.all() if line.status == "ACTIVE" or line.bom_component_kind_snapshot != "SEWN_PART"]
        groups = wage_line_cutting_components(lines)
        for line in lines:
            components = groups.get(line.pk, [])
            identities = [item["component_identity"] for item in components]
            if line.bom_component_identity_snapshot:
                identities.append(str(line.bom_component_identity_snapshot))
            if any(key not in catalog for key in identities):
                raise Conflict(f"{member.product_line.color_name_snapshot}的{line.display_name_snapshot}已变化，请更新明细。")
            if line.bom_component_kind_snapshot == "SEWN_PART":
                part = catalog[str(line.bom_component_identity_snapshot)]
                if part["parts_per_product"] != line.bom_parts_per_product_snapshot:
                    raise Conflict(f"{line.display_name_snapshot}的部位数已变化，请重新核对整单工价。")
                signatures = {None: _wage_choice_key(part)}
            elif components and "task_position" in components[0]:
                # 混选时只比较原本共用的选项，各款色专用的裁片允许不同。
                signatures = {item["task_position"]: _work_signature(catalog[item["component_identity"]])
                              for item in components}
            else:
                signatures = {None: sorted((_work_signature(catalog[key]) for key in identities), key=repr)}
            for position, signature in signatures.items():
                if jobs.setdefault((line.task_line_number, position), signature) != signature:
                    raise Conflict(f"{line.display_name_snapshot}的加工要求已分开，请重新核对整单工价。")


def task_wage_data(scheme, request, *, history=False, metrics=True):
    """整单一起定价的一份。metrics=False 不算已经报了多少。"""
    from .api.serializers import wage_scheme_data
    from .selectors import wage_scheme_line_metrics

    versions = group_versions(scheme)
    leader = next((item for item in versions if item.pk == scheme.task_group_id), scheme)
    rows = {}
    cutting = defaultdict(dict)
    cutting_members = defaultdict(list)
    for version in versions:
        data = wage_scheme_data(version, line_metrics=wage_scheme_line_metrics(request, version) if metrics and not history else None,
                                include_display_labels=not history, request=request)
        if version.pk == leader.pk:
            result = data
        counted = set()
        for line, item in zip(version.lines.all(), data["lines"]):
            row = rows.setdefault(line.task_line_number, dict(item, source_products=[], required_quantity=Decimal(0), estimated_amount=Decimal(0),
                                                            completed_quantity=Decimal(0), completed_amount=Decimal(0)))
            if line.task_line_number not in counted:
                row["source_products"].extend(item["source_products"])
                counted.add(line.task_line_number)
            if item["cutting_components"]:
                color = item["source_products"][0]["color"] or version.product_name_snapshot
                cutting_members[line.task_line_number].append((color, item["cutting_components"]))
            for part in item["cutting_components"]:
                if "task_position" in part:
                    parts = cutting[line.task_line_number]
                    _, colors = parts.setdefault(part["task_position"], (part, []))
                    colors.append(color)
            for key in ("required_quantity", "estimated_amount", "completed_quantity", "completed_amount"):
                if row[key] is not None:
                    row[key] = row[key] + Decimal(item[key]) if item[key] is not None else None
    for number, parts in cutting.items():
        row = rows[number]
        components = []
        for _, (part, colors) in sorted(parts.items()):
            component = dict(part)
            component.pop("task_position")
            if len(colors) < len(row["source_products"]):
                component["source_label"] = "、".join(dict.fromkeys(colors))
            components.append(component)
        row["cutting_components"] = components
        row["display_name"] = row["display_label"] = cutting_group_name(components)
    for number, members in cutting_members.items():
        add_cutting_summary(rows[number], members)
    result["lines"] = [{**row, **{k: str(v) for k, v in row.items() if isinstance(v, Decimal)}}
                       for _, row in sorted(rows.items())]
    result["task_member_ids"] = [str(s.schedule_product_id) for s in versions]
    result["product"] = dict(result["product"], name="、".join(dict.fromkeys(s.product_name_snapshot for s in versions)))
    for row in result["lines"]:
        sources = row["source_products"]
        row["source_colors"] = list(dict.fromkeys(p["color"] for p in sources if p["color"]))
        row["order_quantity"] = (sum(p["quantity"] for p in sources)
                                 if all(p["quantity"] is not None for p in sources) and len({p["unit"] for p in sources}) == 1 else None)
    active = [row for row in result["lines"] if row["status"] == "ACTIVE"]
    result["estimated_total"] = (str(sum((Decimal(row["estimated_amount"]) for row in active), Decimal(0)))
                                 if all(row["estimated_amount"] is not None for row in active) else None)
    result["declared_total"] = str(sum((Decimal(row["declared_price"]) for row in active), Decimal(0)))
    result["line_count"] = len(result["lines"])
    return result


def task_report_requirements(scheme, production_date):
    from apps.outsourcing.sewing_assignments import sewing_part_scope
    from .services import active_report_requirements, price_scheme_for

    representatives = {}
    requirements = defaultdict(Decimal)
    aliases = {}
    orders = defaultdict(int)
    for member in group_versions(scheme):
        plan = member.schedule_product
        applicable = price_scheme_for(product_line_id=member.product_line_id, workshop_id=member.workshop_id,
                                      craft_id=member.scope_craft_id, production_date=production_date)
        if applicable.pk != member.pk or plan.removed_at or plan.schedule.record_status != "ACTIVE" or not plan.crafts.filter(
            removed_at__isnull=True, craft_id=member.scope_craft_id,
        ).exists():
            raise Conflict("本工艺的排产或有效工价已变化，请重新核对整单。")
        sewing = sewing_part_scope(plan.pk) if member.scope_craft.plan_category == "SEWING" else None
        if sewing is not None and any(
            sewing.get(str(line.bom_component_identity_snapshot)) != line.required_quantity_snapshot
            for line in member.lines.all() if line.status == "ACTIVE"
        ):
            raise Conflict("车缝要做的部位或数量变了，请先核对整单工价。")
        counted = set()
        for line, required in active_report_requirements(member.lines.all(), sewing):
            if required is None:
                raise ValidationError({"lines": "工价缺少应做数量，请先核对方案。"})
            rep = representatives.setdefault(line.task_line_number, line)
            aliases[line.pk] = rep
            requirements[rep.pk] += required
            if rep.pk not in counted:
                orders[rep.pk] += line.order_quantity_snapshot
                counted.add(rep.pk)
    for line in representatives.values():
        line.required_quantity_snapshot = requirements[line.pk]
        line.order_quantity_snapshot = orders[line.pk]
    return [(line, requirements[line.pk]) for _, line in sorted(representatives.items())], aliases


def group_source_products(scheme):
    if not scheme.task_group_id:
        return [scheme.product_line]
    return [item.product_line for item in WageScheme.objects.filter(task_column__group_id=scheme.task_group_id)
            .select_related("product_line").order_by("product_line_id")]


def check_report_stock_usage(scheme, *, assembly, tube, sewing):
    from apps.inventory.assembly_reporting_limits import assert_reports_cover_receipts
    from apps.inventory.sewing_processing_services import assert_sewing_reports_cover_usage
    from apps.inventory.tube_processing_services import assert_tube_reports_cover_usage

    for product in group_source_products(scheme):
        if assembly:
            assert_reports_cover_receipts(product)
        if tube:
            assert_tube_reports_cover_usage(product.pk)
        if sewing:
            assert_sewing_reports_cover_usage(product.pk)


def actual_product_reports(product_ids):
    """只能把归属唯一的工项计入某款的仓库额度；共用报工保留整单归属。"""
    from django.db.models import Exists, OuterRef, Q
    from .models import WageSchemeLine, WorkReportLine
    if not task_wage_columns_available():
        return WorkReportLine.objects.filter(report__product_line_id__in=product_ids)
    peers = WageSchemeLine.objects.filter(scheme__task_column__group_id=OuterRef("scheme_line__scheme__task_column__group_id"),
                                          task_column__number=OuterRef("scheme_line__task_column__number"),
                                          status="ACTIVE").exclude(pk=OuterRef("scheme_line_id"))
    return WorkReportLine.objects.filter(
        Q(report__scheme__task_column__group_id__isnull=True, report__product_line_id__in=product_ids)
        | (Q(report__scheme__task_column__group_id__isnull=False, work_item__product_line_id__in=product_ids) & ~Exists(peers))
    )


def component_reports_for_return(product_id, component):
    from django.db.models import Exists, OuterRef, Q
    from .models import WageSchemeLine

    own = Q(report__product_line_id=product_id, scheme_line__bom_component_identity_snapshot=component)
    if not task_wage_columns_available():
        return WorkReportLine.objects.filter(own)
    # 共用管件已加工，来源未分清时也不能当作该款可退的整管。
    source = WageSchemeLine.objects.filter(
        scheme__product_line_id=product_id, bom_component_identity_snapshot=component, status="ACTIVE",
        scheme__task_column__group_id=OuterRef("scheme_line__scheme__task_column__group_id"),
        task_column__number=OuterRef("scheme_line__task_column__number"),
    )
    return WorkReportLine.objects.filter(own | Exists(source))


def available_task_requirements(scheme, production_date):
    try:
        requirements, _ = task_report_requirements(scheme, production_date)
    except (Conflict, ValidationError):
        # 一张整单需复核时，计划列表和派工仍可显示其他任务；提交报工会返回具体原因。
        return []
    return requirements


def task_report_progress(scheme, production_date):
    requirements = available_task_requirements(scheme, production_date)
    if not requirements:
        return None
    totals = dict(WorkReportLine.objects.filter(work_item_id__in=[line.work_item_id for line, _ in requirements])
                  .values("work_item_id").annotate(qty=Sum("quantity")).values_list("work_item_id", "qty"))
    from .services import report_requirements_progress
    return report_requirements_progress(requirements, totals)
