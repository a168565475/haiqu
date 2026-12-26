from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.core.api.concurrency import etag_for_instance
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.writing import compare_key, display_value
from apps.organizations.models import Employee


ROOT = "/api/v1/material-catalog/"


class MaterialWritingRuleTests(SimpleTestCase):
    def test_display_value(self):
        for typed, stored in (
            ("Φ25", "∅25"), ("Ф 25×1.2", "∅25*1.2"), ("ø19 x 1.0", "∅19*1.0"), ("⌀5X32", "∅5*32"),
            ("１９ｍｍ", "19mm"), ("  600D   牛津布 ", "600D 牛津布"), ("30*40（含接头）\n按图加工", "30*40(含接头)\n按图加工"),
            ("XL", "XL"), ("PU x 2", "PU x 2"), ("10cm", "10cm"),
            ("配19圆管", "配∅19圆管"), ("适配Φ16圆管", "配∅16圆管"), ("配置Ф22圆管", "配∅22圆管"), ("配24管5MM厚", "配∅24管5MM厚"),
            ("16圆管直套", "∅16圆管直套"), ("配Φ19*0.7圆管", "配∅19*0.7圆管"), ("配Φ16/19圆管", "配∅16/∅19圆管"),
            ("配20*28扁圆管", "配20*28扁圆管"), ("配25*25*0.6方管", "配25*25*0.6方管"), ("配2.5cm织带", "配2.5cm织带"), ("配套锁件", "配套锁件"),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(display_value(typed), stored)
                self.assertEqual(display_value(stored), stored)

    def test_lone_symbol_shape_is_round_tube(self):
        self.assertEqual(display_value("Φ", "shape"), "圆管")
        self.assertEqual(display_value("方管", "shape"), "方管")

    def test_compare_key(self):
        for left, right in (("19mm", "19"), ("19 MM", "19"), ("19毫米", "19"), ("1.20", "1.2"), ("1.0", "1"),
                            ("Φ25×1.20mm", "∅25*1.2"), ("pvc", "PVC"), ("20mm*30mm", "20x30")):
            with self.subTest(left=left):
                self.assertEqual(compare_key(left), compare_key(right))
        for left, right in (("19cm", "19"), ("100", "10"), ("1.02", "1.2"), ("19", "190"), ("M6", "6")):
            with self.subTest(left=left):
                self.assertNotEqual(compare_key(left), compare_key(right))


class UnifiedSymbolIsReadEverywhereTests(SimpleTestCase):
    """存成 ∅ 以后，算重量、合并采购、选管材的地方都要认得，不能只认以前的 Φ。"""

    def test_diameter_symbol(self):
        from apps.boms.hardware_weight import _RIVET_SPEC, _WASHER_SPEC
        from apps.boms.pipe_purchase_identity import _dimension
        from apps.boms.selectors import pipe_dimension_numbers
        from apps.boms.services import _tube_specification
        from apps.boms.tube_metrics import supports_tube_metrics
        from apps.inventory.public_stock_identity import _dimensions
        from apps.reference_data.tube_formulas import parse_tube_dimensions

        for mark in "ΦФφфØø∅⌀":
            with self.subTest(mark=mark):
                self.assertEqual(pipe_dimension_numbers(f"{mark}25"), pipe_dimension_numbers("25"))
                self.assertEqual(_dimension(f"{mark}25"), "25")
                self.assertTrue(parse_tube_dimensions(shape="圆管", specification=f"{mark}25", thickness="1.2", length_mm="500"))
                self.assertEqual(_tube_specification({"tube_shape": "圆管", "tube_diameter": f"{mark}25", "tube_thickness": "1.2"}),
                                 "Φ25 × 1.2 mm")
        self.assertEqual(_dimensions("∅25", "tube_diameter"), _dimensions("Φ25", "tube_diameter"))
        self.assertTrue(_RIVET_SPEC.fullmatch("∅4*35"))
        self.assertTrue(_WASHER_SPEC.fullmatch("∅6"))
        self.assertTrue(supports_tube_metrics(display_value("Φ", "shape")))


class MaterialWritingApiTests(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(username="writing_admin", password="Writing123!", email="")
        Employee.objects.create(user=user, employee_code="WRITING_ADMIN", display_name="写法测试")
        self.client.force_authenticate(user)
        self.catalog = MaterialCatalog.objects.create(
            category_key="AUXILIARY", template_key="AUXILIARY_GENERAL", name="写法测试辅料")

    def add(self, value):
        self.catalog.refresh_from_db()
        return self.client.post(f"{ROOT}{self.catalog.pk}/values/", {
            "scope": "BASE", "field_key": "specification", "value": value,
        }, format="json", HTTP_IF_MATCH=etag_for_instance(self.catalog))

    def specifications(self):
        return list(self.catalog.attribute_values.filter(field_key="specification", archived_at__isnull=True).values_list("value", flat=True))

    def test_new_value_that_only_differs_in_writing_uses_the_existing_one(self):
        self.assertEqual(self.add("19").status_code, 200)
        response = self.add("19mm")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.specifications(), ["19"])

    def test_old_writing_already_stored_is_kept_and_reused(self):
        self.catalog.attribute_values.create(scope="BASE", field_key="specification", value="Φ25×1.2")
        self.assertEqual(self.add("∅25*1.2").status_code, 200)
        self.assertEqual(self.specifications(), ["Φ25×1.2"])
