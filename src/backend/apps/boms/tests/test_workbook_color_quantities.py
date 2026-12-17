from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.procurement.services import _source_quantity

from ..material_flow_bom import PIPE_FIELDS, apply_line_quantities
from ..models import BomLine, BomSection
from ..workbook_color_quantities import expand_color_plans
from ..workbook_sections import SECTION_TYPE


def row(number, header, title, name, rate="1", **kwargs):
    values = dict(source_row_number=number, category=title, part_name=name, unit="个", specification="", raw_material="",
                  source_order_quantity="", unit_consumption=rate, total_consumption="", budget_quantity="",
                  inventory_quantity="", purchase_consumption="", total_purchase_quantity="", length_value="",
                  raw_values={"workbook_source_header_row": header, "workbook_quantity_cells": {}})
    values.update(kwargs)
    return values


def section(title, *lines):
    return dict(title=title, section_type=SECTION_TYPE[title], lines=list(lines))


def fabric(number, name):
    return row(number, number - 1, "面料类", name, "0.4", source_order_quantity="5", unit="米",
               purchase_consumption="0.4", total_purchase_quantity="2")


def split(*sections):
    products = [SimpleNamespace(pk=pk, quantity=5, packaging_method="每箱装 4 件") for pk in ("a", "b")]
    headers = [dict(source_header_row=n, source_title_row=n - 1, section_type=kind, headers={})
               for n, kind in [(9, "PROFILE"), (17, "ACCESSORY"), (31, "FABRIC"), (51, "FABRIC")]]
    plan = dict(source_quantity=10, metadata={}, calculation_summary={"source_sections": headers},
                sections=[*sections, section("面料类", fabric(32, "蓝布"), fabric(52, "绿布"))])
    frozen = deepcopy(plan)
    plans, blocks, common = expand_color_plans(plan, products, {30: "b", 50: "a"})
    assert plan == frozen
    return plans, blocks, common


def material(plan):
    data = plan["sections"][0]
    obj = BomLine(section=BomSection(title=data["title"], section_type=data["section_type"]),
                  line_number=1, **data["lines"][0])
    obj.raw_values["import_material_matching_deferred"] = True
    apply_line_quantities(obj, plan["source_quantity"], recalculate_pipe=True, tolerate_legacy=True)
    return obj


class ColorQuantitiesTests(SimpleTestCase):
    def test_same_count_uses_chosen_block_and_product_only_consumes_its_share(self):
        plans, blocks, common = split(section("塑料件类", row(
            18, 17, "塑料件类", "脚套", "4", source_order_quantity="10", budget_quantity="40")))
        self.assertEqual([p["sections"][-1]["lines"][0]["part_name"] for p in plans.values()], ["绿布", "蓝布"])
        self.assertEqual(blocks[30][0]["total"], "2")
        self.assertEqual(common[0]["by_product"], {"a": "20", "b": "20"})
        for plan in plans.values():
            line = material(plan)
            self.assertEqual((line.unit_consumption, line.budget_quantity, line.total_purchase_quantity), ("4", "", ""))
            self.assertEqual(_source_quantity(line, SimpleNamespace(order_quantity=5))[0], 20)

    def test_cartons_are_whole_boxes_per_product_not_a_copy_of_the_worksheet_total(self):
        plans, _, common = split(section("包材类", row(
            18, 17, "包材类", "外箱", "0.25", source_order_quantity="10", budget_quantity="2.5")))
        self.assertEqual(common[0]["purchase"], "4 箱")
        for plan in plans.values():
            self.assertEqual(_source_quantity(material(plan), SimpleNamespace(order_quantity=5))[0], 2)

    def test_box_style_without_word_box_requires_packing_evidence_for_color_drafts_only(self):
        from ..import_quantity_policy import carton

        self.assertFalse(carton("11号/半盖"))
        line = row(18, 17, "包材类", "11号/半盖", "0.16666", source_order_quantity="10")
        plans, _, common = split(section("包材类", line))
        self.assertEqual(common[0]["purchase"], "4 箱")
        for plan in plans.values():
            item = material(plan)
            self.assertEqual(_source_quantity(item, SimpleNamespace(order_quantity=5))[0], 2)
            item.raw_values.pop("units_per_box")
            self.assertIsNone(_source_quantity(item, SimpleNamespace(order_quantity=5))[0])
            self.assertFalse(carton("11号/半盖不干胶", raw_values=item.raw_values))

    def test_shared_purchase_cell_is_not_repeated_across_lines_or_colors(self):
        line = row(18, 17, "辅料类", "织带", "0.4", unit="米", source_order_quantity="10",
                   purchase_consumption="0.4", total_purchase_quantity="4")
        line["raw_values"]["workbook_quantity_cells"]["total_purchase_quantity"] = "N18"
        second = deepcopy(line)
        second["source_row_number"] = 19
        plans, _, common = split(section("辅料类", line, second))
        self.assertEqual(common[0]["by_product"], {"a": "2", "b": "2"})
        self.assertEqual(common[1]["purchase"], "不另采购")
        amounts = [r["total_purchase_quantity"] for p in plans.values() for r in p["sections"][0]["lines"]]
        self.assertEqual(amounts, ["4", "", "", ""])
        a, b = map(material, plans.values())
        self.assertTrue(a.purchase_required)
        self.assertFalse(b.purchase_required)
        self.assertEqual(_source_quantity(a, None)[0], 4)
        self.assertEqual((a.total_consumption, b.total_consumption), ("2", "2"))

    def test_batch_net_stays_visible_without_allocating_it_all_to_one_product(self):
        powder = row(11, 9, "辅料类", "塑粉", "", unit="箱", total_consumption="6.25",
                     total_purchase_quantity="7.25", budget_quantity="7.25")
        powder["raw_values"]["workbook_quantity"] = {"total_consumption": "6.25"}
        plans, _, common = split(section("辅料类", powder))
        self.assertEqual(common[0]["total"], "6.25")
        self.assertEqual(common[0]["by_product"], {"a": "", "b": ""})
        self.assertIn("整单总耗", common[0]["review"])
        a, b = map(material, plans.values())
        self.assertEqual((a.total_purchase_quantity, b.total_purchase_quantity), ("7.25", ""))
        self.assertFalse(b.purchase_required)
        self.assertEqual(a.raw_values["color_allocation"]["original"]["total_consumption"], "6.25")

    def test_partial_scope_does_not_apply_to_whole_task(self):
        plans, _, common = split(section("塑料件类", row(
            18, 17, "塑料件类", "不干胶", source_order_quantity="2", budget_quantity="2")))
        self.assertIn("适用", common[0]["review"])
        for plan in plans.values():
            line = material(plan)
            self.assertEqual(line.raw_values["color_allocation"]["original"]["source_order_quantity"], "2")
            self.assertIsNone(_source_quantity(line, SimpleNamespace(order_quantity=5))[0])

    def pipes(self, count):
        line = row(10, 9, "管材类", "支撑管", length_value="500", total_consumption="10", branch_count=count)
        line["raw_values"].update(tube_cut_piece_count="2", source_raw_bar_length_m="1.10",
                                  source_purchase_allowance_percent="20")
        return split(section("管材类", line))

    def test_pipe_extra_goes_to_last_product_only(self):
        plans, _, common = self.pipes("7.3")
        a, b = map(material, plans.values())
        self.assertEqual((a.suggested_bar_count, b.suggested_bar_count), (3, 5))
        self.assertEqual(Decimal(a.total_purchase_quantity) + Decimal(b.total_purchase_quantity), Decimal("8.8"))
        self.assertEqual(common[0]["purchase"], "8 根 / 8.8 米")

    def test_unresolved_pipe_keeps_hold_on_empty_allowance_and_missing_cuts(self):
        from ..services import _merged_raw_values

        line = row(10, 9, "管材类", "支撑管", length_value="500", total_consumption="10", branch_count="6")
        missing, _, _ = split(section("管材类", line))
        shortage, _, _ = self.pipes("5")
        for plans in (missing, shortage):
            pipe = material(plans["a"])
            data = {"purchase_allowance_custom_bar_count": None, "purchase_allowance_mode": "",
                    "purchase_allowance_rule": "", "tube_cut_piece_count": "2"}
            pipe.raw_values = _merged_raw_values(pipe.raw_values, data, "PROFILE", "管材类", {})
            apply_line_quantities(pipe, 5, recalculate_pipe=True)
            self.assertTrue(pipe.raw_values["workbook_pipe_allocation_pending"])
            self.assertTrue(pipe.raw_values["workbook_pipe_fixed_quantity"])
            self.assertIsNone(_source_quantity(pipe, None)[0])
            data.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                        purchase_allowance_custom_bar_count=0)
            resolved = _merged_raw_values(pipe.raw_values, data, "PROFILE", "管材类", {})
            self.assertNotIn("workbook_pipe_allocation_pending", resolved)
            self.assertNotIn("workbook_pipe_fixed_quantity", resolved)

    def test_pipe_shortage_stays_unallocated_and_satisfies_snapshot_constraint(self):
        plans, _, common = self.pipes("5")
        self.assertIn("分款基础 6 根", common[0]["review"])
        for plan in plans.values():
            line = material(plan)
            self.assertTrue(all(getattr(line, name) is None for name in PIPE_FIELDS))
            self.assertEqual((line.length_value, line.raw_values["tube_cut_piece_count"]), ("500", "2"))
            self.assertTrue(line.raw_values["workbook_pipe_allocation_pending"])
            self.assertIsNone(_source_quantity(line, None)[0])
