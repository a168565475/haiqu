"""不使用测试库，只有匿名的数量关系和合成的格址。"""
from copy import deepcopy
from decimal import Decimal
import json

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.boms.import_plan import build_import_plan


def row(cell="D10", **values):
    return {"sheet": "用料", "cell": cell, "source_text": "配件原文", "category": "五金件",
            "name": "配件", "unit": "件", "supply": "自购", "quantity": {"per_unit": 1}, **values}


def auxiliary(cell="D10", **values):
    # 采购分配、批次和换算在保留四个数量字段的分区上验证。
    return row(cell, category="辅料类", **values)


def task(*rows, counts=(200,), **extra):
    return {"task": "示例", "products": [{"id": str(i), "quantity": n} for i, n in enumerate(counts)],
            "rows": list(rows), **extra}


def pipe(cell, stock, applies_to, **quantity):
    return row(cell, category="管材类", name="管", unit="支", applies_to=applies_to,
               pipe={"source_inventory_material_id": stock, "pieces_per_bar": 1,
                     "cutting_length_mm": 5000, "source_raw_bar_length_m": "5.1"},
               quantity={"per_unit": 1, **quantity})


class ImportPlanTests(SimpleTestCase):
    def test_shared_frame_is_purchased_once(self):
        data = task(auxiliary(scope="ALL", name="椅架", quantity={"per_unit": 1, "net_total": 1500,
                                                           "purchase_total": 1500}), counts=(750, 750))
        original = deepcopy(data)
        plan = build_import_plan(data)
        self.assertEqual(plan["questions"], [])
        self.assertEqual([r["net_total"] for r in plan["lines"]], ["750", "750"])
        self.assertEqual([(p["order_quantity"], p["purchase_total"]) for p in plan["purchases"]], [(1500, "1500")])
        self.assertTrue(all("purchase_total" not in r for r in plan["lines"]))
        self.assertEqual(data, original)
        json.dumps(plan)

    def test_bar_count_is_not_meters_and_explicit_allowance_is_not_added_again(self):
        item = row(unit="支", category="管材类", quantity={"per_unit": 2, "net_total": 400, "purchase_total": 210},
                   pipe={"cutting_length_mm": 3130, "pieces_per_bar": 2,
                         "headers": {"J": "总耗", "M": "原材料长度(M)", "Q": "支数"},
                         "raw_values": {"J": "400", "M": "6.31", "N": "切", "O": "2", "P": "支", "Q": "210"},
                         "source_formulas": {"Q": "=J10/O10*1.05"}}, purchase_cell="Q10")
        plan = build_import_plan(task(item))
        self.assertEqual(plan["questions"], [])
        self.assertEqual(plan["sources"][0]["quantity"]["purchase_total"], 210)
        purchase, = plan["purchases"]
        self.assertEqual((purchase["base_bars"], purchase["credited_bars"], purchase["bar_count"]), (200, 10, 210))
        self.assertEqual(purchase["formula"], "210 支 × 6.31 米/支 = 1325.10 米")
        self.assertEqual((plan["lines"][0]["unit"], plan["lines"][0]["net_total"]), ("切段", "400"))
        item["quantity"]["purchase_total"] = 200
        conflict = build_import_plan(task(item))
        self.assertFalse(conflict["purchases"])
        self.assertEqual(conflict["questions"][0]["code"], "PIPE_INPUT")

    def test_sixteen_external_rows_keep_manufacturing_and_explicit_zero(self):
        rows = [auxiliary(f"D{i+1}", supply="外供", applies_to=[str(i // 4)],
                    quantity={"per_unit": "2", "purchase_per_unit": 0, "purchase_total": "0"}) for i in range(16)]
        plan = build_import_plan(task(*rows, counts=(10, 20, 30, 40)))
        self.assertEqual(len(plan["lines"]), 16)
        self.assertEqual(plan["questions"], [])
        self.assertFalse(plan["purchases"])
        self.assertTrue(all(r["purchase_required"] is False for r in plan["lines"]))
        self.assertTrue(all(r["purchase_per_unit"] == "0" for r in plan["lines"]))
        self.assertEqual([r["net_total"] for r in plan["lines"]][::4], ["20", "40", "60", "80"])
        self.assertTrue(all(r["quantity"]["purchase_per_unit"] == 0 for r in plan["sources"]))
        customer = build_import_plan(task(row(supply="客供", quantity={"per_unit": 1, "purchase_total": 200})))
        self.assertFalse(customer["purchases"])
        self.assertEqual(customer["sources"][0]["quantity"]["purchase_total"], 200)

    def test_each_color_receives_only_its_batches(self):
        data = task(auxiliary(scope="ALL", quantity={"per_unit": 2, "purchase_total": 800}), counts=(200, 200),
                    delivery_batches=[{"id": "A", "quantity": 200, "note": "卡其色"},
                                      {"id": "B", "quantity": 80, "note": "色卡#23号银灰色"},
                                      {"id": "C", "quantity": 120, "note": "银灰色"}])
        for p, color in zip(data["products"], ["卡其色", "银灰色"]):
            p["variant"] = color
        plan = build_import_plan(data)
        self.assertEqual([p["batch_quantity"] for p in plan["products"]], ["200", "200"])
        self.assertEqual(plan["lines"][1]["batch_usage"], [{"batch_id": "B", "net_total": "160"},
                                                           {"batch_id": "C", "net_total": "240"}])
        self.assertEqual(len(plan["purchases"]), 1)
        data["delivery_batches"][-1]["note"] = "待确认"
        plan = build_import_plan(data)
        self.assertTrue(all(p["batch_quantity"] is None for p in plan["products"]))
        self.assertTrue(all(r["batch_usage"] is None for r in plan["lines"]))
        self.assertEqual({q["code"] for q in plan["questions"]}, {"BATCH_UNALLOCATED"})

    def test_sales_batch_uses_allocations_not_an_equal_split(self):
        data = task(row(scope="ALL", supply="客供"), counts=(110, 290), sales_order_delivery_batch_id="b",
                    delivery_batches=[{"id": "b", "quantity": 400}])
        for p in data["products"]:
            p["sales_order_delivery_batch_line_id"] = p["id"]
        self.assertEqual([p["batch_quantity"] for p in build_import_plan(data)["products"]], ["110", "290"])

    def test_total_only_and_missing_scope_never_split_equally(self):
        data = task(row(), row("D11", applies_to=["wrong"]), row("D12", scope="ALL",
                    quantity={"net_total": 300, "purchase_total": 300}), counts=(100, 200))
        plan = build_import_plan(data)
        self.assertFalse(plan["purchases"])
        self.assertEqual([(r["cell"], r["net_total"]) for r in plan["lines"]], [("D12", None), ("D12", None)])
        self.assertEqual([(q["cell"], q["code"]) for q in plan["questions"][:3]],
                         [("D10", "SCOPE_UNKNOWN"), ("D11", "SCOPE_UNKNOWN"), ("D12", "USAGE_SCOPE")])

    def test_purchase_subset_respects_actual_color_quantities(self):
        plan = build_import_plan(task(auxiliary(applies_to=["0", "2"], product_quantities={"0": 100, "2": 120},
                                          quantity={"per_unit": "0.5", "net_total": 110, "purchase_total": 110}),
                                      counts=(300, 300, 1020)))
        self.assertEqual([r["net_total"] for r in plan["lines"]], ["50", "60"])
        self.assertEqual(plan["purchases"][0]["order_quantity"], 220)

    def test_merged_purchase_cell_is_not_an_instruction_to_merge_other_cells(self):
        shared = dict(category="辅料类", purchase_cell="Q10", quantity={"per_unit": 1, "purchase_total": 400})
        data = task(row("D10", **shared), row("D11", **shared), row("D12", **{**shared, "purchase_cell": "Q12"}))
        self.assertEqual([r["source_indices"] for r in build_import_plan(data)["purchases"]], [[0, 1], [2]])
        data["rows"][1]["quantity"] = {"per_unit": 1, "purchase_total": 450}
        plan = build_import_plan(data)
        self.assertEqual([r["cell"] for r in plan["purchases"]], ["Q12"])
        self.assertEqual(plan["questions"][0]["code"], "PURCHASE_CONFLICT")

    def test_zero_blank_and_missing_supply_are_distinct(self):
        data = task(auxiliary(quantity={"per_unit": 1, "purchase_total": 0}),
                    auxiliary("D11", quantity={"per_unit": 1, "purchase_total": ""}), auxiliary("D12", supply="待核"))
        plan = build_import_plan(data)
        self.assertEqual([p["purchase_total"] for p in plan["purchases"]], ["0"])
        self.assertEqual([r["purchase_required"] for r in plan["lines"]], [True, True, None])
        self.assertEqual({q["code"] for q in plan["questions"]}, {"PURCHASE_MISSING", "SUPPLY_UNKNOWN"})

    def test_yards_and_sets_keep_original_values_and_equations(self):
        plan = build_import_plan(task(auxiliary(unit="码", quantity={"per_unit": "0.25", "purchase_total": "50.00"}),
            auxiliary("D11", unit="套", target_unit="件", pieces_per_set=3, quantity={"per_unit": 1, "purchase_total": 200}),
            auxiliary("D12", unit="件", target_unit="套", pieces_per_set=2, quantity={"per_unit": 2, "purchase_total": 400})))
        self.assertEqual([p["purchase_total"] for p in plan["purchases"]], ["45.72", "600", "200"])
        self.assertEqual(plan["lines"][0]["per_unit"], "0.2286")
        self.assertIn("0.9144", plan["purchases"][0]["formula"])
        self.assertEqual(plan["sources"][0]["quantity"]["purchase_total"], "50.00")

    def test_each_pipe_uses_last_actual_product_and_credits_existing_allowance(self):
        rows = [pipe("D10", "A", ["0"], purchase_total=303), pipe("D11", "A", ["1", "2"]),
                pipe("D12", "B", ["0", "1", "2", "3"])]
        plan = build_import_plan(task(*rows, counts=(300,) * 4))
        self.assertEqual(plan["questions"], [])
        fixed, first, second = plan["purchases"]
        self.assertEqual(fixed["credited_bars"], 3)
        self.assertEqual([(p["allowance_product_id"], p["suggested_extra_bars"]) for p in (first, second)],
                         [("2", 5), ("3", 12)])
        self.assertEqual(sum(p["bar_count"] for p in plan["purchases"]), 2120)
        self.assertTrue(first["requires_confirmation"])

    def test_bad_length_or_missing_identity_cannot_produce_auto_allowance(self):
        a, b = pipe("D10", "A", ["0"]), pipe("D11", "B", ["0"])
        a["pipe"]["source_raw_bar_length_m"] = "4.999"
        del b["pipe"]["source_inventory_material_id"]
        plan = build_import_plan(task(a, b))
        self.assertFalse(plan["purchases"])
        self.assertEqual([q["code"] for q in plan["questions"]], ["PIPE_INPUT", "PIPE_INPUT"])

    def test_unresolved_later_pipe_does_not_move_its_allowance_to_an_earlier_product(self):
        a = pipe("D10", "A", ["0"])
        b = pipe("D11", "A", ["missing"])
        c = pipe("D12", "B", ["1"])
        plan = build_import_plan(task(a, b, c, counts=(200, 300)))
        self.assertEqual([(p["cell"], p["bar_count"]) for p in plan["purchases"]], [("D12", 305)])
        self.assertEqual({q["code"] for q in plan["questions"]}, {"SCOPE_UNKNOWN", "PIPE_ALLOWANCE"})

    def test_fractional_source_bars_round_once_for_both_uses_and_zero_stays_zero(self):
        data = task(row(unit="根", category="管材类", scope="ALL", quantity={"per_unit": 6, "net_total": 9000,
                        "purchase_total": "568.125", "purchase_per_unit": "0.4"},
                        pipe={"pieces_per_bar": 16, "cutting_length_mm": 390, "source_raw_bar_length_m": "6.29"}),
                    counts=(750, 750))
        p, = build_import_plan(data)["purchases"]
        self.assertEqual((p["bar_count"], p["purchase_total"], p["purchase_per_unit"]), (569, "3579.01", "2.516"))
        data["rows"][0]["quantity"].update(purchase_total=0, purchase_per_unit=0)
        zero, = build_import_plan(data)["purchases"]
        self.assertEqual((zero["bar_count"], zero["purchase_total"], zero["purchase_per_unit"]), (0, "0.00", "0"))

    def test_missing_conversion_inputs_and_conflicting_usage_hold_purchase(self):
        rows = [row(unit="支", category="管材类", quantity={"purchase_total": 210, "per_unit": 2}),
                row("D11", target_unit="套", quantity={"purchase_total": 30, "per_unit": 2}),
                row("D12", quantity={"per_unit": 2, "net_total": 0, "purchase_total": 400})]
        plan = build_import_plan(task(*rows))
        self.assertFalse(plan["purchases"])
        self.assertTrue({"PIPE_INPUT", "UNIT_CONVERSION", "USAGE_CONFLICT"} <= {q["code"] for q in plan["questions"]})
        self.assertEqual(plan["sources"][2]["quantity"]["net_total"], 0)

    def test_split_items_in_one_cell_but_a_shared_purchase_reference_counts_once(self):
        args = dict(category="辅料类", quantity={"per_unit": 1, "purchase_total": 400})
        data = task(row(item_key="A", **args), row(item_key="B", **args))
        self.assertEqual(len(build_import_plan(data)["purchases"]), 2)
        for r in data["rows"]:
            r["purchase_cell"] = "Q10"
        plan = build_import_plan(data)
        self.assertEqual(len(plan["lines"]), 2)
        self.assertEqual(len(plan["purchases"]), 1)
        data["rows"][1]["item_key"] = "A"
        duplicate = build_import_plan(data)
        self.assertFalse(duplicate["purchases"])
        self.assertEqual(duplicate["questions"][0]["code"], "DUPLICATE_ROW")

    def test_hardware_standard_and_estimate_keep_different_methods(self):
        items = [row(f"D{i}", name="铆钉", material="钢", specification=f"Φ5×{length}",
                     hardware_weight_input={"kind": "RIVET_GB873_STEEL"}, quantity={"per_unit": 2, "purchase_total": 400})
                 for i, length in enumerate([30, 53], 1)]
        plan = build_import_plan(task(*items))
        results = [r["hardware_weight"] for r in plan["lines"]]
        self.assertEqual([v["calculation_snapshot"]["method"] for v in results],
                         ["STANDARD_TABLE", "RIVET_GEOMETRY_ESTIMATE"])
        self.assertEqual(Decimal(results[0]["unit_material_weight_kg"]), Decimal("0.00467"))

    def test_auto_weight_requires_a_supported_standard_and_consistent_material(self):
        common = dict(material="钢", quantity={"per_unit": 1, "purchase_total": 200})
        data = task(row(name="GB/T 873 铆钉", specification="Φ5×30", **common),
                    row("D11", name="平垫片", specification="M6", **common),
                    row("D12", name="铆钉", specification="Φ5×30", **common),
                    row("D13", name="铆钉", specification="Φ5×30", **common,
                        hardware_weight_input={"kind": "RIVET_GB873_STEEL", "material": "铝"}))
        plan = build_import_plan(data)
        self.assertEqual([r["hardware_weight"]["calculation_snapshot"]["method"] for r in plan["lines"][:2]],
                         ["STANDARD_TABLE", "ANNULAR_VOLUME"])
        self.assertTrue(all("hardware_weight" not in r for r in plan["lines"][2:]))
        self.assertEqual([(q["cell"], q["code"]) for q in plan["questions"]],
                         [("D12", "WEIGHT_KIND"), ("D13", "WEIGHT_INPUT")])

    def test_weight_checks_require_hardware_and_exclude_nonmetal_washers(self):
        common = {"quantity": {"per_unit": 1, "purchase_total": 200}}
        data = task(
            row(name="塑料垫片", category="塑料件类", **common),
            row("D11", name="平垫片", category="辅料类", specification="M6", **common),
            row("D12", name="垫片", material="尼龙", **common),
            row("D13", name="平垫", material="pe", specification="M6", **common),
            row("D14", name="垫片", specification="大号/PP/黑色", **common),
            row("D15", name="抽芯铆钉", category="五金件", **common),
            row("D16", name="铁垫片", category="HARDWARE", material="Q235", **common),
            row("D17", name="垫片", material="钢", **common),
        )
        plan = build_import_plan(data)
        self.assertEqual([(q["cell"], q["code"]) for q in plan["questions"]],
                         [("D15", "WEIGHT_KIND"), ("D16", "WEIGHT_KIND"), ("D17", "WEIGHT_KIND")])
        self.assertEqual(len(plan["lines"]), 8)
        self.assertTrue(all("hardware_weight" not in line for line in plan["lines"]))

    def test_explicit_hardware_weight_cannot_override_a_plastic_section_or_material(self):
        common = {"name": "平垫片", "specification": "M6", "quantity": {"per_unit": 1, "purchase_total": 200},
                  "hardware_weight_input": {"kind": "PLAIN_WASHER", "material": "钢"}}
        plan = build_import_plan(task(row(category="塑料件类", **common), row("D11", material="POM", **common)))
        self.assertEqual([(q["cell"], q["code"]) for q in plan["questions"]],
                         [("D10", "WEIGHT_INPUT"), ("D11", "WEIGHT_INPUT")])
        self.assertTrue(all("hardware_weight" not in line for line in plan["lines"]))

    def test_invalid_cell_quantity_and_duplicate_id_rejected(self):
        for item in [row(""), row("XFE11"), row("D0"), row(source_row=11), row(quantity={"per_unit": -2}),
                     row(quantity={"per_unit": True}), row(quantity={"purchase_totla": 2})]:
            with self.subTest(item=item), self.assertRaises(ValidationError):
                build_import_plan(task(item))
        data = task(row(), counts=(10, 20))
        data["products"][1]["id"] = "0"
        with self.assertRaises(ValidationError):
            build_import_plan(data)
