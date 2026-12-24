"""把上传的文件变成一行行文字，存成每张表一个 jsonl，供 ``read_file`` 按行读。

由后台程序另起一个进程来跑（``python extract.py 源文件 输出目录``），自己限内存、限时间：
文件再大、再怪，也只倒这个进程，不会拖垮正在回答别人的后台程序。所以这里不能依赖 Django。
"""
import csv
import io
import json
import resource
import sys
import zipfile
from datetime import date, datetime, time
from pathlib import Path
from xml.etree import ElementTree

MEMORY = 220 * 1024 * 1024
CPU_SECONDS = 40
MAX_UNPACKED = 300 * 1024 * 1024  # 压缩包解开后的总大小：防止几十 KB 解出几个 GB
MAX_SHEETS, MAX_ROWS, MAX_SCANNED, MAX_COLUMNS, CELL_CHARS = 50, 50_000, 200_000, 100, 500
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Unreadable(Exception):
    """给员工看的原因。"""


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(round(value, 6))
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d") if value.time() == time(0) else value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return " ".join(str(value).split())[:CELL_CHARS]


def write_sheet(folder: Path, index: int, name: str, rows, *, hidden: bool = False) -> dict:
    """``rows`` 逐行给值；空行跳过但行号照 Excel 的算，说“第 12 行”时对得上。"""
    kept, width, cut = 0, 0, False
    with (folder / f"{index}.jsonl").open("w", encoding="utf-8") as out:
        for number, row in enumerate(rows, 1):
            if kept >= MAX_ROWS or number > MAX_SCANNED:
                cut = True
                break
            cells = [cell_text(value) for value in row[:MAX_COLUMNS]]
            while cells and not cells[-1]:
                cells.pop()
            if not cells:
                continue
            width, kept = max(width, len(cells)), kept + 1
            out.write(json.dumps([number, *cells], ensure_ascii=False) + "\n")
    return {"name": name, "rows": kept, "columns": width, **({"hidden": True} if hidden else {}), **({"cut": True} if cut else {})}


def _check_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as package:
            if any(item.flag_bits & 1 for item in package.infolist()):
                raise Unreadable("文件有密码，读不了。请去掉密码再上传。")
            if sum(item.file_size for item in package.infolist()) > MAX_UNPACKED:
                raise Unreadable("文件展开后太大，读不了。请删掉不需要的表和图片再上传。")
    except zipfile.BadZipFile:
        raise Unreadable("文件打不开，可能已损坏，或有密码。") from None


def read_xlsx(path: Path, folder: Path) -> list[dict]:
    from openpyxl import load_workbook

    _check_zip(path)
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    sheets = []
    for sheet in book.worksheets[:MAX_SHEETS]:
        sheet.reset_dimensions()  # 有的文件写错了范围，照它读会漏行
        sheets.append(write_sheet(folder, len(sheets), sheet.title, sheet.iter_rows(values_only=True), hidden=sheet.sheet_state != "visible"))
    return sheets


def read_xls(path: Path, folder: Path) -> list[dict]:
    import xlrd

    def values(sheet):
        for index in range(sheet.nrows):
            yield [xlrd.xldate_as_datetime(cell.value, book.datemode) if cell.ctype == xlrd.XL_CELL_DATE and cell.value >= 1
                   else bool(cell.value) if cell.ctype == xlrd.XL_CELL_BOOLEAN else None if cell.ctype == xlrd.XL_CELL_ERROR else cell.value
                   for cell in sheet.row(index)[:MAX_COLUMNS]]

    try:
        book = xlrd.open_workbook(str(path), on_demand=True, ragged_rows=True, logfile=io.StringIO())
    except xlrd.XLRDError as exc:
        raise Unreadable("文件有密码，读不了。请去掉密码再上传。" if "ncrypt" in str(exc) else "文件打不开，可能已损坏。") from None
    sheets = []
    for index in range(min(book.nsheets, MAX_SHEETS)):
        sheet = book.sheet_by_index(index)
        sheets.append(write_sheet(folder, index, sheet.name, values(sheet), hidden=bool(sheet.visibility)))
        book.unload_sheet(index)
    return sheets


def _text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030") if not data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-16",):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise Unreadable("文字编码认不出来。请另存为 UTF-8 或 Excel 再上传。")


def read_csv(path: Path, folder: Path) -> list[dict]:
    text = _text(path)
    first = text[:20_000].splitlines()[:5]
    delimiter = max(",\t;", key=lambda mark: sum(line.count(mark) for line in first))
    csv.field_size_limit(1_000_000)
    return [write_sheet(folder, 0, "表格", csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))]


def read_text(path: Path, folder: Path) -> list[dict]:
    lines = []
    for line in _text(path).splitlines():
        lines += [[line[start:start + CELL_CHARS]] for start in range(0, len(line), CELL_CHARS)] or [[]]
    return [write_sheet(folder, 0, "正文", lines)]


def read_docx(path: Path, folder: Path) -> list[dict]:
    _check_zip(path)

    def words(node) -> str:
        return "".join(part.text or "" if part.tag == _WORD + "t" else " " for part in node.iter() if part.tag in {_WORD + "t", _WORD + "tab", _WORD + "br"})

    def lines(body):
        for node in body:
            if node.tag == _WORD + "tbl":
                for row in node.iter(_WORD + "tr"):
                    yield [words(cell) for cell in row.findall(_WORD + "tc")]
            elif node.tag == _WORD + "p":
                text = words(node)
                yield from ([text[start:start + CELL_CHARS]] for start in range(0, len(text), CELL_CHARS) or [0])

    with zipfile.ZipFile(path) as package:
        try:
            body = ElementTree.parse(package.open("word/document.xml")).getroot().find(_WORD + "body")
        except (KeyError, ElementTree.ParseError):
            body = None
    if body is None:
        raise Unreadable("这个 Word 文件打不开，请另存为 .docx 再上传。")
    return [write_sheet(folder, 0, "正文", lines(body))]


READERS = {".xlsx": read_xlsx, ".xlsm": read_xlsx, ".xls": read_xls, ".csv": read_csv, ".txt": read_text, ".docx": read_docx}


def main(source: str, output: str) -> dict:
    path, folder = Path(source), Path(output)
    try:
        sheets = READERS[path.suffix.lower()](path, folder)
        return {"sheets": sheets} if any(sheet["rows"] for sheet in sheets) else {"error": "文件里没有读到文字。"}
    except Unreadable as exc:
        return {"error": str(exc)}
    except MemoryError:
        return {"error": "文件内容太多，读不了。请只留要问的那张表再上传。"}
    except Exception as exc:  # noqa: BLE001 - 各种损坏的文件会报各种错，都要给出说法
        return {"error": "文件打不开，可能已损坏。请用 Excel 或 Word 另存一份再上传。", "detail": type(exc).__name__}


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    json.dump(main(sys.argv[1], sys.argv[2]), sys.stdout, ensure_ascii=False)
