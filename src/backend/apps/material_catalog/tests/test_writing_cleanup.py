"""旧写法清理的试跑：只列清单，不改数据。"""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.boms.models import BomLine
from apps.material_catalog.models import MaterialAttributeValue, MaterialCatalog
from apps.material_catalog.writing_cleanup import (
    CHARACTERS, COLORS, DIAMETERS, DUPLICATES, MULTIPLY, build_plan, rewritten, selections,
)
from apps.procurement.tests.test_multi_product_purchase import MultiProductPurchaseFixture


class SnapshotTests(SimpleTestCase):
    def test_every_nested_selection_is_found_and_only_the_listed_text_changes(self):
        selected = {"catalog_id": "c1", "attributes": {"specification": "Φ5*8", "material": "铁"}, "display_name": "铆钉 / Φ5*8 / 个"}
        value = {"lines": [{"material_selection_snapshot": selected, "quantity": 3}], "source": {"fabric": {**selected, "catalog_id": "c2"}}}
        self.assertEqual(len(list(selections(value))), 2)
        result = rewritten(value, {("c1", "specification", "Φ5*8"): "∅5*8"})
        changed = result["lines"][0]["material_selection_snapshot"]
        self.assertEqual((changed["attributes"], changed["display_name"]),
                         ({"specification": "∅5*8", "material": "铁"}, "铆钉 / ∅5*8 / 个"))
        self.assertEqual(result["source"], value["source"], "别的品名写法一样也不动")
        self.assertEqual(selected["attributes"]["specification"], "Φ5*8", "原数据不能被改到")


class PlanTests(MultiProductPurchaseFixture, TestCase):
    """夹具里两张 BOM 都用“十字螺钉”，规格写成 5×33。"""

    def option(self, value, catalog=None, key="specification", **values):
        return MaterialAttributeValue.objects.create(catalog=catalog or self.hardware, scope="BASE", field_key=key, value=value, **values)

    def rows(self):
        return {row["before"]: row for row in build_plan()["rows"] if row["name"] == self.hardware.name}

    def test_each_option_lands_in_its_batch_with_the_documents_using_it(self):
        self.option("Ф5*8")
        self.option("孔距（61）")
        self.option("绿色（7771c）", key="color")
        self.option("5*40")
        rows = self.rows()
        self.assertEqual({before: (row["batch"], row["after"]) for before, row in rows.items()}, {
            "5×33": (MULTIPLY, "5*33"), "Ф5*8": (DIAMETERS, "∅5*8"), "孔距（61）": (CHARACTERS, "孔距(61)"),
            "绿色（7771c）": (COLORS, "绿色(7771c)")})
        self.assertEqual((rows["5×33"]["boms"], len(rows["5×33"]["uses"]["boms.BomLine"])), (2, 2))

    def test_duplicates_keep_the_one_in_use_and_only_the_writing_differs(self):
        self.option("5*33")
        row = self.rows()["5×33"]
        self.assertEqual((row["batch"], row["after"], row["note"]), (DUPLICATES, "5*33", "留下，改写法"))
        other = self.rows()["5*33"]
        self.assertEqual((other["after"], other["note"]), ("5*33", "合并到"))

    def test_retired_option_counts_only_while_a_document_uses_it(self):
        self.option("Ф9*9", archived_at=self.hardware.created_at)
        MaterialCatalog.objects.filter(pk=self.hardware.pk).update(archived_at=self.hardware.created_at)
        rows = self.rows()
        self.assertEqual(list(rows), ["5×33"])
        self.assertIn("已停用", rows["5×33"]["note"])

    def test_rows_that_would_become_the_same_are_reported(self):
        line = self.red_screw
        BomLine.objects.create(section=line.section, line_number=9, part_name=line.part_name, category=line.category, unit=line.unit,
                               budget_quantity="1", material_catalog=line.material_catalog, material_selection_snapshot={
                                   **line.material_selection_snapshot, "attributes": {"specification": "5*33"}})
        clashes = build_plan()["clashes"]
        self.assertEqual(len(clashes["同一张 BOM 里两行会变成一样"]), 1)
        self.assertEqual(clashes["两条库存会变成一条"], [])

    def test_command_changes_nothing_and_gives_the_same_fingerprint_twice(self):
        before = list(MaterialAttributeValue.objects.order_by("pk").values()), list(BomLine.objects.order_by("pk").values())
        outputs = []
        for _ in range(2):
            outputs.append(StringIO())
            call_command("normalize_material_writing", stdout=outputs[-1])
        self.assertEqual(outputs[0].getvalue(), outputs[1].getvalue())
        self.assertIn("没有改任何数据", outputs[0].getvalue())
        self.assertEqual(before, (list(MaterialAttributeValue.objects.order_by("pk").values()), list(BomLine.objects.order_by("pk").values())))
