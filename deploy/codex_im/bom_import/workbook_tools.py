"""Prepare an owner job's immutable workbook evidence in the ERP backend runtime."""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys


MAX_BYTES = 25 * 1024 * 1024
GROUPS = {
    "bom_create": "BomCreateInputSerializer", "bom_edit": "BomUpdateInputSerializer",
    "bom_section": "BomSectionWriteSerializer", "bom_line": "BomLineWriteSerializer",
    "task": "ProductionTaskWriteSerializer", "task_product": "ProductionTaskProductInputSerializer",
    "delivery_batch": "ProductionDeliveryBatchInputSerializer",
}


def erp_fields():
    from rest_framework.serializers import ChoiceField
    from apps.boms.api import serializers as bom
    from apps.production_tasks.api import serializers as tasks

    groups = {}
    for group, class_name in GROUPS.items():
        module = bom if group.startswith("bom") else tasks
        fields = {}
        for key, field in getattr(module, class_name)().fields.items():
            if field.read_only:
                continue
            entry = {"type": type(field).__name__, "required": field.required, "allow_null": field.allow_null}
            for attr in ("allow_blank", "max_length", "decimal_places", "max_digits", "min_value", "max_value"):
                value = getattr(field, attr, None)
                if value is not None:
                    entry[attr] = value if isinstance(value, (bool, int, str)) else str(value)
            if isinstance(field, ChoiceField):
                entry["choices"] = {str(k): str(v) for k, v in field.choices.items()}
            if field.help_text:
                entry["help_text"] = str(field.help_text)
            fields[key] = entry
        cls = getattr(module, class_name)
        lines, first_line = inspect.getsourcelines(cls)
        groups[group] = {"serializer": module.__name__ + "." + class_name, "fields": fields,
                         "source_lines": lines, "first_line": first_line}
        if group == "bom_section":
            groups[group]["fixed_sections"] = [{"title": title, "section_type": kind}
                                               for title, kind in bom.FIXED_BOM_SECTIONS]
    return groups


def read_xls(path):
    import xlrd

    data = path.read_bytes()
    if not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ValueError("XLS 文件签名无效。")
    digest = hashlib.sha256(data).hexdigest()
    sheets, cell_count = [], 0
    workbook = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True)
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
                           "dimension": f"A1:{xlrd.cellname(sheet.nrows-1, sheet.ncols-1)}"
                           if sheet.nrows and sheet.ncols else None, "cells": cells})
            workbook.unload_sheet(index)
        date1904 = bool(workbook.datemode)
    finally:
        workbook.release_resources()
    return {"sha256": digest, "date1904": date1904, "sheets": sheets,
            "limitations": ["XLS 单元格值可能为公式缓存。未读取原公式、合并区域、图片和批注。"]}


def read_xlsx(path):
    from apps.production_task_imports.preprocessing import build_manifest

    manifest, _, _ = build_manifest(path)
    return {"sha256": manifest["source_sha256"], "date1904": manifest["date1904"],
            "sheets": manifest["sheets"], "images": manifest["images"],
            "cell_images": manifest["cell_images"], "external_link_count": len(manifest["external_relationships"]),
            "limitations": ["公式未重新计算；图片仅提供位置与标识，未识别图中内容。"]}


def prepare_job(job_dir: Path, attachment_paths: list[Path], backend_root: Path) -> dict:
    """Caller supplies only the attachments authenticated by the owner ingress for this job."""
    root = Path(job_dir).resolve(strict=True)
    if not attachment_paths:
        raise ValueError("本次任务没有 Excel 附件。")
    paths = []
    for attachment in attachment_paths:
        path = (root / attachment).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("附件须位于当前任务目录。")
        if path.name.startswith("~$") or path.suffix.lower() not in {".xls", ".xlsx"}:
            raise ValueError("只接受原始 XLS/XLSX 工作簿。")
        if not 0 < path.stat().st_size <= MAX_BYTES:
            raise ValueError("附件为空或超过 25 MiB。")
        paths.append(path)

    # Trusted release path is supplied by the launcher, never by an MCP argument.
    sys.path.insert(0, str(Path(backend_root).resolve(strict=True)))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from apps.imports.security import scan_upload

    sources = []
    for index, path in enumerate(paths, 1):
        status, _ = scan_upload(path)
        if status != "CLEAN":
            raise ValueError("附件未获得 CLEAN 的病毒扫描结果。")
        source = read_xlsx(path) if path.suffix.lower() == ".xlsx" else read_xls(path)
        source.update(id=f"file_{index}", name=path.name, size=path.stat().st_size, scan_status="CLEAN")
        sources.append(source)
    return {"version": 1, "untrusted_workbook_data": True, "sources": sources, "fields": erp_fields()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--job-dir", required=True, type=Path)
    cli.add_argument("--backend-root", required=True, type=Path)
    cli.add_argument("attachments", nargs="+", type=Path)
    args = cli.parse_args()
    result = prepare_job(args.job_dir, args.attachments, args.backend_root)
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False, separators=(",", ":"),
                                       allow_nan=False).encode("utf-8") + b"\n")
