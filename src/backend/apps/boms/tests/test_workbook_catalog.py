from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.boms.models import BomLine, BomSection
from apps.boms.workbook_catalog import WorkbookCatalogMatcher
from apps.material_catalog.models import MaterialAllowedUnit, MaterialAttributeValue, MaterialCatalog
from apps.reference_data.models import ProductionUnit


class WorkbookCatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.entry = MaterialCatalog.objects.create(category_key="PLASTIC", template_key="PLASTIC", name="导入核对管塞")
        cls.unit = ProductionUnit.objects.filter(unit_name="个", status="ACTIVE").first() or ProductionUnit.objects.create(
            unit_name="个", unit_code="EACH-IMPORT")
        MaterialAllowedUnit.objects.create(catalog=cls.entry, scope="BASE", unit=cls.unit)
        for field, value in (("specification", "25*25"), ("material", "PP"), ("color", "黑色")):
            MaterialAttributeValue.objects.create(catalog=cls.entry, scope="BASE", field_key=field, value=value)

    def setUp(self):
        self.matcher = WorkbookCatalogMatcher(SimpleNamespace(user=get_user_model()(is_active=True, is_superuser=True)))
        self.line = BomLine(section=BomSection(title="塑料件类", section_type="ACCESSORY"), line_number=1,
                            part_name=self.entry.name, specification="25×25", material="PP", unit="PCS",
                            raw_values={"plastic_color": "黑色"})

    def test_exact_name_spec_material_color_and_count_unit_bind(self):
        self.assertEqual(self.matcher.match(self.line), "")
        self.assertEqual(self.line.material_catalog_id, self.entry.pk)
        self.assertEqual(self.line.material_selection_snapshot["attributes"],
                         {"specification": "25*25", "material": "PP", "color": "黑色"})
        self.assertEqual(self.line.unit, "个")

    def test_wrong_polymer_near_name_and_missing_color_remain_unbound(self):
        for field, value in (("material", "PE"), ("part_name", "相近导入核对管塞"), ("raw_values", {})):
            with self.subTest(field=field):
                before = getattr(self.line, field)
                setattr(self.line, field, value)
                self.assertTrue(self.matcher.match(self.line))
                self.assertIsNone(self.line.material_catalog_id)
                self.assertTrue(self.line.raw_values["workbook_catalog_issue"])
                self.assertNotIn("import_material_matching_deferred", self.line.raw_values)
                setattr(self.line, field, before)
