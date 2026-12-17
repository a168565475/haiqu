"""虚构原料、员工及工作簿。覆盖查档、提案、经办人确认、保存和重新查库。"""
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.material_catalog.models import MaterialAttributeValue

from ..mcp.attribute_tools import confirmed_options
from ..mcp.specifications import compare_catalog_attributes, same_attribute_value
from ..models import BomAttributeAlias, BomLine
from . import test_bom_mcp as mcp
from .test_catalog_specifications import candidate
from .test_import_plan_drafts import DraftFixtures, directory


class AttributeNotationTests(SimpleTestCase):
    def test_dimensions_are_scoped_to_field_and_keep_the_original_option(self):
        for left, right, field, category in (
            ("厚1.5", "1.5mm", "thickness", "FABRIC"), ("Φ16", "16", "section_size", "TUBE"),
            ("2.5cm宽", "2.5cm", "width", "AUXILIARY"), ("宽度25毫米", "2.5cm", "width", "AUXILIARY"),
        ):
            self.assertTrue(same_attribute_value(left, right, category, field))
            self.assertTrue(same_attribute_value(right, left, category, field))
        for left, right, field in (
            ("宽1.5cm", "1.5mm", "width"), ("Φ16", "16", "thickness"), ("1.5mm厚", "1.5mm", "width"),
            ("M16", "16", "thread"), ("宽25mm", "25", "width"), ("外径16", "内径16", "section_size"),
        ):
            self.assertFalse(same_attribute_value(left, right, "AUXILIARY", field))
        hardware = candidate(("specification", "1.5mm"), ("specification", "Φ1.5mm"), ("specification", "1.5"))
        for spelling in ("厚1.5", "1.5mm厚", "材料厚度：1.5mm"):
            self.assertEqual(compare_catalog_attributes(spelling, hardware, {})["options"],
                             [{"specification": "1.5mm"}])
        cotton = candidate(("thickness", "1.50mm"), ("width", "1.5mm"), category="FABRIC")
        match = compare_catalog_attributes("厚1.5", cotton, {})
        self.assertEqual(match["options"], [{"thickness": "1.50mm"}])
        tape = candidate(("specification", "25mm"), ("color", "黑"), category="AUXILIARY")
        tape["template_key"] = "TAPE"
        self.assertEqual(compare_catalog_attributes("2.5cm宽/黑", tape, {})["options"],
                         [{"specification": "25mm", "color": "黑"}])
        self.assertFalse(compare_catalog_attributes("2.5cm宽/黑/加密", tape, {})["options"])

    def test_tube_requires_the_original_shape_diameter_and_wall(self):
        tube = candidate(("shape", "圆管"), ("section_size", "16"), ("thickness", "1.50mm"),
                         ("material", "钢"), category="TUBE")
        tube["values"][1]["parent_id"] = "0"
        self.assertEqual(compare_catalog_attributes("Φ16/厚1.5/钢", tube, {})["options"],
                         [{"shape": "圆管", "section_size": "16", "thickness": "1.50mm", "material": "钢"}])
        for text in ("16/1.5", "Φ16/厚1.6", "Φ16/厚1.5/未知", "Φ16", "16/宽1.5", "扁管16/厚1.5"):
            self.assertFalse(compare_catalog_attributes(text, tube, {})["options"])

    def test_alias_does_not_hide_a_remaining_qualifier(self):
        part = candidate(("size", "小号"), ("surface_finish", "黑锌"))
        aliases = {"小码": "0", "锌黑": "1"}
        self.assertEqual(compare_catalog_attributes("小码/锌黑", part, aliases)["options"],
                         [{"size": "小号", "surface_finish": "黑锌"}])
        for text in ("小码/锌黑/加密", "大号/锌黑", "小码/黑色", "小码/锌黑/锌黑"):
            self.assertFalse(compare_catalog_attributes(text, part, aliases)["options"])


@override_settings(DEBUG=True, FILE_VIRUS_SCAN_ENABLED=False,
                   CACHES={key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
                           for key in ("default", "configuration", "wecom", "bom_import")})
class AttributeAliasMcpTests(DraftFixtures, APITestCase):
    rpc = mcp.BomMcpTests.rpc
    tool = mcp.BomMcpTests.tool
    use = mcp.BomMcpTests.use
    submit = mcp.BomMcpTests.submit
    checked = mcp.BomMcpTests.checked
    enable_auto = mcp.BomMcpTests.enable_auto
    _history_line = mcp.BomMcpTests._history_line

    def setUp(self):
        super().setUp()
        self.client = APIClient(enforce_csrf_checks=True)
        self.assignment = mcp.assign(self.employee, "DEMO_ATTRIBUTE")
        self.token = mcp.issue(self.employee, self.assignment)
        self.use(self.token)
        self.query = {"text": "连接块", "category": "五金件", "specification": "小码", "unit": "PCS"}
        self.option = MaterialAttributeValue.objects.get(catalog_id=self.item["material_catalog_id"])
        self.args = {"extraction_id": self.submit(original_spec="小码"), "sheet": "用料", "cell": "D8",
                     "source": "小码", "option_id": str(self.option.pk), "meaning": "该连接块的小码指小号"}

    def test_confirmed_alias_only_and_preserve_receipt_evidence(self):
        self.enable_auto()
        pending = self.tool("propose_attribute_alias", self.args)
        self.assertFalse(pending["confirmed"])
        self.assertEqual(self.tool("propose_attribute_alias", self.args), pending)
        self.assertIsNone(self.tool("search_catalog", self.query)["auto_selected_id"])
        confirm = {"proposal_id": pending["proposal_id"], "reply": pending["reply"]}
        self.tool("confirm_attribute_alias", {**confirm, "reply": "确认"}, error=409)
        self.assertFalse(BomAttributeAlias.objects.filter(confirmed_at__isnull=False).exists())
        self.assertTrue(self.tool("confirm_attribute_alias", confirm)["confirmed"])
        self.assertTrue(self.tool("confirm_attribute_alias", confirm)["confirmed"])
        self.assertEqual(BomAttributeAlias.objects.count(), 1)
        self.assertEqual(confirmed_options(self.option.catalog_id, "specification", "小码"), {str(self.option.pk)})
        result = self.tool("search_catalog", self.query)
        self.assertEqual(result["auto_selected_id"], self.item["material_catalog_id"])
        self.assertEqual(result["items"][0]["spec_match"]["attribute_aliases"], {"specification": "小号"})
        ticket = self.checked(original_spec="小码", specification="小号", source_text="连接块 小码")
        self.tool("save_bom_draft", ticket)
        readback = self.tool("readback_diff", {"idempotency_key": ticket["idempotency_key"]})
        self.assertTrue(readback["readback_diff"]["matched"])
        line = BomLine.objects.get(section__bom__production_task=self.task)
        self.assertEqual(line.raw_values["import_plan"]["source_catalog"]["specification"], "小码")
        self.assertEqual(line.material_selection_snapshot["attributes"]["specification"], "小号")
        self.option.archived_at = timezone.now()
        self.option.save()
        self.assertFalse(confirmed_options(str(self.option.catalog_id), "specification", "小码"))
        self.assertIsNone(self.tool("search_catalog", self.query)["auto_selected_id"])

    def test_confirmation_is_bound_to_employee_token_and_current_option(self):
        proposal = self.tool("propose_attribute_alias", self.args)
        confirm = {"proposal_id": proposal["proposal_id"], "reply": proposal["reply"]}
        other = self.employee_user("OTHER_ALIAS").employee_profile
        self.use(mcp.issue(other, mcp.assign(other, "OTHER_ALIAS")))
        self.tool("confirm_attribute_alias", confirm, error=404)
        self.use(mcp.issue(self.employee, self.assignment))
        self.tool("confirm_attribute_alias", confirm, error=409)
        self.assertIsNone(BomAttributeAlias.objects.get().confirmed_at)

    def test_no_invented_unknown_wrong_catalog_or_conflicting_mapping(self):
        alt = directory("HARDWARE", "HARDWARE", "另一连接块", {"specification": "小号"}, "个")
        wrong = MaterialAttributeValue.objects.get(catalog_id=alt["material_catalog_id"])
        for updates in ({"cell": "E8"}, {"source": "小"}, {"source": "别的规格"}, {"option_id": str(wrong.pk)},
                        {"source": "Φ16", "extraction_id": self.submit(original_spec="Φ16")}):
            self.tool("propose_attribute_alias", {**self.args, **updates}, error=400)
        self.assertFalse(BomAttributeAlias.objects.exists())
        second = self.option.catalog.attribute_values.create(scope="BASE", field_key="specification", value="大号")
        left = self.tool("propose_attribute_alias", self.args)
        right = self.tool("propose_attribute_alias", {**self.args, "option_id": str(second.pk)})
        for item, error in ((left, None), (right, 409)):
            self.tool("confirm_attribute_alias", {"proposal_id": item["proposal_id"], "reply": item["reply"]}, error=error)
        self.assertEqual(BomAttributeAlias.objects.filter(confirmed_at__isnull=False).count(), 1)
        self.assertIsNone(self.tool("search_catalog", self.query)["auto_selected_id"])
