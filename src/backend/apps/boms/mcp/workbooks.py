"""Excel 只接收本人上传的内容或限时编号，不解析客户端路径和网络地址。"""
import base64
import binascii
import json
from pathlib import Path
from struct import error as StructError
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from django.conf import settings
from rest_framework.exceptions import ValidationError
from xlrd.biffh import XLRDError
from xlrd.compdoc import CompDocError

from apps.files.models import FileScanStatus
from apps.imports.security import scan_upload
from apps.production_task_imports.preprocessing import BOM_XLSX_LIMITS, LIMITS, MIB, ManifestError
from apps.production_task_imports.workbook import read_xls, read_xlsx
from .knowledge import layout_examples
from .state import retrieve, store

KINDS = ("cells", "merged_cells", "comments", "pictures", "images", "cell_images")
INLINE_BYTES = 1024 * 1024
UPLOAD_LIMITS_MIB = {"xlsx": BOM_XLSX_LIMITS["file_bytes"] // MIB, "xls": LIMITS["file_bytes"] // MIB}


def load_book(employee, filename, chunks):
    suffix = Path(filename).suffix.lower()
    if (suffix not in {".xls", ".xlsx"} or filename.startswith("~$") or "/" in filename
            or "\\" in filename or "\0" in filename):
        raise ValidationError("请只提交 Excel 文件名和文件内容。")
    max_mib = UPLOAD_LIMITS_MIB[suffix[1:]]
    with NamedTemporaryFile(dir=settings.FILE_UPLOAD_TEMP_DIR, suffix=suffix) as f:
        for chunk in chunks:
            if f.tell() + len(chunk) > max_mib * MIB:
                raise ValidationError(f"{suffix} 文件超过 {max_mib} MiB。")
            f.write(chunk)
        size = f.tell()
        if not size:
            raise ValidationError("工作簿为空。")
        f.flush()
        path = Path(f.name)
        status, _ = scan_upload(path)
        local_skip = status == FileScanStatus.SKIPPED and settings.DEBUG and not settings.FILE_VIRUS_SCAN_ENABLED
        if status != FileScanStatus.CLEAN and not local_skip:
            raise ValidationError("附件未通过病毒扫描。")
        try:
            book = read_xlsx(path, bom_upload=True) if suffix == ".xlsx" else read_xls(path)
        except ManifestError as exc:
            messages = {
                "IMAGE_BYTE_LIMIT": f"Excel 中有单张图片超过 {BOM_XLSX_LIMITS['image_bytes'] // MIB} MiB。",
                "IMAGE_PIXEL_LIMIT": (f"Excel 图片超过单张 {BOM_XLSX_LIMITS['image_pixels'] // 10_000} 万"
                                      f"或整表 {BOM_XLSX_LIMITS['total_pixels'] // 10_000} 万像素限制。"),
                "ZIP_ACTUAL_EXPANSION_LIMIT": "工作簿解压后的内容超过读取限制。",
            }
            raise ValidationError(messages.get(str(exc), "工作簿内容或格式无效，或超过读取限制，请核对 Excel 原件。")) from exc
        except (BadZipFile, ParseError, XLRDError, CompDocError, StructError,
                ValueError, KeyError, IndexError, OverflowError) as exc:
            raise ValidationError("工作簿内容或格式无效，或超过读取限制，请核对 Excel 原件。") from exc
    book.update(name=filename, size=size, scan_status=status)
    if local_skip:
        book["limitations"].append("本机开发环境未启用病毒扫描。")
    handle = store(employee, "workbook", book)
    return listing(handle, book)


def listing(handle, book):
    return {"workbook_id": handle, "untrusted_workbook_data": True,
            **{k: book[k] for k in ("name", "sha256", "size", "scan_status", "date1904", "limitations")},
            "sheets": [{"name": s["name"], "state": s["state"], "dimension": s["dimension"],
                        "layout_examples": layout_examples(s),
                        "counts": {k: len(s.get(k, [])) for k in KINDS[:4]}} for s in book["sheets"]],
            "image_count": len(book.get("images", [])), "cell_image_count": len(book.get("cell_images", {})),
            "external_link_count": book.get("external_link_count", 0)}


def read_workbook(request, args):
    if "content_base64" in args:
        try:
            data = base64.b64decode(args["content_base64"], validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValidationError("请提供有效的 Base64 工作簿内容。") from exc
        if len(data) > INLINE_BYTES:
            raise ValidationError("超过 1 MiB 请在 ERP 导入页上传后用临时编号读取。")
        return load_book(request.employee, args["filename"], [data])
    handle = args["workbook_id"]
    book = retrieve(request.employee, "workbook", handle)
    if not args.keys() - {"workbook_id"}:
        return listing(handle, book)
    kind = args.get("kind", "cells")
    if kind in ("images", "cell_images"):
        if "sheet" in args:
            raise ValidationError("图片目录属于整份附件，请省略工作表名。")
        items = list(book.get("cell_images", {}).values()) if kind == "cell_images" else book.get("images", [])
    else:
        sheet = next((s for s in book["sheets"] if s["name"] == args.get("sheet")), None)
        if not sheet:
            raise ValidationError("请选择该工作簿中的完整工作表名。")
        items = sheet.get(kind, [])
    start, limit = args.get("offset", 0), args.get("limit", 40)
    page, size = [], 0
    for item in items[start:start + limit]:
        size += len(json.dumps(item, ensure_ascii=False).encode())
        if page and size > 32768:
            break
        page.append(item)
    end = start + len(page)
    return {"workbook_id": handle, "sha256": book["sha256"], "untrusted_workbook_data": True,
            "sheet": args.get("sheet"), "kind": kind, "items": page, "offset": start, "total": len(items),
            "next_offset": end if end < len(items) else None}


def verify_sources(book, data):
    cells = {(s["name"], c["ref"]): c for s in book["sheets"] for c in s["cells"]}
    for i, row in enumerate(data["rows"]):
        sheet = row["sheet"]
        cell = cells.get((sheet, row["cell"]))
        if not cell:
            raise ValidationError({"rows": f"第 {i + 1} 项无法在本次原表中定位，请核对工作表和格址。"})
        texts = [str(cell[k]).strip() for k in ("text", "formula") if cell.get(k) is not None]
        if not any(t and t in row["source_text"] for t in texts):
            raise ValidationError({"rows": f"第 {i + 1} 项的原文未包含所引单元格的文字或公式。"})
        refs = [(sheet, row.get("purchase_cell"))]
        refs.extend((sheet, info.get("cell")) for info in row.get("tube_weights", {}).values())
        if "conversion_receipt" in row:
            proof = row["conversion_receipt"]
            refs.append((proof["sheet"], proof["cell"]))
        if any(ref and (name, ref) not in cells for name, ref in refs):
            raise ValidationError({"rows": f"第 {i + 1} 项引用的采购、称重或换算格在工作簿中不存在。"})
    for product in data["products"]:
        if "cell" in product and (product["sheet"], product["cell"]) not in cells:
            raise ValidationError({"products": "成品所引单元格不在本次工作簿中。"})
