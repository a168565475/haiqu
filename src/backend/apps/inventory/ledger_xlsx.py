"""只读 XLSX 台账。忽略样式，日期序号、错误文本都留给业务列处理。"""

import posixpath
import re
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class LedgerXlsxError(ValueError):
    pass


def _text(node):
    # 只取正文和富文本片段，不把拼音标注 rPh 混进物料名称。
    return (node.findtext(f"{MAIN}t") or "") + "".join(
        part.text or "" for part in node.iterfind(f"{MAIN}r/{MAIN}t")
    )


def _elements(stream, tag):
    for _, element in ET.iterparse(stream):
        if element.tag == MAIN + tag:
            yield element
            element.clear()


def _column(reference, row_number):
    match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]*)", reference)
    if not match or int(match[2]) != row_number:
        raise LedgerXlsxError(f"单元格坐标有误：{reference}。")
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - 64
    return column


def _value(cell, shared):
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        inline = cell.find(f"{MAIN}is")
        return _text(inline) if inline is not None else None
    value = cell.findtext(f"{MAIN}v")
    if not value:
        return None
    if kind == "s":
        index = int(value)
        if index < 0:
            raise ValueError("无效的共享字符串序号")
        return shared[index]
    if kind == "n":
        return float(value) if any(c in value for c in ".eE") else int(value)
    if kind == "b":
        return value == "1"
    return value


class LedgerWorkbook:
    """从参与指纹校验的同一份 bytes 读取指定工作表，不处理其余工作表。"""

    def __init__(self, content):
        self.content = content

    def __enter__(self):
        try:
            self.archive = ZipFile(BytesIO(self.content))
            rels = ET.fromstring(self.archive.read("xl/_rels/workbook.xml.rels"))
            targets = {
                rel.attrib["Id"]: posixpath.normpath(posixpath.join("/xl", rel.attrib["Target"])).lstrip("/")
                for rel in rels if rel.get("TargetMode") != "External"
            }
            book = ET.fromstring(self.archive.read("xl/workbook.xml"))
            self.sheets = {
                sheet.attrib["name"]: targets[sheet.attrib[REL_ID]]
                for sheet in book.iter(f"{MAIN}sheet")
            }
            self.shared = []
            if "xl/sharedStrings.xml" in self.archive.namelist():
                with self.archive.open("xl/sharedStrings.xml") as stream:
                    self.shared = [_text(item) for item in _elements(stream, "si")]
        except (BadZipFile, ET.ParseError, KeyError) as exc:
            if hasattr(self, "archive"):
                self.archive.close()
            raise LedgerXlsxError("XLSX 工作簿结构有误，请核对原文件。") from exc
        return self

    def __exit__(self, *args):
        self.archive.close()

    def _cells(self, row, number, title, reject_formulas):
        cells = []
        previous = 0
        for cell in row.iterfind(f"{MAIN}c"):
            ref = cell.get("r")
            column = _column(ref, number) if ref else previous + 1
            if not previous < column <= 16384:
                raise LedgerXlsxError(f"「{title}」第 {number} 行列号重复、乱序或越界。")
            previous = column
            if cell.find(f"{MAIN}f") is not None:
                if reject_formulas:
                    raise LedgerXlsxError(f"「{title}」{ref} 请填写数值，不要使用公式。")
                if not cell.findtext(f"{MAIN}v") and cell.get("t") != "str":
                    raise LedgerXlsxError(f"「{title}」{ref} 公式缺少缓存结果。")
            value = _value(cell, self.shared)
            if value is not None:
                cells.extend([None] * (column - len(cells) - 1))
                cells.append(value)
        return cells

    def rows(self, title, *, reject_formulas=False):
        """逐行返回 (原表行号, 到最后有值列的列表)，不补整行缺失的行。"""
        if title not in self.sheets:
            raise LedgerXlsxError(f"找不到工作表「{title}」。")
        number = 0
        try:
            with self.archive.open(self.sheets[title]) as stream:
                for row in _elements(stream, "row"):
                    current = int(row.get("r", number + 1))
                    if current <= number:
                        raise LedgerXlsxError(f"「{title}」第 {current} 行行号重复或顺序有误。")
                    number = current
                    yield number, self._cells(row, number, title, reject_formulas)
        except LedgerXlsxError:
            raise
        except (BadZipFile, ET.ParseError, KeyError, ValueError, IndexError) as exc:
            raise LedgerXlsxError(f"「{title}」第 {number} 行附近数据有误，请核对原文件。") from exc
