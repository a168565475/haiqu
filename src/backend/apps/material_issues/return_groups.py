"""退料复用领料单冻结的合并关系。实收登记和没有同一原库存的凭证仍逐行处理。"""
from collections import defaultdict
from decimal import Decimal
from uuid import uuid5

from apps.core.api.exceptions import Conflict
from .metal_task import is_raw_task, source_key


def _batch_root(source):
    issue = source.line.issue
    root = issue.assembly_root
    if (source.kind == "REGISTER" or not root or not is_raw_task(root)
            or root.production_task_id != issue.production_task_id or root.workshop_id != issue.workshop_id
            or str(issue.pk) not in root.assembly_batch["members"]):
        return None
    return root


def source_groups(sources, grouped):
    if not grouped:
        return {str(s.source_id): [s] for s in sources}
    origins, batches = {}, defaultdict(list)
    for source in sources:
        line = source.line
        issue = line.issue
        root = _batch_root(source)
        if not root:
            batches[source.source_id].append(source)
            continue
        if root.pk not in origins:
            origins[root.pk] = {origin: row["id"] for row in root.assembly_batch["lines"] for origin in row["origins"]}
        requirement = line.requirement_id or line.semi_requirement_id or line.semi_finished_balance_id
        group = origins[root.pk].get(source_key(root, issue, requirement))
        # 余额 ID 包含库区和实物身份；不同原料批次、整管换算和计量规则不能互相抵用。
        key = (root.pk, group, source.kind, source.movement.balance_id, source.issue_units_per_stock_unit,
               line.line_type, line.section_code_snapshot, line.unit_id, line.conversion_snapshot.get("integer_required", False))
        batches[key if group else source.source_id].append(source)

    result = {}
    for batch in batches.values():
        if len(batch) == 1 or len({s.line.pk for s in batch}) < len(batch):
            # 同一明细拆出的多笔流水共用一个可退上限，不能把上限重复相加。
            result.update((str(s.source_id), [s]) for s in batch)
        else:
            identity = ",".join(sorted(str(s.source_id) for s in batch))
            result[str(uuid5(batch[0].line.issue.assembly_root_id, identity))] = batch
    return result


def display_candidates(groups, candidates):
    by_id = {row["source_id"]: row for row in candidates}
    result = []
    for key, batch in groups.items():
        rows = [by_id[str(s.source_id)] for s in batch]
        root = _batch_root(batch[0])
        if not root:
            result.append(rows[0])
            continue
        summary = dict(rows[0], source_id=key, issue_number=root.issue_number,
                       source_issue_numbers=list(dict.fromkeys(r["issue_number"] for r in rows)),
                       product_name="、".join(dict.fromkeys(r["product_name"] for r in rows if r["product_name"])))
        for field in ("issued_quantity", "returned_quantity", "available_quantity"):
            summary[field] = str(sum(Decimal(r[field]) for r in rows))
        # ETag 同时核对各来源，避免总量相同、可退归属已变时沿用旧选择。
        summary["_limits"] = [(r["source_id"], r["available_quantity"], r["returned_quantity"]) for r in rows]
        summary["limit_reason"] = " ".join(dict.fromkeys(r["limit_reason"] for r in rows if r["limit_reason"]))
        result.append(summary)
    return result


def split_items(groups, candidates, items):
    # 调用方已锁定可见的原单并复核版本。按原领料顺序分摊，后续逐笔复核共用额度、退回原库存。
    by_id = {row["source_id"]: row for row in candidates}
    result = {}
    for key, item in items.items():
        if len(groups[key]) == 1:
            result[key] = item
            continue
        remaining = item["quantity"]
        for source in groups[key]:
            source_id = str(source.source_id)
            row = by_id[source_id]
            amount = min(remaining, Decimal(row["available_quantity"]))
            if amount > 0:
                result[source_id] = dict(item, source_id=source.source_id, quantity=amount)
                remaining -= amount
            if not remaining:
                break
        if remaining:
            raise Conflict(f'{row["material_name"]}超过可退数量。')
    return result
