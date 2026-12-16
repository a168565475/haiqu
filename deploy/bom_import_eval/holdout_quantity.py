"""P7 数量留出集。只在本机运行。freeze 只枚举答案文件名，score 必须校验两次封存。"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src/backend"
sys.path.insert(0, str(SOURCE))
try:
    from apps.boms.workbook_import import parse_bom_workbook
    from apps.boms.purchase_usage import non_purchase
finally:
    sys.path.pop(0)

VERSIONS = {
    "改前": "43fa968df17e68a509fc7d8cb1cfa9e254fc1153",
    "仅单耗": "8b7b006e0aa8bf451f3e58f81f90271cb0eb8c22",
    "改后": "1d07da989e04211f81029f3f76c88d2fb472fc26",
}
FIELDS = ("单耗", "总耗", "单采购量", "总采购量")
SERVICE = "src/backend/apps/boms/import_plan/service.py"
BOOK = "P7-数量十单-"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2, default=str).encode() + b"\n"
    with path.open("xb") as f:
        os.fchmod(f.fileno(), 0o400)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return digest(path)


def indexed(folder):
    result = defaultdict(list)
    for path in folder.rglob("*"):
        if path.suffix.lower() not in (".xls", ".xlsx", ".xlsm") or path.name.startswith(("~", "$", ".")):
            continue
        matches = set(re.findall(r"HT[- ]?(25\d{3})(?!\d)", path.name.upper()))
        if len(matches) == 1:
            result["HT" + matches.pop()].append(path)
    return result


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or ""))).upper()


def grids(path, *, max_col=24):
    book = openpyxl.load_workbook(path, read_only=True, keep_links=False, data_only=True)
    try:
        for sheet in book:
            if sheet.sheet_state != "visible":
                continue
            values = sheet.iter_rows(max_col=max_col, values_only=True)
            grid = [tuple("" if v is None else str(v).strip() for v in row) for row in values]
            if any("单耗" in compact("".join(r)) or "单采购" in compact("".join(r)) for r in grid):
                yield sheet.title, grid
    finally:
        book.close()


def select(src, answers, excluded):
    ordered = sorted(k for k in (src.keys() & answers.keys()) - set(excluded)
                     if len(src[k]) == len(answers[k]) == 1
                     and src[k][0].suffix.lower() == answers[k][0].suffix.lower() == ".xlsx")
    with_rows, missing = [], []
    for k in ordered:
        (with_rows if any(grids(src[k][0])) else missing).append(k)
    chosen = (with_rows + missing)[:10]
    if len(chosen) != 10:
        raise ValueError("不足十个一对一配对任务")
    return chosen, len(ordered), with_rows


def number(v):
    if v is None or not re.fullmatch(r"(?:\d+(\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?", str(v).strip()):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    return d if d.is_finite() and 0 <= d < 10 ** 14 else None


def as_text(v):
    num = number(v)
    return format(num.normalize(), "f") if num is not None else None


def kind(row):
    hdr = [compact(v) for v in row]
    if "单耗" in hdr and "总耗" in hdr:
        return "管材"
    if "单耗" in hdr and ("订单量" in hdr or "预算量" in hdr):
        return "配件"
    if "单采购量" in hdr and "总采购量" in hdr:
        return "面辅"
    return ""


def identity(block, cells):
    # 使用原格文字，不用数量纠正行错位。按同名物料在本页出现的顺序区分款色。
    name = cells[3] or cells[1] or cells[7]
    return block, compact(name)


def norm_unit(v):
    key = compact(v)
    return {"PCS": "个", "PC": "个", "M": "米", "KG": "千克", "公斤": "千克",
            "YARD": "码", "YD": "码", "碼": "码"}.get(key, key)


def external(text):
    return non_purchase(text) or "库存供" in text


def extract(task, path):
    """仅解析原表；目录为空，禁止读取历史 BOM、单重及任何业务库。"""
    items = []
    for page, (title, grid) in enumerate(grids(path), 1):
        plan = parse_bom_workbook(path, path.name, sheet_name=title, catalog_categories={})
        types = {}
        block = ""
        for index, cells in enumerate(grid, 1):
            block = kind(cells) or block
            types[index] = block
        count = int(plan["source_quantity"])
        for section in plan["sections"]:
            for row in section["lines"]:
                if row.get("component_kind"):
                    continue
                idx = row["source_row_number"]
                cells = grid[idx - 1]
                block = types[idx]
                category = section["title"]
                text = " ".join(cells)
                supply = "外供" if external(text) else ("自购" if "所有材料按生产单要求采购" in grid[5][2] else "待核")
                q = {}
                if block == "管材" and category == "管材类":
                    q.update(per_unit=row["unit_consumption"], net_total=row["total_consumption"])
                    # 只处理已明确给出支数的原格，不能用采购米数与支数互比。
                    if number(cells[16]) is not None:
                        q["purchase_total"] = number(cells[16]).to_integral_value(rounding=ROUND_CEILING)
                elif block == "配件":
                    q.update(per_unit=row["unit_consumption"], purchase_total=row["budget_quantity"])
                elif block == "面辅":
                    q.update(purchase_per_unit=row["purchase_consumption"], purchase_total=row["total_purchase_quantity"])
                else:
                    q.update(net_total=row["total_consumption"], purchase_total=row["total_purchase_quantity"])
                q = {k: as_text(v) for k, v in q.items() if as_text(v) is not None}
                if not q:
                    continue
                own_count = number(row.get("source_order_quantity"))
                bad_scope = own_count is not None and (not 0 < own_count <= count or int(own_count) != own_count)
                quantity = int(own_count) if own_count is not None and not bad_scope else count
                key = identity(block, cells)
                unit = row["unit"] or ""
                data = {"cell": f"D{idx}", "sheet": title, "source_text": text.strip() or row["part_name"],
                        "name": row["part_name"], "unit": unit, "category": category, "supply": supply, "quantity": q}
                if bad_scope:
                    data["scope"] = "UNKNOWN"
                items.append({"task": task, "page": page, "row": idx, "key": key, "category": category,
                              "unit": norm_unit(unit), "count": quantity, "supply": supply, "extraction": data})
    return sorted(items, key=lambda i: (i["page"], i["row"]))


REPLAY = """
import sys, json, django
from django.conf import settings
settings.DATABASES = {"default": {"ENGINE": "django.db.backends.dummy"}}
def local(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo"}:
        raise RuntimeError("offline only")
sys.addaudithook(local)
django.setup()
from apps.boms.import_plan import service
inputs, versions = json.load(sys.stdin)
result = {}
for key, code in versions.items():
    ns = {"__package__": service.__package__}
    exec(compile(code, "frozen-service", "exec"), ns)
    outputs = []
    for data in inputs:
        plan = ns["build_import_plan"](data)
        line = plan["lines"][0] if plan["lines"] else {}
        buy = plan["purchases"][0] if plan["purchases"] else {}
        source = data["rows"][0]
        external = source["supply"] == "外供"
        single = key != "改前" and source["category"] in {"五金件", "塑料件类", "包材类"}
        zero = "0" if external and not single and source["quantity"].get("purchase_total") == "0" else None
        outputs.append({"q": [line.get("per_unit"), line.get("net_total"),
                       buy.get("purchase_per_unit", line.get("purchase_per_unit")), buy.get("purchase_total", zero)],
                       "unit": line.get("unit"), "review": [q["code"] for q in plan["questions"]]})
    result[key] = outputs
print(json.dumps(result))
"""


def replay(items):
    programs = {name: subprocess.check_output(["git", "show", commit + ":" + SERVICE], cwd=ROOT, text=True)
                for name, commit in VERSIONS.items()}
    # 只执行固定历史提交中的计划函数。三轮使用同一份当前输入校验、换算和解析器。
    payload = [{"task": "holdout", "products": [{"id": "variant", "quantity": item["count"]}],
                "rows": [item["extraction"]]} for item in items]
    response = subprocess.run(
        ["docker", "compose", "exec", "-T", "-e", "DJANGO_SETTINGS_MODULE=config.settings",
         "-e", "TMPDIR=" + os.environ["TMPB"], "backend", "python", "-B", "-c", REPLAY],
        cwd=ROOT, check=True, input=json.dumps([payload, programs]), text=True, stdout=subprocess.PIPE)
    output = json.loads(response.stdout)
    for name, rows in output.items():
        if len(rows) != len(items):
            raise RuntimeError("回放数量和输入不一致")
        for src, pred in zip(items, rows):
            pred.update({k: v for k, v in src.items() if k != "extraction"})
            pred["unit"] = norm_unit(pred["unit"] or src["unit"])
    return output


def freeze(src, answers, excluded, folder):
    tasks, pool, qualified = select(src, answers, excluded)
    manifest = {"tasks": tasks, "pool": pool, "qualified": qualified, "excluded": excluded, "versions": VERSIONS,
                "rule": "单号唯一配对 xlsx，有明细优先，每组单号升序。只读可见用料页。", "sources": {}, "files": {}}
    items = []
    for task in tasks:
        file = src[task][0]
        before = digest(file)
        batch = extract(task, file)
        if digest(file) != before:
            raise ValueError("预测过程中原表发生变化")
        items.extend(batch)
        manifest["sources"][task] = {"hash": before, "rows": len(batch), "answer_file": answers[task][0].name}
    runs = replay(items)
    manifest["basis"] = {
        "supply": "仅作回放：C6 写所有材料按生产单要求采购的按自购，外供、客供、用库存除外。",
        "matching": "按单号、可见明细页次序、表段和原文品名，优先同一行，移动后仅在双方唯一时匹配。不得用数量对齐。",
        "metrics": "直接格与按确认表透算的生产量分开。三类配件只要求单耗，额外填写单列。缺表没有预测，保留有答案的分母。",
        "mode": "ERP 本机原表解析和导入计划逐格离线回放，不推测未列的数量。未保存真实草稿，未重调模型。",
    }
    manifest["programs"] = {key: digest(SOURCE / "apps/boms" / key) for key in
                            ("workbook_import.py", "workbook_sections.py", "workbook_components.py",
                             "purchase_usage.py", "import_plan/quantities.py", "import_plan/serializers.py")}
    for name, rows in {"原表提取": items, **runs}.items():
        manifest["files"][name] = save(folder / (BOOK + name + ".json"), rows)
    return save(folder / (BOOK + "封存.json"), manifest)


def load_sealed(src, answers, folder, seal):
    path = folder / (BOOK + "封存.json")
    if digest(path) != seal:
        raise ValueError("封存清单校验不通过")
    manifest = json.loads(path.read_bytes())
    runs = {}
    for name, expected in manifest["files"].items():
        file = folder / (BOOK + name + ".json")
        if digest(file) != expected:
            raise ValueError("封存预测发生变化")
        runs[name] = json.loads(file.read_bytes())
    for task, orig in manifest["sources"].items():
        if (len(src[task]) != 1 or digest(src[task][0]) != orig["hash"] or len(answers[task]) != 1
                or answers[task][0].name != orig["answer_file"]):
            raise ValueError("配对文件或原表有变化")
    if set(runs) != {*VERSIONS, "原表提取"} or manifest["versions"] != VERSIONS:
        raise ValueError("版本或文件缺失")
    return manifest, runs


def verify(src, answers, folder, seal):
    """仅从封存输入回放，不依赖本机特有的分页解析，也不打开确认答案。"""
    manifest, runs = load_sealed(src, answers, folder, seal)
    inputs = runs["原表提取"]
    counts = Counter(row["task"] for row in inputs)
    if (set(counts) - set(manifest["tasks"]) or any(
            counts[t] != manifest["sources"][t]["rows"] for t in manifest["tasks"])):
        raise ValueError("任务提取行数与清单不一致")
    current = replay(inputs)
    for version in VERSIONS:
        if current[version] != runs[version]:
            raise ValueError(f"{version} 计划输出与封存不一致")
    return f"{len(inputs)} 行，{len(VERSIONS)} 轮输出与封存逐项一致"


def headers(grid):
    block, counts = "", Counter()
    for i, row in enumerate(grid, 1):
        heading = kind(row)
        if heading:
            block = heading
            counts[block] += 1
        elif compact(row[0]) in {"总计", "总共", "合计"} or compact(row[1]) in {"总计", "总共", "合计"} or row[3] == "型号":
            block = ""
        yield i, row, block, counts[block], heading


def read_key(task, path):
    """独立读确认表，不调用候选排序或导入计划，不使用预测回填标准答案。"""
    omitted = []
    rows = []
    for page, (sheet, grid) in enumerate(grids(path, max_col=32), 1):
        net_boxes = []
        for idx, r, block, group, heading in headers(grid):
            if heading == "管材":
                columns = [j for j, label in enumerate(r) if compact(label) in {"箱数", "塑粉箱数"}]
                # 只允许取型材段内的独立箱数。
                end = next((i for i in range(idx, len(grid)) if kind(grid[i])), len(grid))
                net_boxes = [line[j] for line in grid[idx:end] if line[3].strip() not in ("塑粉", "喷塑粉")
                             for j in columns if number(line[j]) is not None]
            if not block or heading:
                continue
            direct, derived = [None] * 4, [None] * 4
            single = block == "配件"
            unit = norm_unit(r[10])
            if block == "管材":
                if compact(r[3]) in {"塑粉", "喷塑粉"}:
                    if r[15] == "箱":
                        unit = "箱"
                        direct[3] = as_text(r[16])
                        if len(net_boxes) == 1:
                            direct[1] = as_text(net_boxes[0])
                elif r[3] and (number(r[8]) is not None or number(r[9]) is not None):
                    direct[0], direct[1] = as_text(r[8]), as_text(r[9])
                    if number(r[16]) is not None:
                        direct[3] = as_text(number(r[16]).to_integral_value(rounding=ROUND_CEILING))
            elif single:
                direct[0] = as_text(r[8])
                if r[3] and r[8] and direct[0] is None:
                    omitted.append([task, sheet, idx, "I列非数字", r[8]])
            elif block == "面辅":
                if not (r[11] or r[13]):
                    continue
                if (re.search("圆珠|袋口珠|绳扣", r[3]) and unit == "个"
                        and re.search(r"\b(?:PP|PE|PVC|ABS|POM|PA)\b|塑料|塑胶", r[7], re.I)):
                    # 塑料件只应有生产单耗。L 是采购列，不能直接当独立生产答案。
                    omitted.append([task, sheet, idx, "塑料件仅有采购列，未单列生产单耗"])
                    continue
                direct[2], direct[3] = as_text(r[11]), as_text(r[13])
                # 辅助推算单列，绝不混入确认表直接给出的结果。
                rate, count, buy = number(r[11]), number(r[12]), number(r[13])
                text = compact(" ".join(r))
                if (not external(text) and not re.search("净耗|损耗|余量|单独采购", text)
                        and unit in ("米", "个", "片", "条", "件", "张", "套")
                        and rate and count and count == int(count) and buy and abs(rate * count - buy) < Decimal("0.000001")):
                    derived[0], derived[1] = as_text(rate), as_text(rate * count)
            if any(v is not None for v in direct):
                rows.append(dict(task=task, sheet=sheet, page=page, group=group, row=idx, key=list(identity(block, r)),
                                 unit=unit, direct=direct, derived=derived, single=single))
    if not rows:
        raise ValueError(f"{task} 的确认文件没有可核对的数据")
    return rows, omitted


def align(keys, guesses):
    """段内同名原格优先。余下双方均唯一才允许换行，不按距离或数量猜。"""
    def ident(r):
        return r["task"], r["page"], r["group"], *r["key"]
    pending = defaultdict(list)
    for i, row in enumerate(guesses):
        pending[ident(row)].append(i)
    result = [None] * len(keys)
    for i, key in enumerate(keys):
        candidates = pending[ident(key)]
        same = [j for j in candidates if guesses[j]["row"] == key["row"]]
        if len(same) == 1:
            result[i] = same[0]
            candidates.remove(same[0])
    counts = Counter(ident(key) for i, key in enumerate(keys) if result[i] is None)
    for i, key in enumerate(keys):
        if result[i] is not None:
            continue
        candidates = pending[ident(key)]
        if len(candidates) == counts[ident(key)] == 1:
            result[i] = candidates.pop()
    return result, sorted(j for group in pending.values() for j in group)


def judge(reference, pred, unit):
    verdict = []
    for idx, val in enumerate(reference):
        if val is None:
            verdict.append(None)
            continue
        if pred is None:
            verdict.append("未对齐")
            continue
        value = number(pred["q"][idx])
        if value is None:
            verdict.append("待核或空")
            continue
        expected = number(val)
        if unit == "码" and pred["unit"] == "米":
            expected *= Decimal("0.9144")
        elif not unit or unit != pred["unit"]:
            verdict.append("单位不同或缺失")
            continue
        verdict.append("正确" if abs(expected - value) < Decimal("0.000001") else "数值不同")
    return verdict


def metrics(rows):
    summary = {}
    for name in VERSIONS:
        version = {}
        for mode in ("直接", "推算", "合计"):
            status = {}
            for i, field in enumerate(FIELDS):
                counts = Counter(r[name][mode][i] for r in rows if r[name][mode][i])
                status[field] = {"正确": counts["正确"], "分母": sum(counts.values()), "状态": dict(counts)}
            version[mode] = status
        version["配件有多填"] = sum(r[name]["多填"] for r in rows)
        summary[name] = version
    return summary


def score(src, answers, folder, seal):
    manifest, runs = load_sealed(src, answers, folder, seal)
    keys, omitted, stamps, groups = [], [], {}, {}
    same = []
    for task in manifest["tasks"]:
        for page, (_, grid) in enumerate(grids(src[task][0]), 1):
            for i, _, _, group, _ in headers(grid):
                groups[task, page, i] = group
        answer = answers[task][0]
        stamps[task] = digest(answer)
        data, exceptions = read_key(task, answer)
        if digest(answer) != stamps[task]:
            raise ValueError("评分时确认文件发生变化")
        if stamps[task] == manifest["sources"][task]["hash"]:
            same.append(task)
        keys.extend(data)
        omitted.extend(exceptions)
    inputs = runs["原表提取"]
    for record in inputs:
        record["group"] = groups[record["task"], record["page"], record["row"]]
    mapped, other = align(keys, inputs)
    records = []
    for ref, j in zip(keys, mapped):
        row = {"确认": ref, "原行": inputs[j]["row"] if j is not None else None}
        for name in VERSIONS:
            prediction = runs[name][j] if j is not None else None
            if prediction and any(prediction[k] != inputs[j][k] for k in ("task", "page", "row", "key")):
                raise ValueError("预测错位")
            explicit = judge(ref["direct"], prediction, ref["unit"])
            formula = judge(ref["derived"], prediction, ref["unit"])
            row[name] = {"直接": explicit, "推算": formula, "合计": [x or y for x, y in zip(explicit, formula)],
                         "预测": prediction and prediction["q"], "待核": prediction and prediction["review"],
                         "多填": bool(ref["single"] and prediction and any(v is not None for v in prediction["q"][1:]))}
        records.append(row)
    usable = [t for t in manifest["tasks"] if manifest["sources"][t]["rows"] > 0]
    subsets = {"有原始明细": usable, "排除同文件": [t for t in usable if t not in same], "全部": manifest["tasks"],
               **{t: [t] for t in manifest["tasks"]}}
    summary = {}
    for scope, tasks in subsets.items():
        subset = [r for r in records if r["确认"]["task"] in tasks]
        summary[scope] = {"单号": tasks, "确认行": len(subset), "对齐行": sum(r["原行"] is not None for r in subset),
                          "各版本": metrics(subset)}
    output = {"封存": seal, "答案摘要": stamps, "完全相同": same, "结果": summary,
              "未对齐口径": "预测未对齐含确认表自身无独立答案的行。分母只使用确认表有值的字段，未对齐预测不作额外正确项。",
              "不能独立计分": omitted, "未对齐预测": [inputs[i] for i in other], "核验": records}
    return save(folder / (BOOK + "核验.json"), output)


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("operation", choices=("freeze", "verify", "score"))
    arg.add_argument("document", type=Path)
    arg.add_argument("output", type=Path)
    arg.add_argument("--exclude", nargs=3)
    arg.add_argument("--seal")
    args = arg.parse_args()
    src = indexed(args.document / "2025年生产任务单")
    answers = indexed(args.document / "2025年BOM")
    if args.operation == "freeze" and args.exclude:
        print(freeze(src, answers, args.exclude, args.output))
    elif args.operation == "verify" and args.seal:
        print(verify(src, answers, args.output, args.seal))
    elif args.operation == "score" and args.seal:
        print(score(src, answers, args.output, args.seal))
    else:
        arg.error("freeze 请指定三个排除单号，verify 和 score 请提供原封存哈希")


if __name__ == "__main__":
    main()
