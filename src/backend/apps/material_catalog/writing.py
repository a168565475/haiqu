"""物料属性的写法统一。原料管理保存、BOM 里临时新建、查重复三处都用这里。

- 显示值：存下来给人看的。直径符号一律是 ∅，全角换半角，数字之间的 ×、x、X 换成 *，去掉多余空格。
  圆管前面的数字补上 ∅；“配置、适配”多粗的管统一写“配”。例如“配19圆管”“适配Φ19圆管”都是“配∅19圆管”。
- 比较值：只用来判断是不是同一个。在显示值上再去掉 mm、毫米和小数末尾的 0，英文不分大小写。

品名也用这里的显示值。已经存下的由 normalize_material_writing 清理；库存身份仍按原文算。前端同名函数在 materialWriting.ts，两边要一起改。
"""
import re


DIAMETER = "ΦΦФφϕфøØ⌀⌽"
# 扁圆管、方管写的是两条边长，不是直径，不补。
ROUND_TUBE = re.compile(r"(?<![\d.∅*])(\d+(?:\.\d+)?)(?=(?:\*\d+(?:\.\d+)?)?圆管)|(?<=配)(\d+(?:\.\d+)?)(?=管)")
FULL_WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " "}


def display_value(text, field_key=""):
    text = str(text).translate(FULL_WIDTH).strip()
    if field_key == "shape":
        # 形状里单独一个直径符号就是圆管，沿用全系统已有的叫法。
        return "圆管" if text in {*DIAMETER, "∅"} else re.sub(r"\s+", " ", text)
    text = re.sub(f"[{DIAMETER}]", "∅", text)
    text = re.sub(r"(?<=\d)\s*[×xX*]\s*(?=[\d∅])", "*", text)
    text = re.sub(r"∅\s+(?=\d)", "∅", text)
    text = ROUND_TUBE.sub(lambda match: "∅" + match[0], text)
    text = re.sub(r"(?:配置|适配)(?=∅[\d.*]+圆?管)", "配", text)
    return re.sub(r"[^\S\n]+", " ", text)


def same_keys(text, field_key=""):
    """录入时拿来找已有选项的比较值。规格只写“19”的，已有“配∅19圆管”就是它。"""
    key = compare_key(text, field_key)
    size = re.fullmatch(r"∅?(\d+)", key) if field_key == "specification" else None
    return [key, f"配∅{size[1]}圆管"] if size else [key]


def compare_key(text, field_key=""):
    text = display_value(text, field_key).lower()
    text = re.sub(r"(?<=\d)\s*(?:mm|毫米)(?![a-z])", "", text)
    text = re.sub(r"(?<=\d)\s*\*\s*(?=[\d∅])", "*", text)
    return re.sub(r"(?<![\d.])(\d+)\.(\d*?)0+(?![\d.])", lambda m: f"{m[1]}.{m[2]}" if m[2] else m[1], text)
