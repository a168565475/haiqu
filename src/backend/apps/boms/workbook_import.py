from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from .workbook_components import fabric_merge_ranges
from .workbook_coverage import cell_coverage
from .workbook_sections import canonicalize_import_sections, workbook_catalog_categories


class BomWorkbookError(ValueError):
    pass


def _column_letter(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _value_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    return str(value).strip()


def _decimal_value(value: str) -> Decimal | None:
    normalized = value.replace(",", "").strip()
    if not normalized:
        return None
    try:
        return Decimal(normalized)
    except InvalidOperation:
        return None


class _XlsxGrid:
    def __init__(self, path: Path):
        try:
            self.value_book = load_workbook(path, data_only=True, read_only=False)
            self.formula_book = load_workbook(path, data_only=False, read_only=False)
        except Exception as exc:
            raise BomWorkbookError("XLSX 文件无法打开，请确认文件未损坏且未加密。") from exc
        if not self.value_book.worksheets:
            self.close()
            raise BomWorkbookError("BOM 文件没有工作表。")
        self.sheet_names = [sheet.title for sheet in self.value_book.worksheets]
        self.sheet_count = len(self.sheet_names)
        self.select_sheet(min(1, self.sheet_count - 1))

    def select_sheet(self, index: int):
        self.sheet_index = index
        self.value_sheet = self.value_book.worksheets[index]
        self.formula_sheet = self.formula_book.worksheets[index]
        self.sheet_name = self.value_sheet.title
        # 有些原件仅把格式刷到了 XFD。避免遍历、创建几百万个空格，保留没有缓存的公式。
        cells = self.formula_sheet._cells
        self.max_row = max((r for (r, c), cell in cells.items() if cell.value is not None), default=1)
        self.max_column = max((c for (r, c), cell in cells.items() if cell.value is not None), default=1)
        self.hidden_rows = {i for i, dim in self.value_sheet.row_dimensions.items() if dim.hidden}
        self.merges = [(c.min_row, c.max_row, c.min_col, c.max_col) for c in self.value_sheet.merged_cells.ranges]

    def value(self, row: int, column: int) -> str:
        return _value_text(self.value_sheet.cell(row=row, column=column).value)

    def formula(self, row: int, column: int) -> str:
        value = self.formula_sheet.cell(row=row, column=column).value
        return value if isinstance(value, str) and value.startswith("=") else ""

    def close(self):
        self.value_book.close()
        self.formula_book.close()


class _XlsGrid:
    def __init__(self, path: Path):
        try:
            import xlrd

            self.xlrd = xlrd
            self.book = xlrd.open_workbook(path, on_demand=True, formatting_info=True)
        except ModuleNotFoundError as exc:
            raise BomWorkbookError("服务器缺少 XLS 解析依赖，请联系管理员安装 xlrd。") from exc
        except Exception as exc:
            raise BomWorkbookError("XLS 文件无法打开，请确认文件未损坏且未加密。") from exc
        if not self.book.nsheets:
            self.close()
            raise BomWorkbookError("BOM 文件没有工作表。")
        self.sheet_names = self.book.sheet_names()
        self.sheet_count = len(self.sheet_names)
        self.select_sheet(min(1, self.sheet_count - 1))

    def select_sheet(self, index: int):
        self.sheet_index = index
        self.sheet = self.book.sheet_by_index(index)
        self.sheet_name = self.sheet.name
        self.max_row = self.sheet.nrows
        self.max_column = self.sheet.ncols
        self.hidden_rows = {i + 1 for i, dim in self.sheet.rowinfo_map.items() if dim.hidden}
        self.merges = [(start + 1, end, left + 1, right) for start, end, left, right in self.sheet.merged_cells]

    def value(self, row: int, column: int) -> str:
        if row < 1 or column < 1 or row > self.max_row or column > self.max_column:
            return ""
        cell = self.sheet.cell(row - 1, column - 1)
        if cell.ctype == self.xlrd.XL_CELL_DATE:
            value = self.xlrd.xldate_as_datetime(cell.value, self.book.datemode)
            return value.date().isoformat()
        return _value_text(cell.value)

    def formula(self, row: int, column: int) -> str:
        # xlrd 只提供旧式 XLS 公式的缓存结果；原值仍会保存到 raw_values。
        return ""

    def close(self):
        self.book.release_resources()


def _open_grid(path: Path, original_name: str):
    suffix = Path(original_name).suffix.lower()
    if suffix == ".xlsx":
        return _XlsxGrid(path)
    if suffix == ".xls":
        return _XlsGrid(path)
    raise BomWorkbookError("BOM 文件仅支持 XLS 或 XLSX 格式。")


def _raw_row(grid, row: int) -> tuple[dict[str, str], dict[str, str]]:
    values: dict[str, str] = {}
    formulas: dict[str, str] = {}
    for column in range(1, grid.max_column + 1):
        value = grid.value(row, column)
        formula = grid.formula(row, column)
        letter = _column_letter(column)
        if value:
            values[letter] = value
        if formula:
            formulas[letter] = formula
    return values, formulas


def _merged_value(grid, row, col):
    value = grid.value(row, col)
    if not value:
        for top, bottom, left, right in grid.merges:
            if top <= row <= bottom and left == col:
                return grid.value(top, left)
    return value


def _name_column(grid, row, columns):
    col = columns["part_name"]
    if grid.value(row, col):
        return col
    # 仅有合并品名、序号或单位的续行不重复领料。右侧称重附表也不是独立明细。
    last = max(columns.get(key, 0) for key in (
        "branch_count", "budget_quantity", "total_purchase_quantity", "source_order_quantity", "unit"))
    if _merged_value(grid, row, col) and any(
            grid.value(row, i) for i in range(col + 1, last + 1) if i != columns["unit"]):
        return col
    if "purchase_consumption" not in columns or not any(
            columns[key] and grid.value(row, columns[key]) for key in ("purchase_consumption", "total_purchase_quantity")):
        return None
    # 有些辅料直接写在部位列，或错开一格写在裁片名称的空白延伸列。
    for i in (col + 1, columns["category"]):
        if i in (columns["cut_piece_quantity"], columns["raw_material"]):
            continue
        text = grid.value(row, i)
        if not text and i == columns["category"] and any(
                top < row <= bottom and left == i and bottom - top == 1
                and not grid.value(top, col) and columns["purchase_consumption"]
                and grid.value(top, columns["purchase_consumption"])
                for top, bottom, left, right in grid.merges):
            # 两行同一部位、各列独立用量的毛面/勾面。保留合并锚点，不能向整个大分区填充。
            text = _merged_value(grid, row, i)
        if text and re.search(r"[\u4e00-\u9fffA-Za-z]", text) and text not in {"辅料", "面料", "裁片"}:
            return i
    return None


def _metadata(grid, *, require_identity=True) -> dict[str, str]:
    target_labels = {
        "产品编号": "product_code",
        "产品名称": "product_name",
        "产品规格": "specification",
        "产品数量": "product_quantity",
        "订单数量": "product_quantity",
        "生产单号": "production_task_number",
        "开单日期": "order_date",
        "交货日期": "delivery_date",
    }
    result: dict[str, str] = {}
    for row in range(1, min(8, grid.max_row) + 1):
        for column in range(1, min(12, grid.max_column) + 1):
            label = grid.value(row, column).replace("\n", "").replace(" ", "").strip("：:")
            key = target_labels.get(label)
            if not key:
                continue
            for value_column in range(column + 1, min(column + 4, grid.max_column) + 1):
                value = grid.value(row, value_column).strip()
                if value in target_labels:
                    break
                if value:
                    result[key] = value
                    break
    missing = [label for label, key in target_labels.items() if key not in result and key in {"product_code", "product_name", "production_task_number", "product_quantity"}]
    if missing and require_identity:
        raise BomWorkbookError(f"第二个 Sheet 缺少必要字段：{'、'.join(missing)}。")
    for key in target_labels.values():
        result.setdefault(key, "")
    return result


def _section_type(title: str) -> str | None:
    if "型材" in title:
        return "PROFILE"
    if any(keyword in title for keyword in ("面辅料", "面料", "布料")):
        return "FABRIC"
    if "配件" in title:
        return "ACCESSORY"
    return None


def _section_starts(grid):
    """以字段组合定位表头，标题只补充款色和缺少字段的旧版式。"""
    result = []
    for row in range(1, grid.max_row + 1):
        first = _normalized_header(grid.value(row, 1))
        if first not in {"序号", "编号", "序", ""}:
            continue
        labels = {_normalized_header(grid.value(row, c)) for c in range(1, min(grid.max_column, 24) + 1)}
        named = any(s.startswith(("裁片名称", "配件名称", "物料名称", "材料名称", "品名", "部件名称")) for s in labels)
        title_row = row
        title = ""
        for above in range(row - 1, max(0, row - 4), -1):
            text = grid.value(above, 1)
            if not text and not any(grid.value(above, j) for j in range(2, min(15, grid.max_column + 1))):
                continue
            if text and ("清单" in text or (not text.isdigit() and not any(
                    grid.value(above, j) for j in range(2, min(15, grid.max_column + 1))))):
                title_row, title = above, text
            break
        hint = _section_type(title)
        if not named and not (first == "序号" and hint):
            continue
        if any(s.startswith(("裁片名称", "裁片量", "单采购量", "单套用量", "总采购量")) for s in labels):
            kind = "FABRIC"
        elif any(s.startswith(("总耗", "材料硬度", "原材料长度", "采购支数", "切割长度")) for s in labels):
            kind = "PROFILE"
        elif labels.intersection({"预算量", "订单量", "订单数量", "库存", "单重量/g"}):
            kind = "ACCESSORY"
        else:
            kind = hint or ("ACCESSORY" if "单耗" in labels else None)
        if kind:
            result.append((title_row, title, kind, row))
    return result


def _select_bom_sheet(grid, product_line=None, sheet_name=None):
    if sheet_name is not None:
        if sheet_name not in grid.sheet_names:
            raise BomWorkbookError(f"原文件中找不到已选 BOM 工作表“{sheet_name}”。")
        grid.select_sheet(grid.sheet_names.index(sheet_name))
        starts = _section_starts(grid)
        if not starts:
            raise BomWorkbookError(f"工作表“{sheet_name}”缺少 BOM 明细分区。")
        # 已指定原页时即使原件缺产品编号也能读出材料；建单仍经独立的身份校验。
        return _metadata(grid, require_identity=False), starts
    candidate_indexes = [1] if grid.sheet_count > 1 else []
    candidate_indexes.extend(
        index
        for index, name in enumerate(grid.sheet_names)
        if index != 1 and "BOM" in name.upper()
    )
    candidate_indexes.extend(index for index in range(grid.sheet_count) if index not in candidate_indexes)

    second_sheet_error = None
    matches = []
    first_valid = None
    for index in candidate_indexes:
        grid.select_sheet(index)
        if (isinstance(grid, _XlsxGrid) and grid.value_sheet.sheet_state != "visible"
                or isinstance(grid, _XlsGrid) and grid.sheet.visibility):
            continue
        section_starts = _section_starts(grid)
        if not section_starts:
            continue
        try:
            metadata = _metadata(grid)
        except BomWorkbookError as exc:
            if index == 1:
                second_sheet_error = exc
            continue
        if product_line is None:
            return metadata, section_starts
        candidate = (index, metadata, section_starts)
        first_valid = first_valid or candidate
        if not validate_workbook_identity({"metadata": metadata}, product_line):
            matches.append(candidate)

    if len(matches) > 1:
        exact = [candidate for candidate in matches
                 if candidate[1]["production_task_number"].strip().upper() == product_line.production_task.task_number.upper()]
        matches = exact or matches
    if len(matches) > 1:
        names = "、".join(grid.sheet_names[index] for index, _, _ in matches)
        raise BomWorkbookError(f"同一生产任务及产品对应多张 BOM 工作表：{names}。请指定准确的工作表或上传只包含本款 BOM 的副本。")
    if matches or first_valid:
        index, metadata, starts = matches[0] if matches else first_valid
        grid.select_sheet(index)
        return metadata, starts

    grid.select_sheet(min(grid.sheet_count - 1, 1))
    if second_sheet_error:
        raise second_sheet_error
    raise BomWorkbookError(
        "未找到可识别的用料页，请核对表头和产品信息。"
    )


def _task_sheet_pipe_material(grid, metadata, sections):
    missing = [line for section in sections if section["section_type"] == "PROFILE" for line in section["lines"]
               if not line["material"] and line["part_name"] not in {"塑粉", "喷塑粉", "表面处理"}]
    if not missing or grid.sheet_count != 2:
        return
    selected = grid.sheet_index
    grid.select_sheet(1 - selected)
    try:
        # 只采用一张任务页配一张 BOM，且同一生产单号、同一产品的明确管材要求。
        if "生产任务单" not in grid.value(1, 1) or grid.value(2, 1) != "生产单号":
            return
        if re.sub(r"^HT-(?=\d)", "HT", grid.value(2, 3).upper()) != re.sub(r"^HT-(?=\d)", "HT", metadata["production_task_number"].upper()):
            return
        entries = []
        for row in range(1, min(150, grid.max_row) + 1):
            if grid.value(row, 5) != "管材":
                continue
            value = grid.value(row, 7).strip()
            if value not in {"铁管", "铝管"}:
                return
            detail = grid.value(row, 9)
            if ("铝" in detail and value == "铁管") or ("铁" in detail and value == "铝管"):
                return
            entries.append((row, value))
        if len(entries) != 1:
            return
        row, material = entries[0]
        products = {grid.value(r, 2) for r in range(1, row)
                    if grid.value(r, 1).isdigit() and grid.value(r, 5).isdigit() and grid.value(r, 2)}
        if len(products) == 1:
            for line in missing:
                line["material"] = material
                line["raw_values"]["workbook_material_source_cell"] = f"{grid.sheet_name}!G{row}"
    finally:
        grid.select_sheet(selected)


def _check_single_product_sections(starts, sheet_name):
    blocks = []
    colors = set()
    for row, title, section_type, *_ in starts:
        if section_type != "FABRIC":
            continue
        label = re.split(r"面辅料清单|面料清单|辅料清单", title, maxsplit=1)[0].strip("-/ ：")
        if re.search(r"(?:黑|白|红|灰|蓝|绿|粉|黄|橙|紫)色?|藏青|色卡|色号|#|＃", label):
            colors.add(label)
            blocks.append(f"第{row}行「{label}」")
    fabric = [(r, t) for r, t, k, *_ in starts if k == "FABRIC"]
    if len(fabric) > 1 and any(not t for _, t in fabric):
        raise BomWorkbookError(f"工作表「{sheet_name}」含多个面辅料区且部分缺少款色，请核实分款和共用采购量。")
    if len(colors) > 1:
        raise BomWorkbookError(f"工作表「{sheet_name}」含多个分色用料区：{'、'.join(blocks)}。请按当前产品颜色提供分款 BOM，"
                               "并按原表确认共用采购量的分摊后再导入。")


def _normalized_header(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).split()).lower()


def _header_column(grid, header_row: int, aliases: tuple[str, ...], default: int) -> int:
    normalized_aliases = tuple(_normalized_header(alias) for alias in aliases)
    for column in range(1, grid.max_column + 1):
        header = _normalized_header(grid.value(header_row, column))
        if header and any(alias in header for alias in normalized_aliases):
            return column
    return default


def tube_spec_columns(grid, header_row, columns):
    start = columns["specification"]
    stop = min(columns["length_value"], columns["unit_consumption"])
    if not 1 <= stop - start <= 4:
        return range(0)
    for col in range(start, stop):
        title = _normalized_header(grid.value(header_row, col))
        if re.search(r"厘米|公分|英寸|英尺|cm|inch|(?<!毫)米|(?<!m)\bm\b", title):
            return range(0)
    return range(start, stop)


def _section_columns(grid, header_row: int, section_type: str) -> dict[str, int]:
    columns = {
        "source_serial": _header_column(grid, header_row, ("序号",), 1),
        "category": _header_column(grid, header_row, ("类别",), 2),
        "material": _header_column(grid, header_row, ("材质",), 3),
        "unit": _header_column(grid, header_row, ("单位",), 11),
        "notes": _header_column(grid, header_row, ("备注",), 0),
    }
    if section_type == "FABRIC":
        columns["material"] = _header_column(grid, header_row, ("材质",), 0)
    if section_type == "PROFILE":
        columns.update(
            part_name=_header_column(grid, header_row, ("配件名称", "品名", "物料名称", "材料名称", "部件名称"), 4),
            specification=_header_column(grid, header_row, ("规格/厚度", "规格厚度", "规格"), 5),
            length_value=_header_column(grid, header_row, ("切割长度(mm)", "切割长度（mm）", "长度(mm)", "长度"), 8),
            tube_cut_piece_count=_header_column(grid, header_row, ("每根切割支数", "切割支数"), 0),
            unit_consumption=_header_column(grid, header_row, ("单耗",), 9),
            total_consumption=_header_column(grid, header_row, ("总耗",), 10),
            hardness=_header_column(grid, header_row, ("材料硬度", "硬度"), 12),
            original_material_length=_header_column(grid, header_row, ("原材料长度", "原料长度", "长料长度"), 0),
            branch_count=next((col for col in range(1, grid.max_column + 1)
                               if _normalized_header(grid.value(header_row, col)) in {"采购根数", "采购支数", "订料支数", "支数", "支数(含损耗)"}), 0),
        )
    elif section_type == "ACCESSORY":
        columns.update(
            part_name=_header_column(grid, header_row, ("配件名称", "品名", "物料名称", "材料名称", "部件名称"), 4),
            specification=_header_column(grid, header_row, ("规格",), 5),
            unit_consumption=_header_column(grid, header_row, ("单耗",), 9),
            source_order_quantity=_header_column(grid, header_row, ("订单量", "订单数量"), 0),
            budget_quantity=_header_column(grid, header_row, ("预算量",), 0),
            inventory_quantity=_header_column(grid, header_row, ("库存",), 0),
            weight_grams=_header_column(grid, header_row, ("重量/g", "重量(g)"), 0),
        )
    else:
        columns.update(
            part_name=_header_column(grid, header_row, ("裁片名称", "品名", "物料名称", "材料名称"), 4),
            raw_material=_header_column(grid, header_row, ("原材料",), 8),
            cut_piece_quantity=_header_column(grid, header_row, ("裁片量",), 0),
            purchase_consumption=_header_column(grid, header_row, ("单采购量", "单套用量"), 0),
            source_order_quantity=_header_column(grid, header_row, ("订单量", "订单数量"), 0),
            total_purchase_quantity=_header_column(grid, header_row, ("总采购量",), 0),
        )
        if not columns["purchase_consumption"] and columns["source_order_quantity"] and columns["total_purchase_quantity"]:
            columns["purchase_consumption"] = next((c for c in range(1, grid.max_column + 1)
                                                    if _normalized_header(grid.value(header_row, c)) == "用量"), 0)
    return columns


def _line_payload(
    grid,
    row: int,
    section_type: str,
    state: dict[str, str],
    columns: dict[str, int],
    spec_cols: range,
) -> dict[str, Any]:
    source_serial = grid.value(row, columns["source_serial"])
    category_value = _merged_value(grid, row, columns["category"])
    material_value = _merged_value(grid, row, columns["material"]) if columns["material"] else ""
    part_name = _merged_value(grid, row, columns["part_name"])
    raw_material_value = grid.value(row, columns.get("raw_material", 8))

    if category_value:
        state["category"] = category_value
    if material_value and section_type != "FABRIC":
        state["material"] = material_value
    material = material_value or state.get("material", "")
    if section_type == "PROFILE" and part_name == "塑粉":
        material = ""

    raw_values, source_formulas = _raw_row(grid, row)
    name_col = columns["part_name"]
    anchor = next((top for top, bottom, left, right in grid.merges
                   if top < row <= bottom and left == name_col), row)
    raw_values["workbook_name_cell"] = f"{_column_letter(name_col)}{anchor}"
    common = {
        "source_row_number": row,
        "source_serial": source_serial,
        "category": category_value or state.get("category", ""),
        "material": material,
        "part_name": part_name,
        "specification": "",
        "raw_material": "",
        "length_value": "",
        "unit_consumption": "",
        "total_consumption": "",
        "unit": _merged_value(grid, row, columns["unit"]),
        "hardness": "",
        "original_material_length": "",
        "branch_count": "",
        "budget_quantity": "",
        "inventory_quantity": "",
        "weight_grams": "",
        "cut_piece_quantity": "",
        "purchase_consumption": "",
        "source_order_quantity": "",
        "total_purchase_quantity": "",
        "notes": grid.value(row, columns["notes"]) if columns["notes"] else "",
        "raw_values": raw_values,
        "source_formulas": source_formulas,
    }
    if section_type == "PROFILE":
        # 规格栏会跨一至四列。后面的切割长度、单耗绝不能当作壁厚。
        raw_values["tube_source_columns"] = {
            _column_letter(col): grid.value(row, col) for col in spec_cols
        }
        count = grid.value(row, columns["tube_cut_piece_count"]) if columns.get("tube_cut_piece_count") else ""
        if not count:
            for col in range(1, grid.max_column - 1):
                if grid.value(row, col) == "切" and grid.value(row, col + 2) == "支":
                    count = grid.value(row, col + 1)
                    break
        if count:
            raw_values["tube_cut_piece_count"] = count
        common.update(
            specification=grid.value(row, columns["specification"]),
            length_value=grid.value(row, columns["length_value"]),
            unit_consumption=grid.value(row, columns["unit_consumption"]),
            total_consumption=grid.value(row, columns["total_consumption"]),
            hardness=grid.value(row, columns["hardness"]),
            original_material_length=grid.value(row, columns["original_material_length"]) if columns["original_material_length"] else "",
            branch_count=grid.value(row, columns["branch_count"]) if columns["branch_count"] else "",
        )
    elif section_type == "ACCESSORY":
        common.update(
            specification=grid.value(row, columns["specification"]),
            unit_consumption=grid.value(row, columns["unit_consumption"]),
            source_order_quantity=raw_values.get(_column_letter(columns["source_order_quantity"]), ""),
            budget_quantity=raw_values.get(_column_letter(columns["budget_quantity"]), ""),
            inventory_quantity=raw_values.get(_column_letter(columns["inventory_quantity"]), ""),
            weight_grams=raw_values.get(_column_letter(columns["weight_grams"]), ""),
        )
    else:
        common.update(
            raw_material=raw_material_value,
            cut_piece_quantity=raw_values.get(_column_letter(columns["cut_piece_quantity"]), ""),
            purchase_consumption=raw_values.get(_column_letter(columns["purchase_consumption"]), ""),
            source_order_quantity=raw_values.get(_column_letter(columns["source_order_quantity"]), ""),
            total_purchase_quantity=raw_values.get(_column_letter(columns["total_purchase_quantity"]), ""),
        )
    amounts = ("unit_consumption", "total_consumption", "budget_quantity", "inventory_quantity", "weight_grams",
               "purchase_consumption", "total_purchase_quantity", "source_order_quantity", "cut_piece_quantity",
               "branch_count", "length_value", "original_material_length")
    raw_values["workbook_quantity_cells"] = {
        k: f"{_column_letter(columns[k])}{row}" for k in amounts if columns.get(k) and common[k]}
    return common


def parse_bom_workbook(path: str | Path, original_name: str, *, product_line=None, sheet_name=None,
                       overrides=None, catalog_categories=None) -> dict[str, Any]:
    safe_name = Path(original_name).name
    if safe_name.startswith("~$"):
        raise BomWorkbookError("“~$”开头的是 Excel 临时锁定文件，不能作为 BOM 数据源。")
    source_path = Path(path)
    if not source_path.is_file():
        raise BomWorkbookError("BOM 文件不存在或已失效。")

    grid = _open_grid(source_path, safe_name)
    try:
        return parse_bom_grid(grid, safe_name, product_line=product_line, sheet_name=sheet_name,
                              overrides=overrides, catalog_categories=catalog_categories)
    finally:
        grid.close()


def parse_bom_grid(grid, original_name, *, product_line=None, sheet_name=None, overrides=None, catalog_categories=None):
    """直传和 MCP 取证共用同一份读表规则。调用方负责关闭工作簿。"""
    metadata, starts = _select_bom_sheet(grid, product_line=product_line, sheet_name=sheet_name)
    if product_line is not None:
        _check_single_product_sections(starts, grid.sheet_name)
    source = []
    formula_columns = set()
    coverage_rows, warnings = {}, {}
    for index, (title_row, title, kind, header) in enumerate(starts):
        boundary = starts[index + 1][0] - 1 if index + 1 < len(starts) else grid.max_row
        headers, _ = _raw_row(grid, header)
        coverage_rows[header] = "分区表头"
        if title_row < header:
            coverage_rows[title_row] = "分区名称或款色"
        if _section_type(title) not in (None, kind):
            warnings[header] = "分区标题与字段不符，按表头取数，须核实分区。"
        columns = _section_columns(grid, header, kind)
        spec_cols = tube_spec_columns(grid, header, columns) if kind == "PROFILE" else range(0)
        state, lines, calculations = {}, [], []
        footer = ""
        for row in range(header + 1, boundary + 1):
            values, formulas = _raw_row(grid, row)
            if not values and not formulas:
                continue
            main = {k: text for k, text in values.items() if len(k) == 1 and k <= "N"}
            name_col = _name_column(grid, row, columns)
            if any(main.get(c) in {"总共", "合计", "小计", "总计", "共计"} for c in "ABCDE"):
                footer = "用料汇总"
            elif ("型号" in main.values() and (any("每公斤" in v or "单个重量" in v for v in main.values())
                                             or set(main) == {"D"})):
                footer = "五金称重附表"
            elif (footer and name_col and grid.value(row, name_col)
                  and (main.get("A", "").isdigit() or re.search(r"[a-zA-Z\u4e00-\u9fff]", main.get("K", "")))
                  and (main.get("M") and main.get("L") or main.get("I") and main.get("J"))):
                # 汇总后仍可能有独立明细，不能整段截掉。
                footer = ""
            if footer:
                coverage_rows[row] = footer
                calculations.append({"source_row_number": row, "raw_values": values, "source_formulas": formulas})
                continue
            if not name_col:
                continue
            line = _line_payload(grid, row, kind, state, {**columns, "part_name": name_col}, spec_cols)
            lines.append(line)
            formula_columns.update(formulas)
        # 空分区保留原表头和定位，后续分区照常解析。
        source.append({
            "section_type": kind, "title": title, "source_title_row": title_row, "source_header_row": header,
            "headers": headers, "fabric_merges": fabric_merge_ranges(grid, header + 1, boundary) if kind == "FABRIC" else [],
            "calculation_rows": calculations, "lines": lines, "line_count": len(lines),
        })
    if not any(s["lines"] for s in source):
        raise BomWorkbookError(f"工作表“{grid.sheet_name}”未识别到 BOM 明细，请逐行核对原表。")
    _task_sheet_pipe_material(grid, metadata, source)
    if product_line is not None and catalog_categories is None:
        catalog_categories = workbook_catalog_categories()
    sections = canonicalize_import_sections(source, overrides=overrides, catalog_categories=catalog_categories)
    summary = cell_coverage(grid, sections, coverage_rows, warnings)
    summary.update(
        source_sections=[{key: s[key] for key in ("title", "section_type", "source_title_row", "source_header_row",
                                                  "headers", "line_count")} for s in source],
        import_review=[{"row": line["source_row_number"], "name": line["part_name"], "reason": reason}
                       for s in sections for line in s["lines"]
                       for reason in line["raw_values"].get("import_review_reasons", [])],
        calculation_row_count=sum(len(s["calculation_rows"]) for s in source),
        formula_column_count=len(formula_columns), formula_columns=sorted(formula_columns),
    )
    return {
        "original_name": original_name, "sheet_name": grid.sheet_name, "sheet_number": grid.sheet_index + 1,
        "metadata": metadata, "source_quantity": _decimal_value(metadata.get("product_quantity", "")),
        "section_count": len(sections), "line_count": sum(s["line_count"] for s in sections),
        "calculation_summary": summary, "sections": sections,
    }


def validate_workbook_identity(plan: dict[str, Any], product_line) -> list[str]:
    metadata = plan["metadata"]
    errors = []

    def normalized_identifier(value):
        return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())

    actual_task_text = str(metadata.get("production_task_number") or "").strip().upper()
    actual_task_number = normalized_identifier(actual_task_text)
    task = product_line.production_task
    task_references = {
        normalized_identifier(task.task_number),
        normalized_identifier(task.order_number),
        normalized_identifier(task.contract_number),
    }
    task_references.discard("")
    order_reference = normalized_identifier(task.order_number)
    task_matches = actual_task_number in task_references
    if not task_matches and order_reference:
        product_suffix = re.fullmatch(r"(.+)-(\d{1,2})", actual_task_text)
        task_matches = bool(product_suffix and normalized_identifier(product_suffix.group(1)) == order_reference)
    if not task_matches:
        errors.append("生产单号与所选生产任务不一致。")

    expected_code = normalized_identifier(product_line.product_code_snapshot)
    actual_code = normalized_identifier(metadata.get("product_code"))
    if expected_code and actual_code != expected_code:
        errors.append("产品编号与所选生产任务产品不一致。")
    return errors


def workbook_product_name_warning(plan, product_line) -> str:
    source_name = plan["metadata"].get("product_name", "").strip()
    task_name = product_line.product_name_snapshot.strip()
    if not source_name or source_name == task_name:
        return ""
    return f"原表产品名称“{source_name}”与所选任务产品“{task_name}”不同，请在产品核对时确认。"
