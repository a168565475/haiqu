"""候选品名可等价的有限写法。此键不能替代规格、单位、用途和历史证据。"""
import re
from unicodedata import normalize


# 仅接受完整的纸箱号和明确盖型。内箱、外箱、电商、加硬等限定均不可丢弃。
_CARTON = re.compile(
    r"(?P<number>[1-9][0-9]*)(?P<marker>号)?[-/ ]?"
    r"(?:(?P<cover>全盖|半盖|天地盖)(?P<box>纸?箱)?|纸箱(?P<suffix>全盖|半盖|天地盖))"
)
_HAN_GAP = re.compile(r"(?<=[一-鿿])(?: *- *| +)(?=[一-鿿])")


def duplicate_key(name, category):
    """按英文目录分区生成保守的同名键。型号分隔符、尺寸小数点和一般的斜线都保留。"""
    text = normalize("NFKC", name).strip().casefold()
    text = re.sub(r"[‐‑－]", "-", text)
    text = re.sub(r"[фφ∅⌀](?=[0-9])", "φ", text)
    text = _HAN_GAP.sub("", text)
    if category == "HARDWARE":
        text = re.sub(r"(?<=铁件)分([左右上下])$", r"\1", text)
    if category == "TUBE":
        # 型材分区中，脚管和脚的管材简称等价。仍需同一截面、管形、壁厚和材质。
        text = re.sub(r"(?<=脚)管$", "", text)
    if category == "PACKAGING":
        match = _CARTON.fullmatch(text)
        if match and (match["marker"] or match["box"] or match["suffix"]):
            cover = match["cover"] or match["suffix"]
            text = f"{match['number']}号{cover}纸箱"
    return f"{category}:{text}"
