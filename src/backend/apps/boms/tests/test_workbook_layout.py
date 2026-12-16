from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook

from apps.boms.workbook_import import BomWorkbookError, parse_bom_workbook


class WorkbookLayoutTests(TestCase):
    def parse(self, fields, *, hidden=(), merges=()):
        with TemporaryDirectory() as root:
            path = Path(root) / "materials.xlsx"
            book = Workbook()
            sheet = book.active
            for ref, text in fields.items():
                sheet[ref] = text
            for row in hidden:
                sheet.row_dimensions[row].hidden = True
            for span in merges:
                sheet.merge_cells(span)
            book.save(path)
            book.close()
            plan = parse_bom_workbook(path, path.name, sheet_name=sheet.title, catalog_categories={})
        cells = [ref for row in plan["calculation_summary"]["cell_coverage"] for ref in row["cells"]]
        self.assertCountEqual(cells, fields.keys())
        return plan, {l["source_row_number"]: l for s in plan["sections"] for l in s["lines"]}

    def test_empty_block_wrong_title_weight_table_and_missing_title(self):
        plan, lines = self.parse({
            "A2": "型材清单", "A3": "序号", "D3": "品名", "I3": "单耗", "J3": "总耗",
            "A4": "面辅料清单", "A5": "序 号", "D5": "配件名称", "I5": "单\n耗", "L5": "预算量",
            "D6": "铆钉", "I6": 4, "L6": 6000,
            "D7": "型号", "I7": "每公斤个数", "K7": "单个重量(g)", "D8": "Φ5", "K8": 1.23, "M8": 99,
            "A9": "蓝色", "A10": "序号", "B10": "配件名称", "D10": "裁片名称", "L10": "单采购量",
            "N10": "总采购量", "E11": "拉链头", "L11": 1, "N11": 30, "B12": "包边带", "L12": 0.5,
            "A13": "总共", "N13": 30, "A14": "序号", "D14": "裁片名称", "L14": "单采购量",
            "E15": "椅面丝印", "L15": 1,
        })
        self.assertEqual(set(lines), {6, 11, 12, 15})
        self.assertEqual((lines[6]["unit_consumption"], lines[6]["budget_quantity"]), ("4", "6000"))
        self.assertEqual([lines[r]["raw_values"]["workbook_name_cell"] for r in (11, 12, 15)], ["E11", "B12", "E15"])
        summary = plan["calculation_summary"]
        self.assertEqual(summary["source_sections"][0]["line_count"], 0)
        self.assertTrue({5, 15}.issubset({item["row"] for item in summary["ai_review"]}))

    def test_orphan_zero_hidden_formula_and_repeated_header(self):
        plan, lines = self.parse({
            "A2": "配件清单", "A3": "序号", "D3": "配件名称", "I3": "单耗",
            "D4": "铆钉", "I4": 0, "K5": "个", "I5": "=A4+1", "U6": "待定说明",
            "A7": "序号", "E7": "物料名称", "J7": "单耗", "L7": "预算量",
            "E8": "螺钉", "J8": 2,
        }, hidden=[4])
        self.assertEqual(lines[8]["unit_consumption"], "2")
        self.assertEqual(lines[4]["unit_consumption"], "0")
        summary = plan["calculation_summary"]
        self.assertTrue({4, 5, 6}.issubset({issue["row"] for issue in summary["ai_review"]}))
        self.assertEqual(next(x for x in summary["cell_coverage"] if x["row"] == 5)["formulas"]["I"], "=A4+1")

    def test_only_empty_section_is_not_a_valid_import(self):
        with self.assertRaises(BomWorkbookError):
            self.parse({"A2": "配件清单", "A3": "序号", "D3": "配件名称", "I3": "单耗"})
