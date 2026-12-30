"""到货登记的卡片上写什么：哪张生产任务单、到了什么材料、哪家供应商。"""


EVENT_CODE = "MATERIAL_RECEIPT_RECORDED"
MATERIALS, SUPPLIERS = 3, 2  # 卡片上地方小，多的只写共几样、几家
NAME_LENGTH = 16


def _clean(value) -> str:
    """名字里夹着的控制字符会让通知登记不上，连收货也办不成，先去掉。"""
    text = " ".join("".join(char for char in str(value or "") if char.isprintable() or char.isspace()).split())
    return text if len(text) <= NAME_LENGTH else text[:NAME_LENGTH - 1] + "…"


def _unique(values) -> list[str]:
    return list(dict.fromkeys(filter(None, map(_clean, values))))


def _material(lines) -> str:
    names = _unique(line.part_name_snapshot or line.material_snapshot for line in lines)
    if not names:
        return ""
    kinds = len({(line.part_name_snapshot, line.material_snapshot, line.specification_snapshot,
                  repr(line.material_attributes_snapshot)) for line in lines})
    sections = "、".join(_unique(line.section_title_snapshot for line in lines))
    text = "、".join(names[:MATERIALS]) + ("等" if len(names) > MATERIALS else "")
    return (f"{sections}：" if sections else "") + text + (f"，共 {kinds} 样" if kinds > min(len(names), MATERIALS) else "")


def _suppliers(lines) -> str:
    names = _unique(line.supplier_name_snapshot for line in lines)
    return "、".join(names[:SUPPLIERS]) + (f"等 {len(names)} 家" if len(names) > SUPPLIERS else "")


def _task_numbers(lines) -> str:
    tasks = [line.purchase_order_line.purchase_order.production_task for line in lines]
    return "、".join(dict.fromkeys(task.task_number for task in tasks if task))


def receipt_facts(lines) -> dict:
    """这一次到货的几样事实；没有的不给，卡片上就没有那一行。"""
    facts = {"task_number": _task_numbers(lines),
             "material_summary": _material(lines), "supplier_name": _suppliers(lines)}
    return {key: value for key, value in facts.items() if value}


def without_missing_facts(template, context):
    """没挂任务单的到货照旧写到货单号；没有材料名、供应商的不留空行。自己写的模板里混在一行的，只去掉缺的那一个。"""
    from .notification_catalog import VARIABLE

    missing = {name for name in ("task_number", "material_summary", "supplier_name") if not context.get(name)}
    shown = "document_no" in VARIABLE.findall(template)
    lines = []
    for line in template.split("\n"):
        fields = set(VARIABLE.findall(line))
        if fields and fields <= missing:
            if "task_number" in fields and not shown:
                lines.append("到货单号：{{document_no}}")
            continue
        lines.append(VARIABLE.sub(lambda match: "" if match[1] in missing else match[0], line))
    return "\n".join(lines)
