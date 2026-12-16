"""复算已封存的目录 ID 预测。只读本机 JSON，不读取 ERP 或修改原始预测。"""

import hashlib
import json
from collections import Counter
from pathlib import Path


def _consensus(rows, field):
    ids = {v[field] for v in rows}
    return ids.pop() if len(ids) == 1 else None


def _metrics(rows):
    counts = Counter(r["result"] for r in rows)
    selected = counts["correct"] + counts["wrong"]
    eligible = selected + counts["miss"]
    return {
        "eligible": eligible, "no_id": counts["no_id"], "selected": selected,
        "correct": counts["correct"], "wrong": counts["wrong"], "miss": counts["miss"],
        "precision": counts["correct"] / selected if selected else None,
        "correct_coverage": counts["correct"] / eligible if eligible else None,
    }


def _row(gold, predictions, field, require_spec):
    choice = _consensus(predictions, field)
    if require_spec and not all(v["spec_checked"] and v["unit"] for v in predictions):
        choice = None
    if not gold["standard_id"]:
        result = "no_id"
    elif not choice:
        result = "miss"
    else:
        result = "correct" if choice == gold["standard_id"] else "wrong"
    return {**gold, "prediction": choice, "result": result}


def score(anchors, predictions):
    """合并用料需要来源全部一致，拆分用料不能重复使用同一个预测。"""
    used, standards = set(), set()
    views = {"choice": [], "first": [], "checked": []}
    for gold in anchors:
        task = gold["task"]
        identity = (task, gold["bom"], gold["section"], gold["idx"])
        if identity in standards:
            raise ValueError("标准答案行重复")
        standards.add(identity)
        rows = []
        for key in gold["keys"]:
            if (task, key) in used:
                raise ValueError("一个预测不能重复计分")
            used.add((task, key))
            rows.append(predictions[task][key])
        for view, output in views.items():
            output.append(_row(gold, rows, "first" if view == "first" else "choice", view == "checked"))
    extras = [(t, k) for t, answers in predictions.items() for k in answers if (t, k) not in used]
    return {
        "summary": {k: _metrics(rows) for k, rows in views.items()},
        "per_task": {t: _metrics(r for r in views["choice"] if r["task"] == t)
                     for t in sorted({a["task"] for a in anchors})},
        "extra": [{"task": t, "key": key, "prediction": predictions[t][key]["choice"]} for t, key in extras],
        "rows": views["choice"],
    }


def replay(sealed_path, alignment_path):
    raw = Path(sealed_path).read_bytes()
    mapping = json.loads(Path(alignment_path).read_bytes())
    if hashlib.sha256(raw).hexdigest() != mapping["sealed_sha"]:
        raise ValueError("预测与封存时不一致，停止评分")
    return {mode: score(mapping["anchors"], group) for mode, group in json.loads(raw)["modes"].items()}


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sealed", help="封存预测 JSON")
    cli.add_argument("alignment", help="按位置独立对齐的标准答案 JSON")
    args = cli.parse_args()
    for name, result in replay(args.sealed, args.alignment).items():
        print(name, json.dumps(result["summary"], ensure_ascii=False))
