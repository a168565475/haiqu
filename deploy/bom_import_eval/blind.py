"""只读复核 P6 离线盲测。原件、封存预测、经办人答案与问项裁定分开保管。"""
import argparse
import hashlib
import io
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

if __package__:
    from . import run, score_stage5 as scoring
else:
    import run
    import score_stage5 as scoring


CASES = ("F", "G", "H")
LIMITS = {"分区": 95, "品名": 95, "单位": 95, "数量": 90}
ROLES = {"物料": "MATERIAL", "车缝部位": "SEWN_PART", "裁片": "CUT_PIECE"}
ASK = "需问"
PARTS = scoring.SUBFIELDS
COLUMNS = (*list(scoring.FIELDS)[:6], *PARTS["quantity"], *PARTS["links"])
LABELS = dict(zip(COLUMNS, ("分区", "品名", "规格", "颜色", "门幅", "单位", "单耗",
                            "总耗", "总采购量", "单采购量", "父部位行", "原料行")))
HEADERS = ["页序", "原行", "原格摘录", "任务页行", "角色",
           *("门幅（米）" if key == "width" else LABELS[key] for key in COLUMNS), "需问原因"]
InputError = run.InputError


class Pending(ValueError):
    """尚无完整的独立标准，不能生成分数。"""


def load_sealed():
    manifest = run.read_json(run.CASES / "manifest.json", "原件清单")
    seal = run.read_json(run.CASES / "p6_seal.json", "P6 封存清单")
    root = run.PROJECT / manifest["private_root"]
    if seal["registry_sha256"] != manifest["blind_sha256"]:
        raise InputError("原件登记指纹不一致。")
    run.check_blind(root, manifest)
    registry = run.read_json(root / "blind.json", "原件登记", seal["registry_sha256"])
    pack = run.read_json(root / "P6盲测预测.json", "P6 预测", seal["prediction_sha256"])
    if (pack["format"] != seal["format"] or pack["registry_sha256"] != seal["registry_sha256"]
            or pack["created_utc"] != seal["created_utc"] or set(registry) != set(CASES)
            or pack["source_fingerprints"] != {c: registry[c]["sha256"] for c in CASES}):
        raise InputError("预测与原件未一一对应。")
    pack["task_numbers"] = {c: registry[c]["case"] for c in CASES}
    return root, pack, seal


def signed(person, when):
    if not isinstance(person, str) or person.strip() in ("", "待确认", "待核", "未确认", ASK):
        return False
    try:
        day = when.date() if isinstance(when, datetime) else date.fromisoformat(str(when))
    except ValueError:
        return False
    return day <= date.today()


def plain(cells, label):
    if any(c.data_type in {"f", "e"} for c in cells):
        raise InputError(f"{label} 的答案必须填值，不接受公式或错误格。")
    return [(c.value.strip() or None) if isinstance(c.value, str) else c.value for c in cells]


def positive(value, label):
    n = scoring.numeric(value)
    if n is None or n < 1 or n > 1048576 or n != int(n):
        raise InputError(f"{label} 的页序、款行或原行号不正确。")
    return int(n)


def task_family(value):
    code = scoring.clean(value).upper()
    match = re.fullmatch(r"HT[- ]?(\d{5})(?:-\d+)?", code)
    if not match:
        raise InputError("实际任务号格式不正确，请核对原表主单或子单号。")
    return match[1]


def scope_of(book, pack):
    main = book["核对进度"]
    if main["C24"].value != pack["registry_sha256"]:
        raise InputError("核对表与原件登记不一致。")
    missing = []
    for i, case in enumerate(CASES, 6):
        person, when, state = plain([main[f"{col}{i}"] for col in "GHI"], case)
        if main[f"B{i}"].value != case or state != "已独立确认" or not signed(person, when):
            missing.append(case)
    if missing:
        raise Pending("、".join(missing) + " 还缺核对人、有效日期或独立确认。")
    selected, known = {}, {}
    index = 6
    for case in CASES:
        for info in pack["cases"][case]["sheets"]:
            page = case, info["sheet"]
            known[page] = set(info["rows"])
            label = f"原表范围第 {index} 行"
            cells = [book["原表范围"][f"{col}{index}"] for col in "BCGH"]
            code, number, decision, task = plain(cells, label)
            if (code, number) != page:
                raise InputError(f"{label} 的页序与原件不符。")
            if decision not in ("采用", "不采用"):
                raise Pending(f"{label} 尚未决定是否采用。")
            if decision == "采用":
                if not task or task in (ASK, "待核", "待确认"):
                    raise Pending(f"{label} 缺实际任务号。")
                if task_family(task) != task_family(pack["task_numbers"][case]):
                    raise InputError(f"{label} 的任务号与原表不是同一单。")
                selected[page] = str(task)
            index += 1
    if {c for c, _ in selected} != set(CASES):
        raise Pending("每份原表至少要采用一张用料页。")
    return selected, known


def fields_from(values, role, label):
    raw = dict(zip(COLUMNS, values))
    if (not all(raw[k] is not None for k in ("name", "category", "unit"))
            or all(raw[k] is None for k in PARTS["quantity"])):
        raise Pending(f"{label} 缺分区、品名、单位或数量。缺资料请明确填“需问”。")
    for key, value in raw.items():
        if value is None or value == ASK:
            continue
        if isinstance(value, bool) or str(value).upper() in scoring.UNKNOWN:
            raise InputError(f"{label} 的{LABELS[key]}应填明确值或“需问”。")
        if key in PARTS["quantity"] or key == "width":
            number = scoring.numeric(value)
            if number is None or number < 0:
                raise InputError(f"{label} 的{LABELS[key]}应是非负数或“需问”。")
        if key in PARTS["links"]:
            raw[key] = positive(value, label)
    if role == "CUT_PIECE" and any(raw[k] is None for k in PARTS["links"]):
        raise Pending(f"{label} 缺父部位行或原料行。")
    if role != "CUT_PIECE" and any(raw[k] is not None for k in PARTS["links"]):
        raise InputError(f"{label} 只有裁片可填两项关联。")
    return {k: {part: raw[part] for part in PARTS[k]} if k in PARTS else raw[k] for k in scoring.FIELDS}


def read_answers(book, pack):
    selected, known = scope_of(book, pack)
    expected = {(c, k, n) for (c, k) in selected for n in known[c, k]}
    visited, skipped, gold = set(), set(), []
    for case in CASES:
        sheet = book[case]
        headers = next(sheet.iter_rows(min_row=6, max_row=6, min_col=2, max_col=19, values_only=True))
        if list(headers) != HEADERS:
            raise InputError(f"{case} 的核对表头有误。")
        for i, cells in enumerate(sheet.iter_rows(min_row=7, min_col=2, max_col=19), 7):
            label = f"{case} 表第 {i} 行"
            page, source, _, variant, kind, *data = plain(cells, label)
            if not kind and variant is None and all(v is None for v in data):
                continue
            page, source = positive(page, label), positive(source, label)
            ref = case, page, source
            if ref not in expected:
                raise InputError(f"{label} 的原行不存在或该页未采用。")
            if ref in skipped or (kind == "略过" and ref in visited):
                raise InputError(f"{label} 的原行有重复略过或与录入冲突。")
            visited.add(ref)
            if kind == "略过":
                if variant is not None or any(x is not None for x in data):
                    raise InputError(f"{label} 标了略过但有答案。")
                skipped.add(ref)
                continue
            if kind not in ROLES:
                raise Pending(f"{label} 还没选角色。")
            pid = str(positive(variant, label))
            if pid not in pack["cases"][case]["products"]:
                raise InputError(f"{label} 的任务页行不在原件款行中。")
            fields = fields_from(data[:-1], ROLES[kind], label)
            if ASK in data[:-1] and (not isinstance(data[-1], str) or data[-1] in ("", ASK)):
                raise Pending(f"{label} 缺具体需问原因。")
            gold.append({"case": case, "sheet": page, "source_row": source, "role": ROLES[kind],
                         "variant": pid, "task": str(page), "bom": f"{case}/{page}/{pid}", "fields": fields,
                         "index": i, "reason": data[-1]})
    if expected - visited:
        c, k, n = min(expected - visited)
        raise Pending(f"采用页还有 {len(expected - visited)} 个原行没核对，首处为 {c} 第 {k} 页第 {n} 行。")
    if {(x["case"], x["sheet"]) for x in gold} != set(selected):
        raise Pending("已采用的每张用料页至少要有一条有效明细。")
    targets = {(x["bom"], x["role"], x["source_row"]) for x in gold}
    for row in gold:
        if row["role"] == "CUT_PIECE":
            for key, role in scoring.LINKS.items():
                target = row["fields"]["links"][key]
                if target != ASK and (row["bom"], role, target) not in targets:
                    raise InputError(f'{row["case"]} 表第 {row["index"]} 行缺同页同款的关联目标。')
    return gold, set(selected)


def read_book(data, pack):
    try:
        import openpyxl
    except ImportError as exc:
        raise InputError("读取核对表需要使用本机已有 openpyxl 的 Python。") from exc
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if book.sheetnames != ["核对进度", "原表范围", *CASES]:
            raise InputError("核对表缺页或顺序有误。")
        return read_answers(book, pack)
    finally:
        book.close()


def selected_predictions(pack, selected):
    # 已在看答案前明确提问的冲突页，按人工范围取用。其他多猜的页仍作为额外行扣分。
    alternatives = {(c, p["sheet"]) for c, rec in pack["cases"].items() for p in rec["pages"]
                    if p["scope"] == "待经办人选择"}
    excluded = alternatives - selected
    return [dict(r, task=str(r["sheet"])) for r in pack["rows"] if (r["case"], r["sheet"]) not in excluded]


def question_items(gold, predictions):
    pending = {}
    for actual, guess in scoring.match_rows(gold, predictions):
        if not actual or not guess:
            continue
        for field in scoring.FIELDS:
            for key in PARTS.get(field, (field,)):
                value = actual["fields"][field]
                reference = value[key] if field in PARTS else value
                if reference != ASK:
                    continue
                result = guess[field].get(key) if field in PARTS else guess[field]
                text = guess["questions"].get(key, "")
                anchor = f'第{guess["sheet"]}页 {guess["cell"]} · '
                # 有猜值、无原格、泛泛待核均不给提问分。语义是否准确由独立复核人决定。
                if result is not None or not text.startswith(anchor) or "？" not in text:
                    continue
                ident = f'{actual["case"]}.{actual["index"]}.{key}'
                pending[ident] = {"原格": anchor[:-3], "任务页行": actual["variant"], "字段": LABELS[key],
                                  "需问原因": actual["reason"], "封存问题": text, "裁定": None}
    return pending


def adjudicate(items, review, binding):
    if not items:
        return set()
    if not review or not signed(review.get("复核人"), review.get("日期")):
        raise Pending(f"还有 {len(items)} 个需问字段要核对提问内容。")
    if review.get("指纹") != binding or set(review.get("问项", {})) != set(items):
        raise InputError("复核表与标准答案、封存预测或问题集合不符。")
    accepted = set()
    for ident, item in items.items():
        check = dict(review["问项"][ident])
        verdict = check.pop("裁定", None)
        if {**check, "裁定": None} != item:
            raise InputError("待审原格、原因或提问有变动。")
        if verdict not in ("问对", "问错"):
            raise Pending("还有未裁定的待问项。")
        if verdict == "问对":
            accepted.add(ident)
    return accepted


def apply_verdicts(gold, predictions, accepted):
    # 复用第五阶段的复合字段比较。只有期望追问且明确判对的格才可等价计分。
    result = []
    for actual, guess in scoring.match_rows(gold, predictions):
        if not guess:
            continue
        rec = {**guess, "quantity": dict(guess["quantity"]), "links": dict(guess["links"])}
        for field in scoring.FIELDS:
            for key in PARTS.get(field, (field,)):
                ref = actual["fields"][field] if actual else None
                if field in PARTS and ref is not None:
                    ref = ref[key]
                if ref != ASK and key not in guess["questions"]:
                    continue
                ident = f'{actual["case"]}.{actual["index"]}.{key}' if actual else None
                value = ASK if ref == ASK and ident in accepted else "UNKNOWN"
                if field in PARTS:
                    rec[field][key] = value
                else:
                    rec[field] = value
        result.append(rec)
    return result


def thresholds(result):
    return all((v := result["字段"][field])["分母"] > 0 and
               v["分子"] * 100 >= percent * v["分母"] for field, percent in LIMITS.items())


def evaluate(gold, predictions, accepted):
    rows = apply_verdicts(gold, predictions, accepted)
    stats = {}
    for case in CASES:
        report = scoring.score([r for r in gold if r["case"] == case], [r for r in rows if r["case"] == case])
        stats[case] = {"行数": report["行数"], "字段": report["字段"], "四项达到门槛": thresholds(report)}
    overall = scoring.score(gold, rows)
    return {"逐表": stats, "合计": overall, "三份分别达到门槛": all(s["四项达到门槛"] for s in stats.values()),
            "已判对的提问字段": len(accepted), "范围": "离线识别。未验收真实客户端、保存、回读或上线。"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", type=Path, help="人工填写的本机独立核对表")
    reviews = parser.add_mutually_exclusive_group()
    reviews.add_argument("--prepare-review", action="store_true", help="仅在答案完整后，在本机资料目录生成问项复核表")
    reviews.add_argument("--review", type=Path, help="已由经办人裁定的问项 JSON")
    args = parser.parse_args(argv)
    try:
        root, pack, seal = load_sealed()
        if not args.answers:
            counts = Counter((r["case"], r["page_state"] == "visible") for r in pack["rows"])
            for c in CASES:
                print(c, "可见页候选", counts[c, True], "隐藏页候选", counts[c, False],
                      "解析器", pack["cases"][c]["parser"]["status"])
            raise Pending("原件与预测指纹一致，未提供独立核对表。")
        data = run.read_bytes(args.answers, "独立核对表")
        gold, selected = read_book(data, pack)
        predictions = selected_predictions(pack, selected)
        items = question_items(gold, predictions)
        binding = {"标准答案": hashlib.sha256(data).hexdigest(), "预测": seal["prediction_sha256"]}
        if items and args.prepare_review:
            path = root / ("P6提问复核_" + binding["标准答案"][:12] + ".json")
            report = {"指纹": binding, "复核人": None, "日期": None, "问项": items}
            with path.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
            print(f"已生成本机 {path.name}，请逐项填写问对或问错。")
        review = run.read_json(args.review, "提问复核表") if args.review else None
        approved = adjudicate(items, review, binding)
        print(json.dumps(evaluate(gold, predictions, approved), ensure_ascii=False, indent=2))
        return 0
    except Pending as exc:
        print(f"待评分。{exc}")
        return 1
    except FileExistsError:
        print("复核文件已存在，未覆盖。请核对后用 --review 读取。", file=sys.stderr)
    except InputError as exc:
        print(f"无法评分。{exc}", file=sys.stderr)
    except (BadZipFile, KeyError, TypeError, ValueError, OSError, AttributeError, IndexError, SyntaxError, StopIteration):
        print("核对资料不可读或格式不符，未生成分数。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
