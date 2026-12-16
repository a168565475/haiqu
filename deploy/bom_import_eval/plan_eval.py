"""封存识别记录 → P1 分款复算。只使用预测侧证据，不读取答案、款号映射或历史分数。"""
import json
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal


def product_counts(rows):
    """优先使用明确款量。旧版缺款量时要求同款多行单耗和总耗反算结果唯一且与整批合计一致。"""
    counts = {}
    for variant in dict.fromkeys(r["variant"] for r in rows if r.get("variant")):
        scoped = [r for r in rows if r.get("variant") == variant]
        direct = {(r.get("evidence") or {}).get("applicable_products") or r.get("variant_quantity")
                  for r in scoped if isinstance(r.get("evidence") or {}, dict)}
        direct.discard(None)
        if not direct:
            ratios = []
            for r in scoped:
                q = r.get("quantity") or {}
                if q.get("per_unit") and q.get("net_total") and not any(
                        k.startswith("quantity") for k in r.get("unknown_fields", [])):
                    ratios.append(Decimal(str(q["net_total"])) / Decimal(str(q["per_unit"])))
            if len(ratios) < 2:
                return {}
            direct = set(ratios)
        if len(direct) != 1:
            return {}
        value = direct.pop()
        if int(value) != value or value <= 0:
            return {}
        counts[variant] = int(value)
    return counts


def package_counts(rows, counts):
    """把任务页同色不同装箱批的原格分别关联回款色。"""
    sources, summary = {}, {}
    for row in rows:
        evidence = row.get("evidence") or {}
        if not isinstance(evidence, dict):
            continue
        if "task_summary" in evidence:
            summary = evidence["task_summary"]
        for ref in evidence.get("product_color_source", []):
            cell = ref.rsplit("!", 1)[-1]
            if sources.setdefault(cell, row["variant"]) != row["variant"]:
                return {}
    totals, packages = Counter(), defaultdict(Counter)
    for source in summary.get("products", []):
        variant = sources.get(source["source_cell"])
        totals[variant] += source["product_quantity"]
        if source.get("pcs_per_carton"):
            packages[source["pcs_per_carton"]][variant] += source["product_quantity"]
    if totals != counts or summary.get("order_total") != sum(counts.values()):
        return {}
    return packages


def scope_for(row, counts, packages):
    if set(row.get("unknown_fields", [])) & {"适用性", "scope", "variant", "task"}:
        return {}
    total = sum(counts.values())
    evidence = row.get("evidence") or {}
    attrs = row.get("attributes") or {}
    if row.get("applies_to"):
        ids = row["applies_to"]
        if (len(set(ids)) == len(ids) and set(ids) <= counts.keys()
                and row.get("order_quantity") == sum(counts[v] for v in ids)):
            return {v: counts[v] for v in ids}
        return {}
    if attrs.get("applicable_order_units") == total:
        return counts
    if not isinstance(evidence, dict) or not evidence.get("scope", "").startswith("整单"):
        return {}
    size = evidence.get("order_quantity")
    if size is not None and size != total:
        subset = packages.get(attrs.get("items_per_carton"), {})
        return subset if sum(subset.values()) == size else {}
    q = row["quantity"]
    if size == total or (q.get("per_unit") and Decimal(str(q["per_unit"])) * total == q.get("net_total")):
        return counts
    return {}


def inputs(predictions):
    groups = defaultdict(list)
    for index, row in enumerate(predictions):
        groups[row["case"], row["task"], row["sheet"]].append(index)
    for indices in groups.values():
        rows = [predictions[i] for i in indices]
        if not any(not r.get("variant") for r in rows):
            continue
        counts = product_counts(rows)
        if len(counts) < 2:
            continue
        variants = {v: str(i) for i, v in enumerate(counts)}
        packages = package_counts(rows, counts)
        products = [{"id": variants[v], "quantity": n} for v, n in counts.items()]
        original, extracted = [], []
        for i in indices:
            r = predictions[i]
            if r.get("variant") or r["role"] != "MATERIAL":
                continue
            scope = scope_for(r, counts, packages)
            # 历史记录未系统标明供料来源。只重算制造归属，绝不据此创建采购。
            values = {k: str(v) if v is not None else None for k, v in r["quantity"].items()}
            # 固定 P1 基线为原来的通用制造量复算。三类的新口径在 P7 独立应用，
            # 这里只隔离计算输入，分款后仍用封存预测本身的分区评分。
            category = r["category"] or ""
            item = {"cell": r["cell"], "sheet": "S", "source_text": r["cell"], "name": "用料",
                    "category": "" if category in ("五金件", "塑料件类", "包材类") else category,
                    "unit": r["unit"] or "", "quantity": values, "supply": "待核"}
            if scope:
                item["applies_to"] = [variants[v] for v in scope]
                if scope != counts:
                    item["product_quantities"] = {variants[v]: n for v, n in scope.items()}
            else:
                item["scope"] = "UNKNOWN"
            original.append(i)
            extracted.append(item)
        if extracted:
            yield original, list(variants), {"task": "T", "products": products, "rows": extracted}


def backend_plans(payloads, project):
    # 仅使用已运行的本机后端，不创建容器、文件、测试库，也不打印业务输入或异常原文。
    script = """import json, sys
from apps.boms.import_plan import build_import_plan
print(json.dumps([build_import_plan(data)["lines"] for data in json.load(sys.stdin)]))
"""
    try:
        result = subprocess.run(["docker", "compose", "exec", "-T", "-e", "DJANGO_SETTINGS_MODULE=config.settings",
                                 "backend", "python", "-B", "-c", script], cwd=project, timeout=60,
                                input=json.dumps(payloads), capture_output=True, text=True, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("无法完成 P1 复算，请核对当前项目的本机 backend 服务和输入格式。") from exc
    return json.loads(result.stdout)


def replay(predictions, project):
    requests = list(inputs(predictions))
    plans = backend_plans([r[2] for r in requests], project)
    if not requests or len(plans) != len(requests):
        raise RuntimeError("P1 未返回完整的分款计划。")
    replacements = defaultdict(list)
    for (indices, variants, _), lines in zip(requests, plans):
        for line in lines:
            index = indices[line["source_index"]]
            replacements[index].append((variants[int(line["product_id"])], line))
    result = []
    for index, row in enumerate(predictions):
        if index not in replacements:
            result.append(row)
            continue
        for variant, line in replacements[index]:
            q = {**row["quantity"], "per_unit": line["per_unit"], "net_total": line["net_total"]}
            # 整批采购量不能复制到每个款。无逐款依据时按待核计分，不能借空值减少扣分项。
            if len(replacements[index]) > 1 and q.get("purchase_total") not in (None, 0):
                q["purchase_total"] = "UNKNOWN"
            result.append({**row, "variant": variant, "quantity": q})
    return result, {"核对范围的原行": sum(len(r[0]) for r in requests), "已定位原行": len(replacements),
                    "定位后明细": sum(map(len, replacements.values()))}
