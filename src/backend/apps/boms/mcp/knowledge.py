"""从知识库的物料和版式页摘取检索线索。无目录 ID、历史单据和计算规则。"""
import re
from collections import defaultdict
from unicodedata import normalize


ALIASES = {
    "HARDWARE": {"抽心铆钉": "抽芯铆钉", "十字盘头螺丝": "十字槽盘头螺钉"},
    "PLASTIC": {"锁心": "锁芯"},
    "PACKAGING": {"pe塑料袋": "PE袋", "opp塑料袋": "OPP袋", "吊卡": "产品吊卡"},
    "FABRIC": {"三明治网布": "网布", "侧单网布": "网布", "侧袋网布": "网布", "肩带珍珠棉": "珍珠棉"},
    "AUXILIARY": {"树脂宽齿拉链条": "拉链条"},
}

LAYOUTS = {
    "任务页与交期": ("生产单号", "产品名称", "下单日期", "交货日期"),
    "型材区": ("材质", "规格", "长度", "单耗", "原材料长度"),
    "配件区": ("配件名称", "规格", "单耗", "单位", "备注"),
    "面辅料与裁片": ("部位", "裁片名称", "裁片量", "原材料", "单采购量", "总采购量"),
    "包装与共用部件": ("包装方式", "每箱装量", "箱数"),
    "多款与分色": ("款号", "颜色", "数量"),
    "计算区与合计": ("型号", "长度", "直径", "单重", "总重"),
}
HEADERS = {value for fields in LAYOUTS.values() for value in fields}


def alias_hints(category, text):
    key = normalize("NFKC", text).strip().casefold()
    groups = [ALIASES.get(category, {})] if category else ALIASES.values()
    return list(dict.fromkeys(group[key] for group in groups if key in group))


def layout_examples(sheet):
    """同一行至少命中三个表头才展示样例，不推断数据行或归属。"""
    rows = defaultdict(set)
    for cell in sheet["cells"]:
        text = cell.get("text")
        if not isinstance(text, str) or text.strip() not in HEADERS:
            continue
        address = re.fullmatch(r"\$?[A-Z]{1,3}\$?([1-9][0-9]{0,6})", cell.get("ref") or "")
        if address:
            rows[int(address[1])].add(text.strip())
    examples = []
    for name, fields in LAYOUTS.items():
        for row, labels in rows.items():
            if len(labels.intersection(fields)) >= 3:
                sample = list(fields)
                if name == "配件区" and "颜色" in labels:
                    sample.insert(2, "颜色")
                examples.append({"name": name, "row": row, "sample_headers": sample})
                break
    return examples
