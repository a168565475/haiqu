"""管材规格栏统一使用毫米。数字大小只作防错，不从整行或备注中截取数字。"""
import re
from dataclasses import dataclass
from decimal import Decimal
from unicodedata import normalize

NUMBER = r"[0-9]{1,8}(?:\.[0-9]{1,6})?"
SHAPES = ("椭圆管", "扁圆管", "矩形管", "方管", "扁管", "圆管", "D形管")
MARKS = "ΦФφфØø∅⌀"


def plausible_dimensions(sides, wall):
    if len(sides) not in (1, 2):
        return False
    narrowest, thickness = min(map(Decimal, sides)), Decimal(wall)
    return narrowest >= 10 and 0 < thickness < 10 and 2 * thickness < narrowest


def tube_shape(sides, wall, shape=""):
    """未标形状只认单外径和等边方管。长短边不同也可能是椭圆、扁圆。"""
    if not plausible_dimensions(sides, wall):
        return ""
    if len(sides) == 1:
        return "圆管" if shape in ("", "圆管") else ""
    equal = Decimal(sides[0]) == Decimal(sides[1])
    if shape == "圆管" or (shape == "方管" and not equal):
        return ""
    return shape or ("方管" if equal else "")


@dataclass(frozen=True)
class TubeDimensions:
    shape: str
    sides: tuple[str, ...]
    wall: str
    section_cells: tuple[str, ...]
    wall_cell: str


def read_tube_dimensions(cells, hint=""):
    """只读规格标题与切割长度之间的格子。组合格、拆列都保留实际来源列。"""
    numbers, refs = [], []
    explicit = hint
    wall_marked = False
    for ref, original in cells.items():
        value = normalize("NFKC", original).strip()
        if not value or (len(value) == 1 and value in MARKS):
            # 老模板首格固定印有 Φ，方管也沿用这个占位符。
            continue
        shape = next((s for s in SHAPES if value.startswith(s)), "")
        if shape:
            if explicit and explicit != shape:
                return None
            explicit = shape
            value = value[len(shape):].strip()
            if not value:
                continue
        if value[0] in MARKS:
            if explicit and explicit != "圆管":
                return None
            explicit = "圆管"
            value = value[1:].strip()
        value = re.sub(r"\s*(mm|毫米)$", "", value, flags=re.I)
        for token in re.split(r"\s*[*×✕xX]\s*", value):
            if wall_marked:
                return None
            if re.match(r"^(?:壁)?厚", token):
                if not numbers:
                    return None
                wall_marked = True
                token = re.sub(r"^(?:壁)?厚度?\s*:?\s*", "", token)
            if not re.fullmatch(NUMBER, token) or Decimal(token) <= 0:
                return None
            numbers.append(token)
            refs.append(ref)
    if len(numbers) not in (2, 3):
        return None
    sides, wall = tuple(numbers[:-1]), numbers[-1]
    shape = tube_shape(sides, wall, explicit)
    # 无形状的长短边仍保留截面与壁厚。未查明矩形或扁圆前不能自动关联。
    if not shape and (explicit or len(sides) != 2 or not plausible_dimensions(sides, wall)):
        return None
    return TubeDimensions(shape, sides, wall, tuple(dict.fromkeys(refs[:-1])), refs[-1])
