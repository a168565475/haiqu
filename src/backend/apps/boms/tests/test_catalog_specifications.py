"""合成目录选项，避免规格简写吞掉材质、方向、单位或不确定项。"""
from django.test import SimpleTestCase

from ..mcp.specifications import compare_specification, parse_specification


def candidate(*options, category="HARDWARE"):
    return {"category_key": category, "values": [
        {"id": str(i), "field_key": field, "value": value} for i, (field, value) in enumerate(options)
    ]}


class SpecificationTests(SimpleTestCase):
    def test_circular_size_is_bound_to_its_shape_and_wall(self):
        tube = candidate(("shape", "圆管"), ("shape", "扁管"), ("section_size", "∅22"),
                         ("thickness", "1.00"), ("material", "钢"), category="TUBE")
        section = tube["values"][2]
        section["parent_id"] = "0"
        for text in ("Φ22×1.0", "22*1.0mm", "22x1", "Ф２２Ｘ１毫米"):
            hit = compare_specification(text, tube)
            self.assertEqual(hit["status"], "equivalent")
            self.assertEqual(hit["parsed"]["dimensions"], ["22", "1"])
            self.assertEqual(hit["options"], [{"shape": "圆管", "section_size": "∅22", "thickness": "1.00"}])
        self.assertEqual(compare_specification("22x1/钢", tube)["options"][0]["material"], "钢")
        for text in ("22x1.1", "22x1cm", "22x1/铝", "扁管22x1", "M22x1", "1*22"):
            self.assertFalse(compare_specification(text, tube)["options"])
        section["parent_id"] = "1"
        self.assertEqual(compare_specification("22x1", tube)["status"], "mismatch")

    def test_distinguish_dimensions_metric_denier_division_and_units(self):
        for left, right, expected in (
            ("5*12", "M5*12", False), ("M5×12", "M5*12mm", True),
            ("5/9×0.8", "5*9*0.8", False), ("5/9×0.8", "5/9*0.80", True),
            ("300×600D", "300x600", False), ("300×600D", "300*600d", True),
            ("2.5cm", "25 毫米", True), ("2.5cm", "2.5mm", False),
            ("内径8", "外径8", False), ("厚度12", "12宽", False),
        ):
            with self.subTest(left=left, right=right):
                result = compare_specification(left, candidate(("specification", right)))
                self.assertEqual(bool(result["options"]), expected)
                self.assertTrue(result["reason"])
        self.assertFalse(compare_specification("2.5cm", candidate(("width", "25"), category="AUXILIARY"))["options"])
        for text in ("0*22", "22x", "1/2", "x22", "2*3*4*5*6", "4×5（左右）", "5e8"):
            self.assertIsNone(parse_specification(text))

    def test_preserve_catalog_spelling_and_require_one_unambiguous_result(self):
        row = candidate(("specification", "M5*12"), ("color", "蓝白锌"), ("material", "铁"))
        hit = compare_specification("M5×12.0/铁/蓝白锌", row)
        self.assertEqual(hit["options"], [{"specification": "M5*12", "material": "铁", "color": "蓝白锌"}])
        self.assertEqual(compare_specification("M5*12/白锌", row)["status"], "unparsed")
        row["values"].append({"field_key": "specification", "value": "M5*12.00"})
        self.assertEqual(compare_specification("M5×12", row)["status"], "ambiguous")
        self.assertEqual(compare_specification("M5*12", row)["status"], "exact")
        row["values"][1]["selectable"] = False
        self.assertFalse(compare_specification("M5*12/蓝白锌", row)["options"])
        row["values"].append({"field_key": "material", "value": "蓝白锌"})
        row["values"][1]["selectable"] = True
        self.assertFalse(compare_specification("M5*12/蓝白锌", row)["options"])

    def test_generic_dimensions_cannot_erase_shape_or_material(self):
        cap = candidate(("tube_size", "16"), category="PLASTIC")
        self.assertTrue(compare_specification("配16mm", cap)["options"])
        self.assertFalse(compare_specification("圆管16mm", cap)["options"])
        tape = candidate(("specification", "25mm"), category="AUXILIARY")
        for text in ("25mm/黑色/丙纶", "25mm宽加密/黑色/75CM", "25mm/涤纶"):
            self.assertFalse(compare_specification(text, tape)["options"])
