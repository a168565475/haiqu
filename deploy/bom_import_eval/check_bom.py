"""只读本地取证 JSON。输出规则编号和统计，不连接 ERP 或回显业务字段。"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from .bom_completeness import completeness_contexts
    from .bom_rule_eval import load_rules, verdict
else:
    from bom_completeness import completeness_contexts
    from bom_rule_eval import load_rules, verdict


RULES = Path(__file__).with_name("cases") / "rules.json"


def observations(payload):
    # R01–R14 的原格、数量和公式取证依赖独立资料。仅接受已经形成的条件上下文。
    for entry in payload.get("contexts", []):
        context = entry["context"]
        if not isinstance(context, dict):
            raise ValueError("规则上下文必须是对象")
        yield entry["rule"], context
    if "bills" in payload or "items" in payload:
        bills, items = payload["bills"], payload["items"]
        ids = set()
        for item in items:
            key = item["bom"], item["line_id"]
            if key[0] not in bills or not key[1] or key in ids:
                raise ValueError("明细所属单据或行标识有误")
            ids.add(key)
        for code, _, context, _ in completeness_contexts(bills, items):
            yield code, context


def run_checks(payload):
    rules = load_rules(RULES)
    counts = {code: Counter() for code in rules}
    for code, context in observations(payload):
        counts[code][verdict(rules[code], context)] += 1
    total = sum(counts.values(), Counter())
    missing = [code for code, count in counts.items() if not count]
    # 缺少整条规则的取证与已经明确判定“不适用”分开。
    incomplete = missing or total["资料不足"] or total["违规"] or not total["通过"]
    return {"退出码": int(bool(incomplete)), "合计": total, "未取证规则": missing, "各规则": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="本机取证 JSON")
    args = parser.parse_args()
    try:
        result = run_checks(json.loads(args.evidence.read_text(encoding="utf-8-sig")))
    except (OSError, LookupError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
        print(f"检查未完成，请核对本机取证文件及规则格式（{type(exc).__name__}）", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result["退出码"]


if __name__ == "__main__":
    sys.exit(main())
