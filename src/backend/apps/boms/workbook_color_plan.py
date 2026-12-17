"""Excel 分款预览和保存共用服务端重算。单款入口继续执行原来的整页保护。"""
from pathlib import Path

from .workbook_color_match import assign_blocks, check_identity, check_totals, normalized, positive_count, task_key
from .workbook_color_quantities import expand_color_plans
from .workbook_import import (
    BomWorkbookError, _XlsxGrid, _check_single_product_sections, _metadata, _open_grid,
    _section_starts, parse_bom_grid,
)
from .workbook_sections import workbook_catalog_categories


def _task_header(name, rows):
    """按列名定位同簿任务，兼容整体偏移。总数量可能合并，也可能逐行填写。"""
    title = rows.get(2, {})
    headers = rows.get(6, {})

    def after(label):
        col = next((k for k, v in title.items() if normalized(v).strip(":") == label), "")
        return next((title[k] for k in sorted(title) if k > col), "") if col else ""

    number = after("生产单号")
    if not number:
        return None
    quantity = next((k for k, v in headers.items() if normalized(v) == "数量"), "")
    total = next((k for k, v in headers.items() if normalized(v) == "总数量"), "")
    summary, amounts = [], []
    for r in range(9, max(rows, default=0) + 1):
        row = rows.get(r, {})
        if (quantity not in row or normalized(row[quantity]) in {"管材", "塑料件", "面料", "五金件", "包材"}
                or "配件" in row.values()):
            break
        amounts.append(positive_count(row[quantity]))
        if total in row:
            summary.append(positive_count(row[total]))
    return {"name": name, "number": task_key(number), "product": after("产品名称"),
            "totals": summary, "quantities": amounts,
            "complex": any(any(key in normalized(v) for key in ("库存", "分批", "剩余数量")) for v in headers.values())}


def _choose(sheets, task_number, *, multiple_products=False):
    number = task_key(task_number)
    guarded, same, tasks = [], [], []
    ambiguous = False
    for name, meta, starts, head in sheets:
        if not starts:
            task = _task_header(name, head)
            if task:
                tasks.append(task)
            continue
        if task_key(meta["production_task_number"]) == number:
            same.append(name)
        try:
            _check_single_product_sections(starts, name)
        except BomWorkbookError:
            guarded.append(name)
        else:
            if name in same and multiple_products and sum(s[2] == "FABRIC" for s in starts) > 1:
                ambiguous = True
    if ambiguous:
        raise BomWorkbookError("多款任务的面辅料分区标题重复或颜色信息不足，请核对每区色号、图案和适用款。")
    if not guarded or (same and not set(same).intersection(guarded)):
        return None
    if not same:
        raise BomWorkbookError("分色用料页未找到对应生产单号，请核对原表单号、年份、子单后缀和任务版本。")
    if len(same) != 1:
        raise BomWorkbookError("同一任务有多张用料页，请核对有效版本和产品范围，只上传本次要建单的用料页。")
    same_tasks = [t for t in tasks if t["number"] == number]
    if tasks and len(same_tasks) != 1:
        raise BomWorkbookError("同簿生产任务页的生产单号或版本不一致，请核对年份、子单后缀和有效版本。")
    return same[0], same_tasks[0] if same_tasks else None


def sheet_context(grid, name):
    starts = _section_starts(grid)
    head = {}
    if not starts:
        for row in [2, 6, *range(9, min(grid.max_row, 110) + 1)]:
            head[row] = {chr(64 + col): value for col in range(1, min(11, grid.max_column) + 1)
                         if (value := grid.value(row, col))}
    return name, _metadata(grid, require_identity=False), starts, head


def _visible_sheets(grid):
    for index, name in enumerate(grid.sheet_names):
        grid.select_sheet(index)
        if (grid.value_sheet.sheet_state != "visible" if isinstance(grid, _XlsxGrid) else grid.sheet.visibility):
            continue
        yield sheet_context(grid, name)


def plan_for_page(plan, products, task_header, assignments=None):
    if task_header and task_header["complex"]:
        raise BomWorkbookError("同簿任务另列库存或分批发货，请核对本次各款投产件数、前批剩余量及采购范围。")
    warnings = check_identity(plan, products, task_header)
    check_totals(plan, products, task_header)
    blocks, variants = assign_blocks(plan, products, assignments)
    mapping = {int(b["key"]): b["product_id"] for b in blocks}
    plans, rows, common = expand_color_plans(plan, products, mapping)
    for block in blocks:
        block["lines"] = rows[int(block["key"])]
    return {"task_number": products[0].production_task.task_number, "sheet_name": plan["sheet_name"],
            "products": variants, "blocks": blocks, "common": common, "warnings": warnings}, plans


def build_color_plan(path, original_name, products, *, assignments=None):
    if not products:
        raise BomWorkbookError("请先核对任务的产品和款色明细。")
    grid = _open_grid(Path(path), original_name)
    try:
        chosen = _choose(_visible_sheets(grid), products[0].production_task.task_number,
                         multiple_products=len(products) > 1)
        if not chosen:
            return None
        name, task_header = chosen
        plan = parse_bom_grid(grid, original_name, sheet_name=name, catalog_categories=workbook_catalog_categories())
        try:
            return plan_for_page(plan, products, task_header, assignments)
        except BomWorkbookError as exc:
            raise BomWorkbookError(f"「{name}」{exc}") from exc
    finally:
        grid.close()
