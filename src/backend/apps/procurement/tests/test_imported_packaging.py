from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from apps.boms.import_quantity_policy import PER_UNIT_BASIS
from apps.boms.models import BomLine, BomSectionType

from ..services import _source_quantity
from . import test_packaging_purchase as fixtures


def evidence(count, applicable=None):
    return {"purchase_basis": PER_UNIT_BASIS, "product_quantity": str(count),
            "source_order_quantity": str(applicable if applicable is not None else count)}


class ImportPackagingQuantityTests(SimpleTestCase):
    def source(self, name, count=3114, *, rate="0.167", size=None, template="", applicable=None, old=False):
        raw = {} if old else {"workbook_quantity": evidence(count, applicable)}
        if size is not None:
            raw["units_per_box"] = size
        line = SimpleNamespace(section=SimpleNamespace(title="包材类", section_type=BomSectionType.ACCESSORY),
                               part_name=name, material_selection_snapshot={"template_key": template},
                               unit="个", raw_values=raw, unit_consumption=rate, total_purchase_quantity="",
                               source_order_quantity=str(count if applicable is None else applicable))
        return _source_quantity(line, SimpleNamespace(order_quantity=count))

    def test_exact_packing_not_rounded_per_unit(self):
        self.assertEqual(self.source("外箱", size="6")[:2], (519, "units_per_box"))
        self.assertEqual(self.source("定制双瓦", 3115, size="6", template="CARTON")[0], 520)
        self.assertEqual(self.source("纸箱", size="6", applicable=25)[0], 5)
        for size in (None, "", "0", "2.4", "六"):
            quantity, field, _, _, status = self.source("纸箱", size=size)
            self.assertIsNone(quantity)
            self.assertEqual(field, "units_per_box")
            self.assertIn(status, ("MISSING", "INVALID"))

    def test_ordinary_packaging_and_pre_policy_bom(self):
        for name in ("PE袋", "纸箱标签", "外箱贴纸", "胶带"):
            self.assertEqual(self.source(name, 85, rate="2")[0], 170)
        self.assertEqual(self.source("胶带", 85, rate="0.25", applicable=20)[0], 5)
        self.assertEqual(self.source("胶带", 85, rate="0.25", applicable=86)[4], "INVALID")
        self.assertEqual(self.source("胶带", 85, rate="")[4], "MISSING")
        self.assertEqual(self.source("PE袋", 85, rate="2", size="10", old=True)[0], 9)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class ImportPackagingPurchaseTests(APITestCase):
    make_task = fixtures.PackagingPurchaseTests.make_task
    make_product_line = fixtures.PackagingPurchaseTests.make_product_line
    make_bom = fixtures.PackagingPurchaseTests.make_bom
    setUp = fixtures.PackagingPurchaseTests.setUp
    grant_packaging = fixtures.PackagingPurchaseTests.grant_packaging
    prepare = fixtures.PackagingPurchaseTests.prepare

    def test_prepare_uses_rates_and_pack_sizes_without_rewriting_existing_bom(self):
        self.grant_packaging()
        task = self.tasks[0]
        items = BomLine.objects.filter(section__bom__production_task=task, section__title="包材类")
        for line in items:
            line.source_order_quantity = "10"
            line.raw_values.update(workbook_quantity=evidence(10))
            line.raw_values.pop("units_per_box")
            line.unit_consumption = "2"
            if line.part_name == "纸箱":
                line.raw_values["units_per_box"] = "6"
                line.unit_consumption = "0.167"
            line.save()
        before = list(BomLine.objects.order_by("id").values())
        pages = self.prepare()
        self.assertEqual(list(BomLine.objects.order_by("id").values()), before)
        counts = {}
        for page in pages:
            for row in page["progress"]["lines"]:
                name = row["source_snapshot"]["part_name_snapshot"]
                counts.setdefault(name, []).append(Decimal(row["required_quantity"]))
        self.assertEqual({k: sorted(v) for k, v in counts.items()}, {"纸箱": [2, 10], "塑料袋": [10, 20]})
