"""离线复算五份封存预测。仅显示匿名编号、计数和准确率。"""
import argparse
import csv
import hashlib
import io
import json
import math
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from . import score_stage5 as scoring
    from .score_stage5 import FIELDS, ROLES, SUBFIELDS, UNKNOWN, metric, score
else:
    import score_stage5 as scoring
    from score_stage5 import FIELDS, ROLES, SUBFIELDS, UNKNOWN, metric, score


HERE = Path(__file__).resolve().parent
CASES = HERE / "cases"
PROJECT = HERE.parents[1]


class InputError(ValueError):
    """消息只含公开文件名、匿名表号和行序。"""


def read_bytes(path, label, expected=None):
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise InputError(f"{label}缺失或不可读，请核对本机资料目录。") from exc
    if expected is not None and hashlib.sha256(data).hexdigest() != expected:
        raise InputError(f"{label}的 SHA-256 与封存记录不同。")
    return data


def read_json(path, label, digest=None):
    try:
        return json.loads(read_bytes(path, label, digest))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise InputError(f"{label}的 JSON 格式有误。") from exc


def historical_metrics(history):
    # 当日草稿统计中，已确认的裁片和外供修订把部分“不符”转为“正确”。
    fields, total = {}, Counter()
    for name in FIELDS.values():
        counts = Counter(history["draft_counts"][name])
        gain = history["confirmed_gains"].get(name, 0)
        if not 0 <= gain <= counts["不符"]:
            raise InputError("历史修订数超过原不符项。")
        counts["正确"] += gain
        counts["不符"] -= gain
        fields[name] = metric(counts)
        total.update(counts)
    cases = history["cases"]
    return {
        "字段": fields, "八项合计": metric(total), "漏行分类": history["missing"],
        "行数": {k: sum(v[field] for v in cases.values()) for k, field in
               (("匹配", "matched"), ("漏行", "missing"), ("额外行", "extra"))},
    }


def decode_gold(data, bindings):
    # CSV 不含款色和物料字段值，同一原行可有多个角色或多条裁片。
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")))
    if reader.fieldnames != ["slot", "source_row", "role", *FIELDS]:
        raise InputError("脱敏答案的列顺序有误。")
    rows = []
    for entry in reader:
        slot = entry["slot"]
        detail = bindings["slots"][slot]
        row = int(entry["source_row"])
        if row < 1 or entry["role"] not in ROLES:
            raise InputError(f"脱敏答案第 {reader.line_num} 行的定位无效。")
        values = {key: bindings["values"][key][entry[key]] if entry[key] else None
                  for key in FIELDS if entry[key] != "?"}
        rows.append({
            "case": slot[0], "bom": slot, "task": detail["task"], "sheet": detail["sheet"],
            "variant": detail["variant"], "source_row": row, "role": entry["role"], "fields": values,
        })
    return rows


def valid_value(value):
    return (value is None or isinstance(value, str) or type(value) is int
            or (isinstance(value, float) and math.isfinite(value)))


def prediction_rows(data, case, label):
    if not isinstance(data, dict) or data.get("case") != case or not isinstance(data.get("rows"), list):
        raise InputError(f"{label} 的预测表身份或 rows 有误。")
    for i, row in enumerate(data["rows"], 1):
        error = InputError(f"{label} 的第 {i} 条预测缺少定位信息或字段格式错误。")
        if not isinstance(row, dict) or row.get("role") not in ROLES:
            raise error
        if type(row.get("source_row")) is not int or row["source_row"] < 1:
            raise error
        if any(not isinstance(row.get(k), str) or not row[k].strip() for k in ("task", "sheet", "cell")):
            raise error
        if row.get("variant") is not None and not isinstance(row["variant"], str):
            raise error
        unknown = row.get("unknown_fields", [])
        if not isinstance(unknown, list) or not all(isinstance(k, str) for k in unknown):
            raise error
        for key in FIELDS:
            v = row.get(key)
            if key in SUBFIELDS:
                if v is None or (isinstance(v, str) and v.strip().upper() in UNKNOWN):
                    continue
                if not isinstance(v, dict) or set(v) - set(SUBFIELDS[key]) or not all(map(valid_value, v.values())):
                    raise error
            elif not valid_value(v):
                raise error
        yield {**row, "case": label}


def load_inputs(root, manifest, history):
    private = read_json(root / "bindings.json", "本机答案映射 bindings.json", manifest["bindings_sha256"])
    cases = private["cases"]
    if set(cases) != set(history["cases"]) or set(cases) & set(manifest["blind_cases"]):
        raise InputError("五份旧表的范围不一致或混入了盲测。")
    for label, info in cases.items():
        read_bytes(Path(info["source"]).expanduser(), label + " 的原表", info["source_sha256"])
    gold = decode_gold(read_bytes(CASES / "expected.csv", "脱敏答案", manifest["expected_sha256"]), private)
    return cases, gold


def read_predictions(directory, cases, *, sealed):
    predictions = []
    for label, info in cases.items():
        path = directory / (info["case"] + ".json")
        if not sealed and not path.exists():
            path = directory / (label + ".json")
        data = read_json(path, label + " 的预测", info["prediction_sha256"] if sealed else None)
        predictions.extend(prediction_rows(data, info["case"], label))
    return predictions


def evaluate(predictions, gold, history, *, sealed):
    result = score(gold, predictions)
    for label, expected in history["cases"].items():
        rows = [row for row in gold if row["case"] == label]
        anchors = {(r["sheet"], r["source_row"]) for r in rows}
        observed = {(r["sheet"], r["source_row"]) for r in predictions if r["case"] == label}
        stats = result["各表"][label]
        stats.update({"原表行": len(anchors), "原表命中": len(anchors & observed),
                      "标准明细": len(rows), "款数": len({r["bom"] for r in rows})})
        if (len(rows), len(anchors), stats["款数"]) != (expected["expected"], expected["physical"], expected["boms"]):
            raise InputError(f"{label} 的标准明细范围与历史清单不同。")
        if sealed and (stats["匹配"], stats["漏行"], stats["额外行"], stats["原表命中"]) != (
                expected["matched"], expected["missing"], expected["extra"], expected["physical"]):
            raise InputError(f"{label} 的封存预测行数或定位结果与历史记录不同。")
    if sealed and result["漏行分类"] != history["missing"]:
        raise InputError("封存预测的漏行分类与历史记录不同。")
    result["范围"] = {key: sum(item[key] for item in result["各表"].values())
                    for key in ("款数", "原表行", "原表命中", "标准明细")}
    result["范围"]["预测明细"] = len(predictions)
    return result


def new_usage_matches(gold, originals, candidates):
    """只诊断新定位的标准行。数量复合字段的原评分规则不变。"""
    previous = {id(g) for g, p in scoring.match_rows(gold, originals) if g and p}
    current = {id(g): (g, p) for g, p in scoring.match_rows(gold, candidates) if g and p}
    added = current.keys() - previous
    result = {"新增匹配": len(added), "原匹配丢失": len(previous - current.keys())}
    for key, label in (("per_unit", "单耗"), ("net_total", "总耗")):
        correct = applicable = 0
        for identity in added:
            actual, guess = current[identity]
            expected = (actual["fields"].get("quantity") or {}).get(key)
            if scoring.empty(expected):
                continue
            applicable += 1
            values = scoring.predicted_values(guess)["quantity"]
            if isinstance(values, dict) and scoring.canonical(key, values.get(key)) == scoring.canonical(key, expected):
                correct += 1
        result[label + "相符/有标准值"] = f"{correct}/{applicable}"
    return result


def check_blind(root, manifest):
    records = read_json(root / "blind.json", "盲测清单", manifest["blind_sha256"])
    if sorted(records) != manifest["blind_cases"] or len({v["sha256"] for v in records.values()}) != 3:
        raise InputError("盲测清单数量不符或原件重复。")
    for label, item in records.items():
        read_bytes(Path(item["path"]).expanduser(), label + " 的原表", item["sha256"])
    return {key: v["review"] for key, v in records.items()}


def display(value):
    rate = value["准确率"]
    pct = "无计分项" if rate is None else f"{rate:.2f}%"
    return f'{value["分子"]}/{value["分母"]}  {pct}'


def report(output):
    print(output["模式"])
    if "数量对比" in output:
        print("阶段\t原范围保守计分\t有效整行\t单耗\t总耗\t单采购量\t总采购量")
        for name, result in output["数量对比"].items():
            print(name, display(result["原范围保守计分"]), display(result["整行"]),
                  *(display(v) for v in result["分项"].values()), sep="\t")
        print("原范围无可比值按未命中保留。有效整行及各分项剔除双方均空，保留漏行、额外行和待核。")
        print("C6 情景仅供旧表离线估算，假设“所有材料按生产单要求采购”中的无例外材料为自购。")
        print("旧表标准由历史资料重建，只评估数量字段，不能代表新单准确率或采购验证结果。")
        if "盲测核验" in output:
            print("盲测未计分  " + "  ".join(f"{k} {v}" for k, v in output["盲测核验"].items()))
        return
    if "分款复算" in output:
        print("  ".join(f"{k} {v}" for k, v in output["分款复算"].items()))
        print("  ".join(f"{k} {v}" for k, v in output["制造量核对"].items()))
    old = output["历史汇总"]
    current = output.get("本次评分")
    selected = current or old
    baseline = output.get("同口径封存基线")
    if baseline:
        print("项目\t候选预测\t同口径封存基线")
    elif current:
        print("项目\t重建标准逐行计算\t12 月 4 日历史汇总")
    for key in [*FIELDS.values(), "八项合计"]:
        comparison = baseline or old
        base = comparison.get(key) or comparison["字段"][key]
        now = selected.get(key) or selected["字段"][key]
        print(f"{key}\t{display(now)}" + ("\t" + display(base) if current else ""))
    if current:
        print("  ".join(f"{k} {v}" for k, v in current["范围"].items()))
    print("  ".join(f"{k} {v}" for k, v in selected["行数"].items()))
    print("  ".join(f"{k} {v}" for k, v in selected["漏行分类"].items()))
    if current:
        print("表号  款数  原表命中/原表行  标准明细  匹配  漏行  额外行")
        for label, c in current["各表"].items():
            print(f"{label:4}  {c['款数']:3}  {c['原表命中']:4}/{c['原表行']:<4}      "
                  f"{c['标准明细']:4}  {c['匹配']:4}  {c['漏行']:4}  {c['额外行']:4}")
        print("原草稿逐字段快照缺失。重建值仅用于旧表回归，分差不能解释为业务改进。")
    if "盲测核验" in output:
        print("盲测未计分  " + "  ".join(f"{k} {v}" for k, v in output["盲测核验"].items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--history", action="store_true", help="仅按历史汇总计算，不读取本机业务文件")
    mode.add_argument("--predictions", type=Path, help="评估候选目录下的五份新预测，与封存预测同口径比较")
    mode.add_argument("--p1", action="store_true", help="使用本机已运行的 backend 只复算旧预测的分款及制造用量")
    mode.add_argument("--p7", action="store_true", help="使用同一 P1 分款输出，分别对比数量评分口径和导入规则变化")
    parser.add_argument("--check-blind", action="store_true", help="附加核验三份盲测原件指纹，不读取答案")
    parser.add_argument("--json", action="store_true", help="输出匿名统计 JSON")
    args = parser.parse_args()
    if args.history and args.check_blind:
        parser.error("只看历史汇总时不读取盲测原件。")
    try:
        manifest = read_json(CASES / "manifest.json", "清单")
        if manifest["version"] != 1 or manifest["reference"] != "reconstructed":
            raise InputError("评测清单版本或参考集类型不受支持。")
        history = read_json(CASES / "history.json", "历史计数", manifest["history_sha256"])
        output = {"模式": "仅复算历史汇总，未进行逐行评分", "历史汇总": historical_metrics(history)}
        root = PROJECT / manifest["private_root"]
        if not args.history:
            cases, gold = load_inputs(root, manifest, history)
            originals = read_predictions(root / "predictions", cases, sealed=True)
            baseline = evaluate(originals, gold, history, sealed=True)
            output["模式"] = "12 月 4 日五份封存预测 × 重建标准答案，未重新调用 AI"
            if args.predictions or args.p1 or args.p7:
                if args.p1 or args.p7:
                    if __package__:
                        from .plan_eval import replay
                    else:
                        from plan_eval import replay
                    try:
                        candidates, output["分款复算"] = replay(originals, PROJECT)
                    except RuntimeError as exc:
                        raise InputError(str(exc)) from exc
                    output["制造量核对"] = new_usage_matches(gold, originals, candidates)
                    output["模式"] = "P1 旧预测分款及制造用量复算，未重做识别，未验证采购或新单准确率"
                else:
                    output["模式"] = "候选和封存预测使用同一套重建标准答案，未重新调用 AI"
                    candidates = read_predictions(args.predictions, cases, sealed=False)
                if args.p7:
                    if __package__:
                        from .quantity_eval import compare, workbook_evidence
                    else:
                        from quantity_eval import compare, workbook_evidence
                    output["模式"] = "P7 数量复算，沿用五份封存识别和 P1 分款，未重新识别"
                    try:
                        evidence = workbook_evidence(cases, candidates, read_bytes)
                    except RuntimeError as exc:
                        raise InputError(str(exc)) from exc
                    output["数量对比"] = compare(gold, candidates, evidence)
                else:
                    output["同口径封存基线"] = baseline
                    output["本次评分"] = evaluate(candidates, gold, history, sealed=False)
            else:
                output["本次评分"] = baseline
        if args.check_blind:
            output["盲测核验"] = check_blind(root, manifest)
        if args.json:
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            report(output)
    except InputError as exc:
        print(f"评测中止，{exc}", file=sys.stderr)
        return 2
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError, csv.Error) as exc:
        print(f"评测中止，输入资料结构有误（{type(exc).__name__}）。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
