"""直接读 xlsx 里的文字。在线表格导出的文件样式常不规范，openpyxl 打不开，这里只取单元格内容和图片。"""
import posixpath
import re
import zipfile
from xml.etree import ElementTree

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"


def _text(node):
    return "".join(part.text or "" for part in node.iter(f"{MAIN}t"))


def read_rows(path):
    """第一张表：[(行号, {列字母: 文字})]，空行不要。"""
    with zipfile.ZipFile(path) as book:
        names = book.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [_text(item) for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml")).findall(f"{MAIN}si")]
        sheet = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))[0]
        rows = []
        for row in ElementTree.fromstring(book.read(sheet)).iter(f"{MAIN}row"):
            cells = {}
            for cell in row.findall(f"{MAIN}c"):
                value = cell.find(f"{MAIN}v")
                if cell.get("t") == "s" and value is not None:
                    text = shared[int(value.text)]
                elif cell.get("t") == "inlineStr":
                    text = _text(cell)
                else:
                    text = value.text if value is not None else ""
                if text and text.strip():
                    cells[re.sub(r"\d", "", cell.get("r"))] = text.strip()
            if cells:
                rows.append((int(row.get("r")), cells))
        return rows


def read_pictures(path):
    """贴在格子上的图片：[(行号, 图片内容)]。"""
    found = []
    with zipfile.ZipFile(path) as book:
        names = set(book.namelist())
        for name in sorted(names):
            match = re.fullmatch(r"xl/drawings/(drawing\d+\.xml)", name)
            relations = match and f"xl/drawings/_rels/{match[1]}.rels"
            if not match or relations not in names:
                continue
            targets = {row.get("Id"): row.get("Target") for row in ElementTree.fromstring(book.read(relations))}
            for anchor in ElementTree.fromstring(book.read(name)):
                start, blip = anchor.find(f"{DRAW}from/{DRAW}row"), next(anchor.iter(BLIP), None)
                if start is None or blip is None:
                    continue
                target = posixpath.normpath(posixpath.join("/xl/drawings", targets.get(blip.get(EMBED)) or "")).lstrip("/")
                if target in names:
                    found.append((int(start.text) + 1, book.read(target)))
    return found
