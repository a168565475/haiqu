"""采购单、外发单和安排的工作：编号是 ERP 自己编的，工厂里只认生产任务单号。

查询结果默认不带这些编号，回答里用生产任务单号加料名、工艺去说；要点开原单，靠程序放在回答下面的按钮。
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass

from .grounding import normalize, plain

MOST = 3  # 按钮最多几个；再多就只给清单页面的入口
_SAID = {"外发单": ("外发", "外协")}  # 回答里没写工艺和厂家，这样说也算说到了


@dataclass(frozen=True)
class Record:
    kind: str
    path: str
    task: str = ""  # 生产任务单号
    what: str = ""  # 料名、工艺；工作是标题
    who: str = ""  # 供应商、加工厂
    day: str = ""  # 约定哪天到
    more: tuple[str, str] | None = None  # 张数多时改放的清单入口：（名字，地址）
    title: str = ""  # 按钮上的字，空着就按类别写


def mentions(text: str, number: str) -> bool:
    """这段话里整个写到了这个单号：HT26001-2 不算写到 HT26001。"""
    return re.search(rf"(?<![A-Z0-9]){re.escape(number.upper())}(?![A-Z0-9]|-\d)", normalize(text).upper()) is not None


def title(kind: str, task: str = "", what: str = "", who: str = "") -> str:
    """按钮上的字，例如“打开 HT90002 坐垫布的采购单”；没挂生产任务单的写供应商。"""
    if kind == "工作":
        return f"打开 {what}"
    if kind == "客户":
        return f"打开客户 {what}"
    return f"打开 {' '.join(filter(None, (task or who, what)))}的{kind}"


def together(names: Iterable[str]) -> str:
    names = list(dict.fromkeys(filter(None, names)))
    return "、".join(names) if len(names) < 3 else f"{names[0]}等 {len(names)} 种料"


def _told(text: str, record: Record) -> bool:
    if record.task and not mentions(text, record.task):
        return False
    now = plain(text)
    if record.kind == "客户":  # “客户”两个字到处都有，要写到了这家的名字才算
        return plain(record.what) in now
    return any(plain(word) in now for word in (record.what, record.who, record.kind, *_SAID.get(record.kind, ())) if plain(word))


def buttons(text: str, records: Iterable[Record]) -> list[dict]:
    """回答里说到的单，各放一个按钮；同一张单上几种料只放一个。"""
    found: dict[str, list[Record]] = {}
    for record in records:
        if _told(text, record):
            found.setdefault(record.path, []).append(record)
    if len(found) > MOST:
        lists = dict.fromkeys(rows[0].more for rows in found.values() if rows[0].more)
        if lists:
            return [_button(*entry) for entry in lists][:MOST]
        found = dict(list(found.items())[:MOST])
    names = {path: rows[0].title or title(rows[0].kind, rows[0].task, together(row.what for row in rows), rows[0].who) for path, rows in found.items()}
    for part in ("who", "day"):  # 名字一样的，写上厂家；还一样，再写约定哪天到
        same = {name for name in names.values() if list(names.values()).count(name) > 1}
        for path, name in names.items():
            extra = getattr(found[path][0], part)
            if name in same and extra:
                names[path] = f"{name}（{extra}{' 到' if part == 'day' else ''}）"
    return [_button(name, path) for path, name in names.items()]


def _button(name: str, path: str) -> dict:
    return {"title": name, "path": path, "now": False}
