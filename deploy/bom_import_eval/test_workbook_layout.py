import unittest

from deploy.bom_import_eval.workbook_layout import census, evaluate, reference


def book(title="蓝色面料清单", name_col="D"):
    return {"file": "example.xlsx", "sha": "fixture", "pages": [{"sheet": "用料", "cells": {
        2: [{"A": title}, {}],
        3: [{"A": "序号", name_col: "裁片名称", "L": "单采购量"}, {}],
        4: [{"E": "拉链头", "L": "2"}, {}],
        5: [{"A": "总共", "N": "20"}, {}],
    }, "plan": {"sections": [{"lines": [{"source_row_number": 4}]}],
                "calculation_summary": {"source_sections": [{"source_header_row": 3, "title": title}]}}}]}


class LayoutTests(unittest.TestCase):
    def test_colors_group_but_titles_and_column_positions_matter(self):
        result = census([book(), book("红色面料清单"), book(name_col="E"), book("")])
        self.assertEqual([v["books"] for v in result["layouts"]], [2, 1, 1])

    def test_shifted_without_serial_and_false_positive_summary(self):
        page = book()["pages"][0]
        self.assertTrue(evaluate(page)["complete"])
        page["plan"]["sections"][0]["lines"][0]["source_row_number"] = 5
        self.assertEqual(evaluate(page)["missing"], [4])
        self.assertEqual(evaluate(page)["auxiliary_as_lines"], [5])
        self.assertFalse(evaluate(page)["complete"])

    def test_weight_table_and_next_section(self):
        page = book()["pages"][0]
        page["cells"].update({1: [{"A": "序号", "I": "单耗"}, {}],
                              2: [{"F": "型号", "L": "每公斤个数"}, {}]})
        self.assertEqual(reference(page["cells"])[2], {2, 5})
