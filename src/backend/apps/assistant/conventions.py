"""“低于多少就写上哪几个字”这种约定，由程序保证：查到的行先标好，回答里漏写的补在最后。别的约定照旧由模型对着做。"""
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from .grounding import normalize

_QUOTES = "“”\"「」"
_RULE = re.compile(
    rf"^(?:以后)?(?:说到|说起|问到|问起|说|问)?(?P<what>[^，,。；;的\d{_QUOTES}]{{0,12}}?)(?:的?库存)?[，,]?\s*(?:低于|少于|不到|不足)\s*(?P<below>\d+(?:\.\d+)?)\s*"
    rf"(?P<unit>根|支|条|件|个|只|套|张|卷|米|片|块|包|箱|公斤|千克|kg)[^。；;不别勿免{_QUOTES}]{{0,12}}?(?:写|标|注明|加)[^不别勿免{_QUOTES}]{{0,4}}[{_QUOTES}](?P<word>[^{_QUOTES}]{{1,12}})[{_QUOTES}]")
_TUBES = ("管材", "管子", "管料")
HOW = "rows 里带 mark 的，说到那一行的数量时，把 mark 里的字写在那个数量后面。"


@dataclass(frozen=True)
class LowMark:
    what: str  # 说的是哪种料；空的是所有库存
    below: Decimal
    unit: str
    word: str

    def about(self, row: dict) -> bool:
        words = "".join(str(row.get(key) or "") for key in ("name", "specification", "material", "color", "category"))
        return row.get("unit") == self.unit and (self.what in words or (self.what in _TUBES and "管" in words))


def read_rules(texts: Iterable[str]) -> list[LowMark]:
    """认得出的才由程序管。写了客户的（“某某客户的管材”）不认：库存不分客户。"""
    return [LowMark(found["what"], Decimal(found["below"]), found["unit"], found["word"]) for text in texts if (found := _RULE.match(" ".join(text.split())))]


def mark(rules: list[LowMark], tool: str, result: dict) -> None:
    """在查到的库存里标好。同一种料有两条约定的，按排在前面的那条。"""
    data = result.get("data")
    if not rules or tool != "find_stock" or not isinstance(data, dict):
        return
    for row in data.get("rows", []):
        rule = next((rule for rule in rules if rule.about(row)), None)
        if rule and row.get("quantity") is not None and Decimal(str(row["quantity"])) < rule.below:
            row["mark"] = rule.word
            result["how"] = HOW


def left_out(text: str, steps) -> str:
    """回答里说了数量、却没写上那几个字的，写成一句补在后面；都写了，或者没说到，返回空。"""
    lines = [re.sub(r"[*`\s]", "", normalize(line)) for line in text.splitlines()]
    rows = {(row["mark"], f"{row.get('color') or ''}{row['name']}", row.get("specification") or "", str(row["quantity"]), row["unit"], row.get("zone") or ""): None
            for step in steps if step.tool == "find_stock" and "error" not in step.result for row in step.result["data"].get("rows", []) if "mark" in row}
    missing = {}
    for word, name, specification, quantity, unit, zone in rows:
        said = [line for line in lines if re.search(rf"(?<![\d.]){re.escape(quantity)}(?:{unit}|\|)", line)]
        if said and not any(word in line for line in said):
            missing.setdefault(word, []).append(f"{name}{f' {specification}' if specification else ''}，{quantity} {unit}{f'（{zone}）' if zone else ''}")
    return "".join(f"\n\n{word}：{'；'.join(items)}。" for word, items in missing.items())
