"""旧写法清理：试跑只列清单；执行按批改完并自己核对，不对就整笔撤回。"""
from io import StringIO
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.boms.confirmations import compare_contents, confirmation_content
from apps.boms.models import BomAttributeAlias, BomConfirmation, BomLine
from apps.inventory.models import MaterialInboundLine, PublicStockBalance
from apps.material_catalog import writing_apply
from apps.material_catalog.models import MaterialAttributeValue, MaterialCatalog
from apps.material_catalog.writing_cleanup import (
    CHARACTERS, COLORS, DIAMETERS, DUPLICATES, MULTIPLY, NAMES, TUBES, BARE, build_plan, rewritten, selections,
)
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseGroupLine, PurchaseOrderLine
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

    def test_display_name_changes_by_position_not_by_text(self):
        selected = {"catalog_id": "c1", "name": "2号魔术贴", "attributes": {"width": "2", "specification": "2"}, "unit_name": "米",
                    "display_name": "2号魔术贴 / 2 / 2 / 米"}
        self.assertEqual(rewritten(selected, {("c1", "specification", "2"): "2.0"})["display_name"], "2号魔术贴 / 2 / 2.0 / 米")

    def test_texts_saved_beside_the_selection_follow_but_quantities_do_not(self):
        line = {"material_selection_snapshot": {"catalog_id": "c1", "attributes": {"specification": "2"}}, "specification": "2",
                "material_attributes_snapshot": {"fields": [{"key": "specification", "value": "2"}, {"key": "material", "value": "2"}]},
                "required_quantity": "2", "product_specification_snapshot": "2",
                "raw_values": {"hardware_weight_input": {"specification": "2", "length": "2"}}}
        result = rewritten(line, {("c1", "specification", "2"): "2.0"})
        self.assertEqual((result["specification"], result["required_quantity"], result["product_specification_snapshot"]), ("2.0", "2", "2"))
        self.assertEqual([row["value"] for row in result["material_attributes_snapshot"]["fields"]], ["2.0", "2"])
        self.assertEqual(result["raw_values"]["hardware_weight_input"], {"specification": "2.0", "length": "2"})

    def test_unfinished_line_keeps_the_catalog_beside_its_selection(self):
        stored = {"unfinished_input": {"material_catalog_id": "c1", "material_selection": {"attributes": {"specification": "5×33"}}}}
        self.assertEqual([item["catalog_id"] for item in selections(stored)], ["c1"])
        result = rewritten(stored, {("c1", "specification", "5×33"): "5*33"})
        self.assertEqual(result["unfinished_input"]["material_selection"], {"attributes": {"specification": "5*33"}})

    def test_name_and_repeated_attribute(self):
        line = {"part_name": "Ф19圆管管套", "part_name_snapshot": "别的部位", "material_selection_snapshot": {
            "catalog_id": "c1", "name": "Ф19圆管管套", "attributes": {"tube_size": "19", "specification": "配19圆管"}, "unit_name": "个",
            "display_name": "Ф19圆管管套 / 19 / 配19圆管 / 个"}}
        result = rewritten(line, {("c1", "", "Ф19圆管管套"): "∅19圆管管套", ("c1", "specification", "配19圆管"): "配∅19圆管", ("c1", "tube_size", "19"): None})
        self.assertEqual((result["part_name"], result["part_name_snapshot"]), ("∅19圆管管套", "别的部位"))
        self.assertEqual(result["material_selection_snapshot"], {"catalog_id": "c1", "name": "∅19圆管管套", "unit_name": "个",
            "attributes": {"specification": "配∅19圆管"}, "display_name": "∅19圆管管套 / 配∅19圆管 / 个"})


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

    def test_names_and_tube_writing_have_their_own_batches(self):
        self.option("配19圆管")
        self.option("配Φ16圆管")
        MaterialCatalog.objects.filter(pk=self.hardware.pk).update(name="Ф19圆管管套")
        rows = {row["before"]: (row["batch"], row["after"]) for row in build_plan()["rows"] if row["catalog_id"] == str(self.hardware.pk)}
        self.assertEqual(rows, {"5×33": (MULTIPLY, "5*33"), "配19圆管": (TUBES, "配∅19圆管"), "配Φ16圆管": (DIAMETERS, "配∅16圆管"),
                                "Ф19圆管管套": (NAMES, "∅19圆管管套")})
        MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name="∅19圆管管套")
        self.assertEqual(len(build_plan()["clashes"]["两个品名会变成一样"]), 1)

    def test_bare_tube_size_joins_the_full_writing_but_other_numbers_stay(self):
        ring = MaterialCatalog.objects.create(category_key="PLASTIC", template_key="PLASTIC", name="皮圈塑件")
        cup = MaterialCatalog.objects.create(category_key="PLASTIC", template_key="PLASTIC", name="马蹄椅杯圈")
        for value in ("16", "配Φ16圆管", "Φ22", "17"):
            self.option(value, catalog=ring)
        self.option("16", catalog=cup)
        self.option("16")
        plan = build_plan()
        self.assertEqual({(row["name"], row["before"]): (row["batch"], row["after"]) for row in plan["rows"] if row["before"] != "5×33"}, {
            ("皮圈塑件", "16"): (DUPLICATES, "配∅16圆管"), ("皮圈塑件", "配Φ16圆管"): (DUPLICATES, "配∅16圆管"),
            ("皮圈塑件", "Φ22"): (BARE, "配∅22圆管")})
        self.assertEqual({(row["name"], row["value"]) for row in plan["bare_numbers"]}, {("皮圈塑件", "17"), ("马蹄椅杯圈", "16")})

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


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class ApplyTests(MultiProductPurchaseFixture, APITestCase):
    """下过单、收过一部分货以后再清理：只有写法变，货还记在原来那条库存上。"""

    def setUp(self):
        super().setUp()
        admin = get_user_model().objects.create_superuser(username="writing_admin", password="WritingTest123!", email="")
        Employee.objects.create(user=admin, employee_code="WRITING", display_name="清理经办人")
        self.create_group()
        self.order = self.batch("1000")
        self.receive(self.order, "400")

    def run_command(self, batches="1234", fingerprint=None):
        output = StringIO()
        call_command("normalize_material_writing", "--apply", "--batches", batches, "--operator", "WRITING",
                     "--fingerprint", fingerprint or build_plan()["fingerprint"], stdout=output)
        return output.getvalue()

    def state(self):
        return [list(model.objects.order_by("pk").values()) for model in (
            MaterialAttributeValue, BomLine, PurchaseGroupLine, PurchaseOrderLine, MaterialInboundLine, PublicStockBalance)]

    def test_everything_is_rewritten_and_the_rest_arrives_on_the_same_stock(self):
        balance = PublicStockBalance.objects.get(material_catalog=self.hardware)
        terms = PurchaseGroupLine.objects.get(pk=self.line_id).order_terms
        self.run_command()
        self.red_screw.refresh_from_db()
        self.assertEqual(self.red_screw.material_selection_snapshot["attributes"], {"specification": "5*33"})
        self.assertNotIn("5×33", str(self.state()))
        moved = PublicStockBalance.objects.get(material_catalog=self.hardware)
        self.assertEqual((moved.pk, moved.quantity), (balance.pk, balance.quantity))
        self.assertNotEqual(moved.identity_key, balance.identity_key)
        self.assertEqual(PurchaseGroupLine.objects.get(pk=self.line_id).order_terms, terms)

        self.receive(self.order, "600")
        self.assertEqual(PublicStockBalance.objects.get(material_catalog=self.hardware).quantity, balance.quantity + 600)
        self.assertEqual(self.run_command(fingerprint="0" * 64).strip(), "没有要改的了。")
        self.assertEqual(AuditLog.objects.filter(object_type="MATERIAL_WRITING").count(), 1)

    def test_name_change_reaches_every_document_and_is_not_a_material_change(self):
        MaterialCatalog.objects.filter(pk=self.hardware.pk).update(name="Ф5×33 螺钉")
        for model, field in ((BomLine, "part_name"), (PurchaseOrderLine, "part_name_snapshot"), (MaterialInboundLine, "part_name_snapshot")):
            model.objects.filter(material_catalog=self.hardware).update(**{field: "Ф5×33 螺钉"})
        def renamed(value):
            return json.loads(json.dumps(value).replace(json.dumps("十字螺钉")[1:-1], json.dumps("Ф5×33 螺钉")[1:-1]))
        for model, fields in ((BomLine, ["material_selection_snapshot"]), (PurchaseGroupLine, ["source_snapshot"]),
                              (PurchaseOrderLine, ["material_selection_snapshot", "material_attributes_snapshot", "calculation_snapshot"]),
                              (MaterialInboundLine, ["material_selection_snapshot", "material_attributes_snapshot", "calculation_snapshot"]),
                              (PublicStockBalance, ["identity_snapshot"])):
            for row in model.objects.all():
                model.objects.filter(pk=row.pk).update(**{field: renamed(getattr(row, field)) for field in fields})
        before = confirmation_content(self.red_bom)
        saved = BomConfirmation.objects.create(bom=self.red_bom, confirmed_at=self.red_bom.created_at, content=before)

        self.run_command("1267")
        self.hardware.refresh_from_db()
        self.assertEqual(self.hardware.name, "∅5*33 螺钉")
        for old in ("Ф", "5×33"):
            self.assertNotIn(old, str(self.state()))
        saved.refresh_from_db()
        after = confirmation_content(self.red_bom)
        self.assertEqual(saved.content, after)
        self.assertEqual(compare_contents(saved.content, after), [])

    def test_old_name_left_in_documents_after_the_catalog_was_renamed(self):
        for line in BomLine.objects.filter(material_catalog=self.hardware):
            line.material_selection_snapshot["name"] = "Ф5螺钉"
            line.material_selection_snapshot["display_name"] = "Ф5螺钉 / 5×33 / 件"
            BomLine.objects.filter(pk=line.pk).update(part_name="Ф5螺钉", material_selection_snapshot=line.material_selection_snapshot)
        row = next(row for row in build_plan()["rows"] if row["batch"] == NAMES)
        self.assertEqual((row["before"], row["after"]), ("Ф5螺钉", "∅5螺钉"))
        with patch.object(writing_apply, "_purchases_after_refresh", return_value={}):  # 这里只改了 BOM，采购那边不是同一个名字
            self.run_command("6")
        self.red_screw.refresh_from_db()
        self.hardware.refresh_from_db()
        self.assertEqual((self.red_screw.part_name, self.red_screw.material_selection_snapshot["name"], self.hardware.name),
                         ("∅5螺钉", "∅5螺钉", "十字螺钉"))

    def test_only_agreed_batches_change(self):
        self.hardware.attribute_values.create(scope="BASE", field_key="color", value="绿色（7771c）")
        self.run_command("1")
        self.assertTrue(self.hardware.attribute_values.filter(value="5×33").exists())
        self.run_command("1234")
        self.assertEqual(set(self.hardware.attribute_values.values_list("value", flat=True)), {"5*33", "绿色（7771c）"})

    def test_merged_option_is_archived_and_import_aliases_follow(self):
        self.hardware.attribute_values.create(scope="BASE", field_key="specification", value="5*33")
        old = self.hardware.attribute_values.get(value="5×33")
        alias = BomAttributeAlias.objects.create(task_id=self.task.pk, task_number="T", workbook_sha256="a", sheet="1", cell="A1", source="5x33",
            source_key="5x33", meaning="规格", option=old, catalog_name=self.hardware.name, category_key="HARDWARE",
            field_key="specification", value="5×33", request_digest="d")
        self.run_command()
        old.refresh_from_db()
        alias.refresh_from_db()
        self.assertIsNotNone(old.archived_at)
        self.assertEqual((alias.value, alias.option.value, alias.option.archived_at), ("5*33", "5*33", None))

    def test_changed_data_or_a_failed_check_leaves_everything_as_it_was(self):
        fingerprint, before = build_plan()["fingerprint"], self.state()
        with self.assertRaisesMessage(CommandError, "指纹对不上"):
            self.run_command(fingerprint="0" * 64)
        with patch.object(writing_apply, "_purchases_after_refresh", side_effect=[{"x": 1}, {"x": 2}]):
            with self.assertRaisesMessage(CommandError, "换了料"):
                self.run_command(fingerprint=fingerprint)
        self.assertEqual(self.state(), before)

    def test_unknown_place_stops_the_whole_run(self):
        before = self.state()
        with patch.object(writing_apply, "KNOWN", ("boms.BomLine",)):
            with self.assertRaisesMessage(CommandError, "还没核对过"):
                self.run_command()
        self.assertEqual(self.state(), before)
