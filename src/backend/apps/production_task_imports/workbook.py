"""BOM 导入工具读取 Excel 原表及格址。由调用方验证附件归属并扫描。"""
import hashlib
import json


def read_xls(path):
    import xlrd

    data = path.read_bytes()
    if not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("XLS 文件签名无效。")
    digest = hashlib.sha256(data).hexdigest()
    sheets, cell_count = [], 0
    workbook = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True, formatting_info=True)
    try:
        if workbook.nsheets > 50:
            raise ValueError("XLS 超过 50 张工作表。")
        for index in range(workbook.nsheets):
            sheet = workbook.sheet_by_index(index)
            cells = []
            for row in range(sheet.nrows):
                for column, cell in enumerate(sheet.row(row)):
                    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        continue
                    cell_count += 1
                    if cell_count > 100000:
                        raise ValueError("XLS 非空单元格超过 100000。")
                    ref = xlrd.cellname(row, column)
                    identity = json.dumps([digest, sheet.name, ref], ensure_ascii=False, separators=(",", ":"))
                    cells.append({"ref": ref, "type": cell.ctype, "text": cell.value,
                                  "source_id": "src_" + hashlib.sha256(identity.encode()).hexdigest()})
            sheets.append({"name": sheet.name, "state": ("visible", "hidden", "veryHidden")[sheet.visibility],
                           "merged_cells": [f"{xlrd.cellname(r1, c1)}:{xlrd.cellname(r2-1, c2-1)}"
                                            for r1, r2, c1, c2 in sheet.merged_cells],
                           "dimension": f"A1:{xlrd.cellname(sheet.nrows-1, sheet.ncols-1)}"
                           if sheet.nrows and sheet.ncols else None, "cells": cells})
            workbook.unload_sheet(index)
        date1904 = bool(workbook.datemode)
    finally:
        workbook.release_resources()
    return {"sha256": digest, "date1904": date1904, "sheets": sheets,
            "limitations": ["XLS 单元格值可能为公式缓存。未读取原公式、图片和批注。"]}


def read_xlsx(path, *, bom_upload=False):
    from apps.production_task_imports.preprocessing import build_manifest

    manifest, _, _ = build_manifest(path, bom_upload=bom_upload)
    return {"sha256": manifest["source_sha256"], "date1904": manifest["date1904"],
            "sheets": manifest["sheets"], "images": manifest["images"],
            "cell_images": manifest["cell_images"], "external_link_count": len(manifest["external_relationships"]),
            "limitations": ["公式未重新计算；图片仅提供位置与标识，未识别图中内容。"]}
