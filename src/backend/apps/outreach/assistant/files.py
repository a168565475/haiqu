"""业务助手的上传文件：Word / Excel / 文本在这里转成文字放进「资料」框；PDF 和图片（聊天截图）原样存下，提问时直接交给模型读。

只用现有依赖（openpyxl、xlrd、标准库）。文件只用于这次提问，不进知识库。
"""
import csv
import io
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT = 12000  # 和资料框上限（service.ATTACHMENT_CHARS）一致
TEXT_TYPES = {"txt", "md", "csv"}
SHEET_TYPES = {"xlsx", "xls"}
IMAGE_TYPES = {"png", "jpg", "jpeg", "webp"}
SUPPORTED = TEXT_TYPES | SHEET_TYPES | IMAGE_TYPES | {"docx", "pdf"}
MIME_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class FileReadError(Exception):
    pass


@dataclass
class ReadResult:
    text: str
    truncated: bool


def suffix(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _clip(text: str) -> ReadResult:
    text = text.strip()
    return ReadResult(text[:MAX_TEXT], len(text) > MAX_TEXT)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _check_zip(data: bytes) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise FileReadError("文件损坏或不是这个格式。") from None
    infos = archive.infolist()
    if len(infos) > 3000 or sum(i.file_size for i in infos) > 80 * 1024 * 1024:
        raise FileReadError("文件解压后太大，请拆开再传。")
    return archive


def _docx(data: bytes) -> str:
    archive = _check_zip(data)
    try:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (KeyError, ElementTree.ParseError):
        raise FileReadError("读不出 Word 正文（文件损坏或加密）。") from None
    lines = []
    body = root.find(f"{W}body")
    for block in (body if body is not None else []):
        if block.tag == f"{W}p":
            lines.append(_paragraph(block))
        elif block.tag == f"{W}tbl":
            for row in block.iter(f"{W}tr"):
                cells = [" ".join(_paragraph(p) for p in cell.iter(f"{W}p")).strip() for cell in row.iter(f"{W}tc")]
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _paragraph(p) -> str:
    parts = []
    for node in p.iter():
        if node.tag == f"{W}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{W}tab":
            parts.append("\t")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def _rows_to_text(name: str, rows) -> list[str]:
    lines = [f"## {name}"]
    for row in rows:
        values = ["" if v is None else str(v).strip() for v in row]
        while values and not values[-1]:
            values.pop()
        if any(values):
            lines.append("\t".join(values))
        if sum(len(line) for line in lines) > MAX_TEXT:
            break
    return lines


def _xlsx(data: bytes) -> str:
    import openpyxl

    _check_zip(data)
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - openpyxl 报错种类很多
        raise FileReadError("读不出这个 Excel（文件损坏或加密）。") from None
    lines = []
    try:
        for sheet in book.worksheets:
            lines += _rows_to_text(sheet.title, sheet.iter_rows(values_only=True))
    finally:
        book.close()
    return "\n".join(lines)


def _xls(data: bytes) -> str:
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
    except Exception:  # noqa: BLE001
        raise FileReadError("读不出这个 Excel（文件损坏或加密）。") from None
    lines = []
    for sheet in book.sheets():
        lines += _rows_to_text(sheet.name, (sheet.row_values(i) for i in range(sheet.nrows)))
    return "\n".join(lines)


def _csv(data: bytes) -> str:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        return text
    return "\n".join("\t".join(row) for row in csv.reader(io.StringIO(text), dialect))


def read_text(filename: str, data: bytes) -> ReadResult:
    """把 Word / Excel / 文本转成文字（PDF 和图片不走这里）。"""
    kind = suffix(filename)
    if kind not in SUPPORTED or kind == "pdf" or kind in IMAGE_TYPES:
        raise FileReadError("支持 PDF、图片（PNG / JPG / WEBP）、Word（.docx）、Excel（.xlsx / .xls）、TXT、MD、CSV。")
    if len(data) > MAX_BYTES:
        raise FileReadError("文件不能超过 10 MB。")
    if kind == "docx":
        text = _docx(data)
    elif kind == "xlsx":
        text = _xlsx(data)
    elif kind == "xls":
        text = _xls(data)
    elif kind == "csv":
        text = _csv(data)
    else:
        text = _decode(data)
    if not text.strip():
        raise FileReadError("文件里没有读到文字。")
    return _clip(text)


def check_pdf(data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise FileReadError("文件不能超过 10 MB。")
    if not data.startswith(b"%PDF-"):
        raise FileReadError("这不是 PDF 文件。")
    if b"/Encrypt" in data[-4096:] or b"/Encrypt" in data[:4096]:
        raise FileReadError("PDF 加了密码，读不了。")


def mime_type(filename: str) -> str:
    return MIME_TYPES.get(suffix(filename), "application/octet-stream")


def check_image(filename: str, data: bytes) -> None:
    """聊天截图等图片：看文件头确认真是这种图片。"""
    if len(data) > MAX_BYTES:
        raise FileReadError("文件不能超过 10 MB。")
    kind = suffix(filename)
    looks = {"png": data.startswith(b"\x89PNG\r\n\x1a\n"), "jpg": data.startswith(b"\xff\xd8\xff"),
             "jpeg": data.startswith(b"\xff\xd8\xff"), "webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP"}
    if not looks.get(kind):
        raise FileReadError("这不是图片文件，或者内容和扩展名对不上。")


def check_upload(filename: str, data: bytes) -> str:
    """要原样交给模型的文件（PDF / 图片）：检查后返回种类 pdf / image。"""
    if suffix(filename) == "pdf":
        check_pdf(data)
        return "pdf"
    check_image(filename, data)
    return "image"
