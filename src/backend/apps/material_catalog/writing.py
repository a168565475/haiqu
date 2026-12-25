"""物料属性的写法统一。原料管理保存、BOM 里临时新建、查重复三处都用这里。

- 显示值：存下来给人看的。直径符号一律是 ∅，全角换半角，数字之间的 ×、x、X 换成 *，去掉多余空格。
- 比较值：只用来判断是不是同一个。在显示值上再去掉 mm、毫米和小数末尾的 0，英文不分大小写。

只管新录入的，不改已经存下的选项；库存身份仍按原文算。前端同名函数在 materialWriting.ts，两边要一起改。
"""
import re


DIAMETER = "ΦΦФφϕфøØ⌀⌽"
FULL_WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " "}


def display_value(text, field_key=""):
    text = str(text).translate(FULL_WIDTH).strip()
    if field_key == "shape":
        # 形状里单独一个直径符号就是圆管，沿用全系统已有的叫法。
        return "圆管" if text in {*DIAMETER, "∅"} else re.sub(r"\s+", " ", text)
    text = re.sub(f"[{DIAMETER}]", "∅", text)
    text = re.sub(r"(?<=\d)\s*[×xX*]\s*(?=[\d∅])", "*", text)
    text = re.sub(r"∅\s+(?=\d)", "∅", text)
    return re.sub(r"[^\S\n]+", " ", text)


def compare_key(text, field_key=""):
    text = display_value(text, field_key).lower()
    text = re.sub(r"(?<=\d)\s*(?:mm|毫米)(?![a-z])", "", text)
    text = re.sub(r"(?<=\d)\s*\*\s*(?=[\d∅])", "*", text)
    return re.sub(r"(?<![\d.])(\d+)\.(\d*?)0+(?![\d.])", lambda m: f"{m[1]}.{m[2]}" if m[2] else m[1], text)
