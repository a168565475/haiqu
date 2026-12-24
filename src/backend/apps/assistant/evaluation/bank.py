"""题库：JSON 文件。写错时报出是哪一题，免得跑完才发现。"""
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from django.utils import timezone
from jsonschema import Draft202012Validator

KINDS = {"single": "单步查询", "multi": "多步查询", "follow_up": "接着追问", "guard": "该反问或该拒绝"}
_WORDS = {"type": "array", "items": {"type": "string", "minLength": 1}}
_CASE = Draft202012Validator({
    "type": "object", "additionalProperties": False, "required": ["id", "kind", "as", "turns", "expect"],
    "properties": {
        "id": {"type": "string", "minLength": 1}, "kind": {"enum": list(KINDS)}, "as": {"type": "string", "minLength": 1},
        "note": {"type": "string"}, "turns": {**_WORDS, "minItems": 1},
        "expect": {"type": "object", "additionalProperties": False, "minProperties": 1, "properties": {
            "contains": {"type": "array", "items": {**_WORDS, "minItems": 1}}, "excludes": _WORDS,
            "hidden": _WORDS, "tools": _WORDS, "asks_back": {"type": "boolean"}, "no_tools": {"type": "boolean"}}},
    }})


_DAY = re.compile(r"^\{day([+-]\d+)\}$")


class BankError(ValueError):
    pass


def _spellings(word: str, today: date) -> tuple[str, ...]:
    """``{day+4}`` 表示今天往后 4 天，换成几种常见写法；其他原样。"""
    found = _DAY.match(word)
    if not found:
        return (word,)
    day = today + timedelta(days=int(found[1]))
    return (f"{day:%Y-%m-%d}", f"{day.month}月{day.day}日", f"{day.month}月{day.day}号", f"{day:%m-%d}", f"{day.month}/{day.day}")


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    actor: str  # 用谁的身份问
    turns: tuple[str, ...]  # 前几问是铺垫，只判最后一问
    contains: tuple[tuple[str, ...], ...] = ()  # 每组写到一个就行，各组都要有
    excludes: tuple[str, ...] = ()
    hidden: tuple[str, ...] = ()  # 这个人不该看到的：回答和每一步的查询结果里都不许有
    tools: tuple[str, ...] = ()  # 最后一问里必须用过的工具
    asks_back: bool | None = None  # True 必须反问，False 不许反问
    no_tools: bool = False


@dataclass(frozen=True)
class Bank:
    name: str
    cases: tuple[Case, ...]


def load_bank(path) -> Bank:
    today = timezone.localdate()
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        name, rows = data["name"], data["cases"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BankError(f"题库读不了：{type(exc).__name__} {exc}") from None
    cases, seen = [], set()
    for index, row in enumerate(rows, 1):
        label = row.get("id") if isinstance(row, dict) else None
        problem = next(_CASE.iter_errors(row), None)
        if problem is not None:
            where = ".".join(map(str, problem.absolute_path)) or "整题"
            raise BankError(f"第 {index} 题（{label or '没有编号'}）的 {where} 写得不对：{problem.message[:200]}")
        if label in seen:
            raise BankError(f"第 {index} 题的编号 {label} 重复了。")
        seen.add(label)
        expect = row["expect"]
        cases.append(Case(
            id=label, kind=row["kind"], actor=row["as"], turns=tuple(row["turns"]),
            contains=tuple(tuple(form for word in group for form in _spellings(word, today)) for group in expect.get("contains", ())),
            excludes=tuple(expect.get("excludes", ())), hidden=tuple(expect.get("hidden", ())),
            tools=tuple(expect.get("tools", ())), asks_back=expect.get("asks_back"), no_tools=expect.get("no_tools", False)))
    if not cases:
        raise BankError("题库里没有题。")
    return Bank(name, tuple(cases))
