"""从原格读到目录候选。尺寸、切长和采购量各自独立。"""
from django.test import SimpleTestCase

from ..mcp.specifications import compare_specification
from ..mcp.workbooks import _catalog_rows
from ..tube_dimensions import read_tube_dimensions
from .test_catalog_specifications import candidate
from .test_mcp_workbook_review import sheet


def tube_cells(*values):
    result = {"A6": "型材清单", "A7": "序号", "B7": "类别", "C7": "材质", "D7": "配件名称",
              "E7": "规格/厚度（MM）", "A8": 1, "B8": "型材", "C8": "铁", "D8": "支撑管"}
    columns = [(None, v) for v in values] + [
        ("长度(MM)", 500), ("单耗", 2), ("总耗", 20), ("单位", "PCS"), ("材料硬度", "硬管"),
        ("原材料长度(M)", 2.1), (None, "切"), (None, 4), (None, "支"), ("支数", 10)]
    for i, (header, value) in enumerate(columns, start=4):
        if header:
            result[chr(65 + i) + "7"] = header
        if value:
            result[chr(65 + i) + "8"] = value
    return result


class TubeDimensionTests(SimpleTestCase):
    def test_same_column_and_split_columns(self):
        for values, shape, size, wall, ref in (
            (("25*25*0.7",), "方管", "25*25", "0.7", "E8"),
            (("25×1.7mm",), "圆管", "25", "1.7", "E8"),
            (("Φ", "25*25", "0.6"), "方管", "25*25", "0.6", "G8"),
            (("Φ", "25", "25", "1.1"), "方管", "25*25", "1.1", "H8"),
            (("16", "0.6"), "圆管", "16", "0.6", "F8"),
            (("Φ", "22", "厚1.8毫米"), "圆管", "22", "1.8", "G8"),
        ):
            with self.subTest(values=values):
                page = sheet("用料", tube_cells(*values))
                src = _catalog_rows({"date1904": False, "name": "例.xlsx"}, page, {})["D8"]
                self.assertEqual(src["unit"], "支", src)
                geo = src["tube_dimensions"]
                self.assertEqual((geo["shape"], geo["section_size"], geo["thickness"],
                                  geo["thickness_cell"]), (shape, size, wall, ref))
                self.assertNotIn("500", src["specification"])
                self.assertIn(ref, src["source_text"])

    def test_ambiguous_dimensions_are_not_a_wall(self):
        for values in (("25*25",), ("28*14", "23", "0.9"), ("25", "500"), ("25*0",),
                       ("25×1.8cm",), ("25*1.8*500",), ("方管25*1",),
                       ("25*25*1/镀锌",), ("Φ25×0.7或0.8",), ("厚度25×1.8",)):
            self.assertIsNone(read_tube_dimensions(dict(enumerate(values))), values)
        unclear = read_tube_dimensions({"E": "25*14*1"})
        self.assertEqual((unclear.shape, unclear.sides, unclear.wall), ("", ("25", "14"), "1"))
        flat = read_tube_dimensions({"F": "扁管28×14×0.8"})
        self.assertEqual((flat.shape, flat.sides, flat.wall), ("扁管", ("28", "14"), "0.8"))

    def test_different_unit_or_missing_shape_is_never_auto_created(self):
        for heading, raw in (("规格/厚度（cm）", "25*1.8"), ("规格/厚度（mm）", "35×25×1.1"),
                             ("规格/厚度（mm）", "28×14")):
            values = {**tube_cells(raw), "E7": heading}
            src = _catalog_rows({"date1904": False, "name": "例.xlsx"}, sheet("用料", values), {})["D8"]
            self.assertNotIn("tube_dimensions", src)

    def test_complete_dimensions_bind_only_with_correct_parent_and_wall(self):
        tube = candidate(("shape", "方管"), ("section_size", "25*25"), ("thickness", "0.70"),
                         ("shape", "圆管"), ("section_size", "25"), ("thickness", "1.7"), category="TUBE")
        tube["values"][1]["parent_id"] = "0"
        tube["values"][4]["parent_id"] = "3"
        for query, size, wall in (("25*25*0.7", "25*25", "0.70"), ("25×1.7", "25", "1.7")):
            match, = compare_specification(query, tube)["options"]
            self.assertEqual((match["section_size"], match["thickness"]), (size, wall))
        for query in ("25*25", "25*1.8", "25*1.7cm", "25*25*0.7*200", "M25*1.7"):
            self.assertFalse(compare_specification(query, tube)["options"])
