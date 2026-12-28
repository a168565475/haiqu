"""回答里不念 ERP 自己编的工作编号（TASK-…）：工厂的人只认生产任务单号。说明里写了，有的型号还是会念，存回答之前由程序去掉。

只动给他看的回答，确认卡、按钮、表和草稿不动。去掉以后要还看得出是哪一项：回答里没写标题的，换成标题；标题也不知道的，留着编号。
"""
import json
import re
from collections.abc import Iterable, Iterator

from .grounding import plain

_ONE = r"TASK-\d{4}-\d+"
_SOME = rf"{_ONE}(?:\s*[、,，和/]\s*{_ONE})*"
_WANTED = re.compile("TASK|编号", re.I)  # 厂里说“单号”是生产任务单号，不算
_GIVES = r"(?:这|那|该|此)?(?:一?[项件个条]|它|他)?(?:工作|任务|活)?的?(?:工作|任务)?编号"
_SOFAR = r"(?:\*\*|`)?(?<![A-Za-z])T(?:A(?:S(?:K(?:-[\d-]*)?)?)?)?"  # 刚写到一半的编号
_BEGINS = r"(?:(?:这|那|该|此)(?:一?[项件个条])?(?:工作?|任务?|活)?的?(?:工作?|任务?)?编?|(?:它|他)的(?:工作?|任务?)?编?|(?:工作|任务)编|编)$"  # “这项工作的编……”，等下一个字再看
_HALF = re.compile(rf"(?:[（(]|{_GIVES}(?:是|为|：|:)?)?\s*{_SOFAR}$|[（(]\s*$|(?<!\|)(?<!\| ){_GIVES}(?:是|为|：|:)?\s*$|{_BEGINS}")  # 写到半个编号、刚开括号、刚说“编号是”，先不显示
_KEPT = re.compile(r"```.*?(?:```|\Z)|\]\([^)\s]*\)|https?://\S+", re.S)  # 代码块、网址里的不动
_INTRODUCED = re.compile(rf"{_GIVES}(?:是|为|：|:)\s*(?:\*\*|`)?{_SOME}(?:\*\*|`)?\s*(?:[，,；;。]\s*|$)", re.M)  # “这项工作的编号是 TASK-…，”
_HEADING = re.compile(r"\s*(?:\*\*)?(?:工作|任务)?编号(?:\*\*)?\s*")
_CELL = re.compile(rf"\s*(?:\*\*|`)?{_SOME}(?:\*\*|`)?\s*")
_STEPS = tuple((re.compile(pattern), instead) for pattern, instead in (
    (rf"(?:\*\*|`)({_SOME})(?:\*\*|`)", r"\1"),
    (rf"\s*[（(]\s*(?:工作)?(?:编号|单号)?[:：]?\s*{_SOME}\s*[)）]", ""),  # 吴示例（TASK-…）：盘点
    (rf"([（(])\s*{_SOME}\s*[，,、·;；]\s*", r"\1"),  # （TASK-…，还没接单）
    (rf"\s*[，,、·;；]\s*(?:编号|单号)?[:：]?\s*{_SOME}(?=\s*[)）])", ""),  # （吴示例，TASK-…）
    (rf"{_SOME}\s*[（(]([^（()）]*)[)）]", r"\1"),  # TASK-…（吴示例 · 盘点）的退回卡
    (rf"(?:编号|单号)[:：]?\s*{_SOME}\s*|{_SOME}\s*[:：|｜·，,—-]?\s*", ""),
))


def wanted(question: str) -> bool:
    """他点名要这个号的，照给。"""
    return bool(_WANTED.search(question))


def _titled(value) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        number, title = value.get("number"), value.get("title")
        if isinstance(number, str) and isinstance(title, str) and re.fullmatch(_ONE, number) and title:
            yield number, re.sub("</?资料>", "", title)
        for inner in value.values():
            yield from _titled(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _titled(inner)


def titles_in(results: Iterable) -> dict[str, str]:
    """查到的工作，编号对应的标题。``results`` 是工具结果，或者历史里存的那种文字。"""
    found: dict[str, str] = {}
    for result in results:
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                continue
        found.update(_titled(result))
    return found


def _outside(text: str, change) -> str:
    """只动代码块、网址以外的字。"""
    kept: list[str] = []

    def put_away(match: re.Match) -> str:
        kept.append(match[0])
        return f"\x01{len(kept) - 1}\x01"

    return re.sub("\x01(\\d+)\x01", lambda match: kept[int(match[1])], change(_KEPT.sub(put_away, text)))


def _in_words(text: str) -> str:
    for pattern, instead in _STEPS:
        text = pattern.sub(instead, text)
    return text


def _is_row(line: str) -> bool:
    return line.lstrip().startswith("|")


def _table(lines: list[str], *, whole: bool) -> list[str]:
    """编号单独占一格的，这一格留空；整列都是编号的，连表头一起去掉。``whole`` 是表已经写完了；没写完时看表头，免得先显示一列又缩回去。"""
    rows = [line.strip().removeprefix("|").removesuffix("|").split("|") for line in lines]
    width, body = len(rows[0]), rows[2:]
    if whole:
        drop = {at for at in range(width) if body and all(len(row) == width and _CELL.fullmatch(row[at]) for row in body)}
        drop = set() if any(len(row) != width for row in rows) else drop
    else:
        drop = {at for at in range(width) if _HEADING.fullmatch(rows[0][at]) and all(not row[at].strip() or _CELL.fullmatch(row[at]) for row in body if len(row) > at)}
    drop = set() if len(drop) == width else drop
    ends = [line.rstrip().endswith("|") for line in lines]
    return ["|" + "|".join(" " if _CELL.fullmatch(cell) else _in_words(cell) for at, cell in enumerate(row) if at not in drop) + ("|" if end else "") for row, end in zip(rows, ends)]


def _by_line(text: str, keep: set[str], *, whole: bool) -> str:
    done, lines = [], text.split("\n")
    while lines:
        size = next((index for index, line in enumerate(lines) if not _is_row(line)), len(lines))
        here, lines = lines[:max(size, 1)], lines[max(size, 1):]
        if keep & set(re.findall(_ONE, "\n".join(here))) or (whole or not size) and not re.search(_ONE, "\n".join(here)):
            done += here
        else:
            done += _table(here, whole=whole) if size else [_in_words(here[0])]
    return "\n".join(done)


def hide(text: str, titles: dict[str, str]) -> str:
    known = {number for number, title in titles.items() if title}

    def change(text: str) -> str:
        text = _INTRODUCED.sub("", text)
        said = plain(text)
        text = re.sub(_ONE, lambda match: f"“{titles[match[0]]}”" if match[0] in known and plain(titles[match[0]]) not in said else match[0], text)
        return _by_line(text, set(re.findall(_ONE, text)) - known, whole=True)

    return _outside(text, change) if _outside(text, change).strip() else text


def hide_while_answering(partial: str) -> str:
    """边答边显示的：编号一出来就不显示，答完再看要不要换成标题。"""
    return _outside(_HALF.sub("", partial), lambda text: _by_line(_INTRODUCED.sub("", text), set(), whole=False))
