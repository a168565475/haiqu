"""只在任务、原表和件数均能核对时预排分款。任何候选都必须有款色依据。"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from .workbook_import import BomWorkbookError


def normalized(value):
    text = unicodedata.normalize("NFKC", str(value or "")).upper()
    return re.sub(r"\s+", "", text).replace("兰", "蓝").replace("桔", "橘")


def task_key(value):
    # 旧表常用 HTP、HT- 或纯数字。不能截掉年份、子单号或 A/B 后缀。
    value = normalized(value).replace("－", "-").replace("–", "-")
    return re.sub(r"^HTP?-?(?=\d)", "", value)


def _dimensions(value):
    return re.sub(r"[\sX×＊*]", "*", normalized(value)).removesuffix("CM")


def _plain_name(name):
    return re.sub(r"[（）() ]", "", normalized(name))


def _product_matches(source, target):
    # 允许任务产品名含尺寸和修饰词，不能把不同材质视作同一产品。
    if ("铝管" in source and "铁管" in target) or ("铁管" in source and "铝管" in target):
        return False
    if source == target or (min(len(source), len(target)) >= 2 and (target in source or source in target)):
        return True
    return any(n in source and n in target for n in ("扶手椅", "弹簧椅", "铁布椅"))


def check_identity(plan, products, task_header):
    meta = plan["metadata"]
    name = _plain_name(meta["product_name"])
    first = products[0]
    target = _plain_name(first.product_name_snapshot)
    number = task_key(meta["production_task_number"])
    code = normalized(meta["product_code"])
    expected = normalized(first.product_code_snapshot)
    if not number or number != task_key(first.production_task.task_number):
        raise BomWorkbookError("请核对用料页的生产单号、年份和子单后缀，不能按文件名或主单号分款。")
    if not name or not target or (code and expected and code != expected):
        raise BomWorkbookError("请核对产品名称和产品编号，补齐原表信息后再分款。")
    spec = _dimensions(meta["specification"])
    task_spec = _dimensions(first.specification_snapshot)
    if (spec and task_spec and spec != task_spec) or (not (code and expected) and not (spec and task_spec)):
        raise BomWorkbookError("请核对用料表和任务的产品规格、尺寸及编号，不能仅凭颜色分款。")
    if not _product_matches(name, target):
        # 同一子单可能分别写成成品和部件名称。须同时有同号任务页和相符的成品记录。
        if not task_header or target != _plain_name(task_header["product"]) or not spec or spec != task_spec:
            raise BomWorkbookError("请核对原表和任务中的产品名称、规格及材质，确认是否为同一款产品。")
        if ("铝管" in name and "铁管" in target) or ("铁管" in name and "铝管" in target):
            raise BomWorkbookError("用料页和任务的管材不一致，请核对铁管、铝管及产品型号。")
    warnings = []
    if not code or not expected:
        warnings.append("产品编号不全，请核对生产单号、产品名称和规格。")
    if name != target:
        warnings.append(f"用料页写“{meta['product_name']}”，任务写“{first.product_name_snapshot}”，请核对产品和部件。")
    return warnings


def positive_count(value):
    try:
        number = Decimal(str(value))
        if number.is_finite() and 0 < number < 10**14 and number == number.to_integral_value():
            return int(number)
    except InvalidOperation:
        pass
    return None


def check_totals(plan, products, task_header):
    total = sum(p.quantity for p in products)
    if not all(positive_count(p.quantity) for p in products) or positive_count(plan["source_quantity"]) != total:
        raise BomWorkbookError(f"用料表总数（{plan['metadata']['product_quantity'] or '空'}）与任务各款合计"
                               f"（{total}）无法核平，请核对样品、库存、分批及生产范围。")
    if not task_header:
        return
    summary = task_header["totals"]
    pieces = task_header["quantities"]
    if (not summary or not all(summary) or sum(summary) != total
            or Counter(pieces) != Counter(p.quantity for p in products) or task_header["complex"]):
        raise BomWorkbookError(f"同簿「{task_header['name']}」的件数或交货范围待核。请逐款核对数量、总数、分批、样品和库存。")


_TCX = re.compile(r"\d{2}-\d{4}(?:TCX|TPX|TC|TPG)")
_CHIP = re.compile(r"#(\d{1,4})(?!\d)|(?<![\d.])(\d{1,4})(?:#|号)")
_COLOR = re.compile(r"深粉红|深宝蓝|浅蓝|宝蓝|湖蓝|深蓝|藏青|玫红|梅红|酒红|墨绿|目绿|果绿|军绿|深灰|银灰|浅灰|米白|橘黄|卡其|咖啡|褐煤|迷彩|黑|白|红|灰|蓝|绿|粉|黄|橙|紫|橘")
_PATTERN = re.compile(r"瓢虫|老虎|狮子|独角兽|鲨鱼|水母|青蛙|长颈鹿|猫|狗|条纹|迷彩")


def _features(text):
    text = normalized(text).replace("黄秀", "/").replace("色号", "/")
    colors = set(_COLOR.findall(text.replace("目绿", "墨绿")))
    chips = {a or b for a, b in _CHIP.findall(text)}
    return colors, chips, set(_TCX.findall(text)), set(_PATTERN.findall(text))


def _score(block, product):
    colors, chips, pantone, pattern = block["features"]
    main_colors, main_chips, main_pantone, _ = block["main"]
    actual, codes, tcx, motifs = product["features"]
    if product["quantity"] != block["quantity"]:
        return 0
    if (pantone and tcx and pantone != tcx) or (main_pantone and tcx and main_pantone != tcx):
        return 0
    if (pattern and motifs and pattern != motifs) or (motifs and not pattern):
        return 0
    if chips and codes and not (chips & codes):
        return 0
    if main_chips and codes and not (main_chips & codes) and len(chips) <= 1:
        return 0
    if colors and actual and not (colors & actual):
        # 只有同色号的“灰 / 深灰”这类深浅简写可兼容。明确不同的颜色不能仅凭色号覆盖。
        if not (chips & codes or pantone & tcx) or not any(
            left in right or right in left for left in colors for right in actual
        ):
            return 0
    # 区标题常含共用黑色拼边；主料、完整配色和色号共同区分同件数的款。
    return (20 * len(tcx & pantone) + 10 * len(pattern & motifs) + 6 * len(chips & codes)
            + 4 * len(main_chips & codes) + 3 * len(main_colors & actual)
            + 2 * len(colors & actual) + int(bool(colors) and colors == actual))


def read_blocks(plan):
    sections = [s for s in plan["calculation_summary"]["source_sections"] if s["section_type"] == "FABRIC"]
    labels = set()
    ranges = []
    for section in sections:
        title = section["title"]
        row = section["source_title_row"]
        label = re.split(r"面辅料清单|面料清单|辅料清单", title)[0].strip("-/ ：")
        if not label or normalized(label) in labels:
            raise BomWorkbookError(f"A{row} 款色标题重复或缺失，请核对色号、图案和各区适用范围。")
        labels.add(normalized(label))
        ranges.append((section, row, title, label))
    blocks = []
    for section, row, title, label in ranges:
        lines = sorted((line for s in plan["sections"] for line in s["lines"]
                        if line["raw_values"].get("workbook_source_header_row") == section["source_header_row"]),
                       key=lambda line: line["source_row_number"])
        counted = [line for line in lines if positive_count(line.get("source_order_quantity"))]
        counts = {positive_count(line["source_order_quantity"]) for line in counted}
        if len(counts) != 1:
            raise BomWorkbookError(f"A{row}「{label}」没有唯一的订单量，请核对明细件数、批次和共用范围。")
        for line in counted:
            # 按件购买且原格给出了总量时，不能以另一款的总数代替本款需求。
            if normalized(line.get("unit")) not in ("PCS", "PC", "个", "只", "件", "粒", "枚", "套"):
                continue
            unit, total = line.get("purchase_consumption"), line.get("total_purchase_quantity")
            if not unit or not total:
                continue
            try:
                rate, amount = Decimal(unit), Decimal(total)
                consistent = (rate.is_finite() and amount.is_finite() and
                              (rate <= 0 or amount <= 0 or rate * Decimal(line["source_order_quantity"]) == amount))
            except InvalidOperation:
                consistent = False
            if not consistent:
                addr = line["raw_values"]["workbook_quantity_cells"].get("total_purchase_quantity") or f"第 {line['source_row_number']} 行"
                raise BomWorkbookError(f"{addr} {line['part_name']}采购数量不符，请核对每件用量、该款件数和总采购量。")
        raw = counted[0]["raw_values"]
        main = _features(raw.get("H") or raw.get("J") or "")
        features = _features(label)
        for a, b in zip(features[:3], main[:3]):
            if a and b and a.isdisjoint(b):
                raise BomWorkbookError(f"A{row}「{label}」与第 {counted[0]['source_row_number']} 行主料不符，请核对色卡、色号及拼色。")
        blocks.append(dict(key=str(row), title=f"A{row} {title}", quantity=counts.pop(), features=features, main=main))
    return blocks


def assign_blocks(plan, products, assignments=None):
    blocks = read_blocks(plan)
    if len(blocks) != len(products) or len(blocks) < 2:
        raise BomWorkbookError("分区数和任务款数无法一一对应，请核对子单、分批、库存、样品及每款件数。")
    if Counter(b["quantity"] for b in blocks) != Counter(p.quantity for p in products):
        raise BomWorkbookError("各分区订单量与任务各款件数不一致，请按颜色核对，不能按总数平分。")
    variants = []
    for p in products:
        color = " ".join(dict.fromkeys(str(x) for x in (
            p.color_name_snapshot, p.color_card_snapshot, p.color_code_snapshot) if x))
        evidence = color
        if normalized(p.color_code_snapshot).isdigit():
            evidence += " /#" + normalized(p.color_code_snapshot)
        variants.append(dict(id=str(p.pk), name=p.product_name_snapshot, code=p.product_code_snapshot,
                             color=color, quantity=int(p.quantity), features=_features(evidence)))
    mapping = {}
    for block in blocks:
        scores = [(_score(block, p), p["id"]) for p in variants]
        best = max(score for score, _ in scores)
        winners = [pk for score, pk in scores if score == best]
        if not best or len(winners) != 1 or winners[0] in mapping.values():
            raise BomWorkbookError(f"{block['title']} 无法唯一对应任务款色，请核对主料、拼色、色号及图案，不能仅按件数或图片选款。")
        mapping[block["key"]] = winners[0]
    if assignments is not None:
        chosen = {item["key"]: item["product_id"] for item in assignments}
        counts = {p["id"]: p["quantity"] for p in variants}
        if (len(assignments) != len(blocks) or set(chosen) != set(mapping)
                or set(chosen.values()) != set(mapping.values())
                or any(counts[chosen[b["key"]]] != b["quantity"] for b in blocks)):
            raise BomWorkbookError("每个分区须对应一款，件数必须相同，不能重复、遗漏或跨任务选款。")
        mapping = chosen
    for b in blocks:
        b["product_id"] = mapping[b["key"]]
        del b["main"], b["features"]
    for p in variants:
        del p["features"]
    return blocks, variants
