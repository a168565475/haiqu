"""Cross-check Codex's row inventory against the nonempty cells of the source file."""
import json
import re


class Reread(ValueError):
    pass


def material_rows(evidence, result):
    inventory = {}
    for source in evidence["sources"]:
        for sheet in source["sheets"]:
            rows = set()
            for cell in sheet["cells"]:
                ref = re.fullmatch(r"\$?[A-Z]+\$?([1-9][0-9]*)", cell["ref"])
                if ref:
                    rows.add(int(ref[1]))
            if rows:
                inventory[source["id"], sheet["name"]] = rows
    covered = {key: set() for key in inventory}
    targets = {(t["source"], t["product_line_id"]): [] for t in result["targets"]}
    for item in json.loads(result["coverage_json"]):
        key = (item["source"], item["sheet"])
        if key not in inventory:
            raise Reread("覆盖清单中出现不存在或全空的工作表。")
        first, last = item["first"], item["last"]
        if type(first) is not int or type(last) is not int or first < 1 or last < first:
            raise Reread("请用起止行号列出原表覆盖范围。")
        rows = {n for n in inventory[key] if first <= n <= last}
        if covered[key] & rows:
            raise Reread(f"{key[1]} 的行范围重复。")
        covered[key].update(rows)
        if item["kind"] == "material":
            ids = item["product_line_ids"]
            if not ids:
                raise Reread("用料行没有归属任务产品。")
            for pk in ids:
                if (key[0], pk) not in targets:
                    raise Reread("用料行引用了未提交的任务产品。")
                targets[key[0], pk].extend({"sheet": key[1], "row": n} for n in sorted(rows))
        elif item["kind"] not in ("header", "summary", "note", "task", "other") or not item.get("reason"):
            raise Reread("非用料行需要说明其业务含义。")
    for key, rows in inventory.items():
        missing = sorted(rows - covered[key])
        if missing:
            raise Reread(f"请重读 {key[1]}。这些非空行尚未核对：{missing[:40]}")
    if not targets or not all(targets.values()):
        raise Reread("至少一个任务产品没有原表用料行。")
    return targets
