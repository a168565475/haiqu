"""第八阶段话术的审核表：导出 Excel 给客户审（保留 / 熟客才用 / 去掉、场合改成），审完导回 stage8_tags.json。"""
import json
import re

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from . import library
from .scenarios import SCENARIOS

COLUMNS = [("编号", 8), ("组", 6), ("原文", 72), ("AI 标的场合", 18), ("AI 建议", 10), ("AI 说明", 32),
           ("你们的决定", 12), ("场合改成", 20), ("备注", 24)]
FILLS = {"保留": "E3F1E4", "熟客才用": "FFF4D6", "去掉": "EEEEEE"}
HEAD_FILL = PatternFill("solid", fgColor="DCE6F2")


class SheetError(Exception):
    pass


def export(path: str) -> int:
    phrases = library.deal_phrases()
    book = Workbook()
    sheet = book.active
    sheet.title = "话术"
    sheet.append([name for name, _ in COLUMNS])
    for index, (_, width) in enumerate(COLUMNS, 1):
        sheet.column_dimensions[sheet.cell(1, index).column_letter].width = width
        sheet.cell(1, index).font = Font(bold=True)
        sheet.cell(1, index).fill = HEAD_FILL
    for item in phrases:
        sheet.append([item["id"], int(item["id"].split("-")[0]), item["original"], "、".join(item["tags"]), item["advice"],
                      item["note"], item.get("decided", ""), "", ""])
        row = sheet.max_row
        sheet.cell(row, 5).fill = PatternFill("solid", fgColor=FILLS[item["advice"]])
        for column in range(1, len(COLUMNS) + 1):
            sheet.cell(row, column).alignment = Alignment(vertical="top", wrap_text=column in (3, 4, 6, 8, 9))
    choice = DataValidation(type="list", formula1='"保留,熟客才用,去掉"', allow_blank=True)
    sheet.add_data_validation(choice)
    choice.add(f"G2:G{sheet.max_row}")
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions

    tags = book.create_sheet("场合")
    tags.append(["场合", "说明", "哪些场景默认带"])
    for cell in tags[1]:
        cell.font, cell.fill = Font(bold=True), HEAD_FILL
    for tag, (meaning, _) in library.PHRASE_TAGS.items():
        users = [s.title for s in SCENARIOS if 8 in s.deal and (not s.phrases or tag in s.phrases)]
        tags.append([tag, meaning, "、".join(users)])
    for letter, width in zip("ABC", (14, 36, 50)):
        tags.column_dimensions[letter].width = width

    notes = book.create_sheet("怎么填")
    for line in ("「你们的决定」不填 = 按 AI 建议；填了以你们的为准。",
                 "保留：业务助手会用。熟客才用：只在已经很熟的老客户时用。去掉：业务助手不用（方法库里原文照旧能看）。",
                 "「场合改成」：从「场合」表里选，多个用顿号隔开；不填 = 用 AI 标的场合。",
                 "原文、编号不要改。"):
        notes.append([line])
    notes.column_dimensions["A"].width = 110
    book.save(path)
    return len(phrases)


def apply(path: str) -> dict:
    """把审核表里的「你们的决定」「场合改成」写回 stage8_tags.json；返回改了多少条。"""
    book = load_workbook(path, read_only=True)
    if "话术" not in book.sheetnames:
        raise SheetError("表里没有「话术」这一页。")
    rows = book["话术"].iter_rows(values_only=True)
    head = [str(value or "").strip() for value in next(rows)]
    try:
        at = {name: head.index(name) for name in ("编号", "你们的决定", "场合改成")}
    except ValueError as exc:
        raise SheetError("表头不对，请用导出的表来填。") from exc
    data = json.loads(library.PHRASE_FILE.read_text(encoding="utf-8"))
    units = {unit["id"]: unit for unit in data["units"]}
    decided = retagged = 0
    for row in rows:
        unit = units.get(str(row[at["编号"]] or "").strip())
        if not unit:
            continue
        choice = str(row[at["你们的决定"]] or "").strip()
        if choice and choice not in library.PHRASE_ADVICE:
            raise SheetError(f"{unit['id']} 的决定只能填 保留 / 熟客才用 / 去掉。")
        if choice != unit.get("decided", ""):
            unit["decided"] = choice
            decided += 1
        tags = [tag for tag in re.split(r"[、，,/\s]+", str(row[at["场合改成"]] or "").strip()) if tag]
        if tags:
            wrong = [tag for tag in tags if tag not in library.PHRASE_TAGS]
            if wrong:
                raise SheetError(f"{unit['id']} 的场合不认识：{'、'.join(wrong)}")
            if tags != unit["tags"]:
                unit["tags"] = tags
                retagged += 1
    write(data)
    library.deal_phrases.cache_clear()
    library.deal_phrases()  # 写完马上读一遍，有错当场报
    return {"decided": decided, "retagged": retagged}


def write(data: dict) -> None:
    head = "".join(f" {json.dumps(key)}: {json.dumps(data[key], ensure_ascii=False)},\n" for key in data if key != "units")
    body = ",\n".join("  " + json.dumps(unit, ensure_ascii=False) for unit in data["units"])
    library.PHRASE_FILE.write_text("{\n" + head + ' "units": [\n' + body + "\n ]\n}\n", encoding="utf-8")
