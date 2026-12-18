"""确认过的完整选项能参与自动选档，普通使用次数和试选不能替代同规格证据。"""

from django.http import HttpRequest
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.material_catalog.models import MaterialCatalog
from ..catalog_selection import SECTION_CATEGORIES
from ..mcp.queries import catalog_suggestions
from ..models import Bom, BomLine
from .test_import_plan_drafts import DraftFixtures, directory


class ConfirmedChoiceTests(DraftFixtures, APITestCase):
    def _part(self, name="示例卡扣"):
        return directory("PLASTIC", "PLASTIC", name, {"specification": "25mm", "material": "PE"}, "个")

    def _confirm(self, part, index, *, category="塑料件类"):
        bom = Bom.objects.create(
            bom_number=f"DEMO-H{index}", production_task=self.task, product_line_id=self.new_product(index + 1, 10)["id"],
            creation_method="BLANK", status="VERIFIED", order_quantity=10,
            confirmed_by_employee=self.employee, confirmed_at=timezone.now(),
        )
        section = bom.sections.create(title=category, section_type="ACCESSORY", line_number=1)
        cid, attrs = part["material_catalog_id"], part["material_selection"]["attributes"]
        return BomLine.objects.create(
            section=section, line_number=1, category=category, part_name=part["name"],
            unit="个", specification=attrs["specification"], material_catalog_id=cid,
            material_selection_snapshot={
                "catalog_id": cid, "name": part["name"], "category_key": SECTION_CATEGORIES[category],
                "unit_name": "个", "scope": "BASE", "processing_state": "RAW", "attributes": attrs,
            },
        )

    def _query(self, name, spec="25mm/PE"):
        request = HttpRequest()
        request.user, request.employee = self.user, self.employee
        return catalog_suggestions(request, {"category": "塑料件类", "text": name, "unit": "个", "specification": spec})

    def test_one_verified_snapshot_accepts_original_and_converted_dimension(self):
        part = self._part()
        self._confirm(part, 1)
        for spec in ("25mm/PE", "2.5cm/PE"):
            with self.subTest(spec=spec):
                result = self._query(part["name"], spec)
                self.assertEqual(result["decision"], "auto")
                self.assertEqual(result["auto_selected_id"], part["material_catalog_id"])
                self.assertEqual(result["items"][0]["spec_match"]["options"], [part["material_selection"]["attributes"]])
                self.assertTrue(result["history_match"])
        self.assertIsNone(self._query(part["name"], "25mm/PE/加厚")["auto_selected_id"])

    def test_other_size_and_trial_cannot_supply_missing_confirmation(self):
        part = self._part()
        line = self._confirm(part, 1)
        line.material_catalog.attribute_values.create(scope="BASE", field_key="specification", value="30mm")
        self.assertIsNone(self._query(part["name"], "30mm/PE")["auto_selected_id"])
        line.raw_values = {"trial_selection": True}
        line.save(update_fields=["raw_values"])
        result = self._query(part["name"])
        self.assertEqual(result["items"][0]["confirmed_bom_count"], 0)
        self.assertIsNone(result["auto_selected_id"])

    def test_one_matching_snapshot_cannot_override_used_name_in_other_section(self):
        part = self._part()
        other = directory("HARDWARE", "HARDWARE", "五金示例卡扣", {"specification": "25mm"}, "个")
        self._confirm(part, 1)
        self._confirm(other, 2, category="五金件")
        result = self._query(part["name"])
        self.assertIsNone(result["auto_selected_id"])
        self.assertEqual([item["id"] for item in result["top3"]], [part["material_catalog_id"]])

    def test_equivalent_names_require_unique_most_used_and_flag_duplicates(self):
        common, literal = self._part("示例-卡扣"), self._part()
        self._confirm(common, 1)
        self._confirm(literal, 2)
        tie = self._query(literal["name"])
        self.assertIsNone(tie["auto_selected_id"])
        self.assertTrue(tie["has_duplicates"])
        self.assertCountEqual([row["name"] for row in tie["top3"]], [common["name"], literal["name"]])
        self._confirm(common, 3)
        result = self._query(literal["name"])
        self.assertEqual(result["auto_selected_id"], common["material_catalog_id"])
        self.assertTrue(result["has_duplicates"])
        self.assertIn("有重复档案", result["reason"])
        self.assertEqual(result["items"][0]["confirmed_bom_count"], 2)

    def test_verified_generic_does_not_replace_qualified_original(self):
        part = self._part()
        self._confirm(part, 1)
        self._confirm(part, 2)
        result = self._query("双面示例卡扣")
        self.assertIsNone(result["auto_selected_id"])
        self.assertEqual(result["top3"][0]["id"], part["material_catalog_id"])

    def test_archived_spelling_cannot_be_automatically_selected_by_history(self):
        kept = self._part("示例-卡扣")
        self._confirm(kept, 1)
        self.assertEqual(self._query(kept["name"])["decision"], "auto")
        source = MaterialCatalog.objects.create(
            name="示例卡扣", category_key="PLASTIC", template_key="PLASTIC",
            archived_at=timezone.now(), replacement_catalog_id=kept["material_catalog_id"],
        )
        for spec in ("25mm/PE", "35mm/PE"):
            result = self._query(source.name, spec)
            self.assertEqual(result["items"][0]["id"], kept["material_catalog_id"])
            self.assertTrue(result["items"][0]["archived_replacement"])
            self.assertEqual(result["top3"][0]["id"], kept["material_catalog_id"])
            self.assertEqual(result["decision"], "review")
            self.assertIsNone(result["auto_selected_id"])
            self.assertIn("归档", result["reason"])
        self.assertEqual(result["top3"][0]["options"], [])
        self.assertEqual(self._query(kept["name"])["decision"], "auto")

    def test_old_name_without_live_target_never_auto_selects_by_history(self):
        self._confirm(self._part("示例-卡扣"), 1)
        self.assertEqual(self._query("示例卡扣")["decision"], "auto")
        source = MaterialCatalog.objects.create(
            name="示例卡扣", category_key="PLASTIC", template_key="PLASTIC", archived_at=timezone.now(),
        )
        inactive = MaterialCatalog.objects.create(
            name="早期保留档", category_key="PLASTIC", template_key="PLASTIC", archived_at=timezone.now(),
        )
        for target in (None, inactive):
            source.replacement_catalog = target
            source.save(update_fields=["replacement_catalog"])
            result = self._query(source.name)
            self.assertIsNone(result["auto_selected_id"])
            self.assertEqual(result["decision"], "review")
            self.assertFalse(any(row.get("archived_replacement") for row in result["top3"]))

    def test_copy_uses_original_id_even_if_old_name_is_reused(self):
        kept = self._part("示例新扣件")
        source = MaterialCatalog.objects.create(
            name="旧扣件", category_key="PLASTIC", template_key="PLASTIC",
            archived_at=timezone.now(), replacement_catalog_id=kept["material_catalog_id"],
        )
        new = self._part(source.name)
        self._confirm(new, 1)
        self.assertEqual(self._query(source.name)["auto_selected_id"], new["material_catalog_id"])
        request = HttpRequest()
        request.user, request.employee = self.user, self.employee
        found = catalog_suggestions(
            request, {"text": source.name, "category": "塑料件类", "unit": "个", "specification": "25mm/PE"},
            archived_catalog_id=source.pk,
        )
        self.assertEqual(found["top3"][0]["id"], kept["material_catalog_id"])
        self.assertIsNone(found["auto_selected_id"])
