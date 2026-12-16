"""经包材采购准备接口核对新旧 BOM 的实际需求和保存的取数依据。"""
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.boms.import_quantity_policy import EMPTY_AMOUNTS, apply_workbook_policy, per_unit_import
from apps.boms.material_flow_bom import apply_line_quantities
from apps.boms.models import BomLine

from ..models import PurchaseGroupLine
from . import test_packaging_purchase as fixtures


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class BomPackagingHistoryTests(APITestCase):
    setUp = fixtures.PackagingPurchaseTests.setUp
    make_task = fixtures.PackagingPurchaseTests.make_task
    make_product_line = fixtures.PackagingPurchaseTests.make_product_line
    make_bom = fixtures.PackagingPurchaseTests.make_bom
    grant_packaging = fixtures.PackagingPurchaseTests.grant_packaging
    prepare = fixtures.PackagingPurchaseTests.prepare

    def test_unversioned_and_new_packaging_keep_distinct_purchase_bases(self):
        self.grant_packaging()
        old, new = self.tasks[:2]
        items = BomLine.objects.filter(section__title="包材类", part_name__in=["纸箱", "塑料袋"])
        expected = {}
        for line in items.filter(section__bom__production_task=old):
            # 旧单只有每份装量可信。即使带有旧用料表记录，也没有单耗版本标记。
            carton = line.part_name == "纸箱"
            line.raw_values["units_per_box"] = "3" if carton else "4"
            line.raw_values["workbook_quantity"] = {"source_order_quantity": "6", "total_purchase_quantity": "99"}
            line.source_order_quantity = "6"
            line.unit_consumption = "0.167" if carton else "2"
            line.total_purchase_quantity = "99"
            line.save()
            self.assertFalse(per_unit_import(line))
            expected[line.pk] = (4 if carton else 3, "units_per_box")
            # 模拟旧行重新计算，不把结果写回，采购端仍须能忽略原有的 99。
            apply_line_quantities(line, 10)
            self.assertEqual(line.total_purchase_quantity, "4" if carton else "3")

        for line in items.filter(section__bom__production_task=new):
            carton = line.part_name == "纸箱"
            line.raw_values.pop("units_per_box")
            row = dict(raw_values=line.raw_values, part_name=line.part_name, unit=line.unit,
                       source_order_quantity="6" if carton else "7", unit_consumption="0.167" if carton else "2",
                       notes="每箱装6件" if carton else "", total_purchase_quantity="99", source_row_number=10)
            apply_workbook_policy({"sections": [{"title": "包材类", "lines": [row]}]}, line.section.bom.product_line)
            for field in ("unit_consumption", "source_order_quantity", *EMPTY_AMOUNTS):
                setattr(line, field, row[field])
            line.save()
            self.assertTrue(per_unit_import(line))
            self.assertTrue(all(getattr(line, key) == "" for key in EMPTY_AMOUNTS))
            # 6 件一箱正好 1 箱，不能将 0.167 × 6 向上取成 2 箱。
            expected[line.pk] = (1, "units_per_box") if carton else (14, "unit_consumption*source_order_quantity")

        before = list(BomLine.objects.order_by("id").values())
        self.prepare()
        demands = PurchaseGroupLine.objects.filter(purchase_group__purchase_scope="PACKAGING")
        self.assertEqual(demands.count(), 4)
        self.assertEqual({d.source_bom_line_id_snapshot: (d.required_quantity, d.source_snapshot["source_quantity_field"])
                          for d in demands}, expected)
        self.assertEqual(list(BomLine.objects.order_by("id").values()), before)
