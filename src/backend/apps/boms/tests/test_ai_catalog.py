"""真实 MCP 请求与合成工作簿。只在隔离测试库运行。"""
import base64
from io import BytesIO
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient, APITestCase

from apps.material_catalog.models import AiCatalogOrigin, MaterialCatalog
from apps.reference_data.models import ProductionUnit, ReferenceStatus
from ..models import BomAttributeAlias
from . import test_bom_mcp as mcp
from .test_import_plan_drafts import DraftFixtures, directory, unit


class SimilarityOrderTests(SimpleTestCase):
    def test_coating_process_notes_cannot_create_a_second_option(self):
        from ..mcp.ai_catalog import _qualified_option
        self.assertTrue(_qualified_option("蓝色喷塑（喷后0.9）", "蓝色喷塑"))
        self.assertFalse(_qualified_option("M12", "M1"))

    def test_review_prioritizes_same_carton_number_without_auto_selection(self):
        from ..mcp.ai_catalog import _review_order
        options = [{"name": name, "id": name, "archived": False, "category_key": "PACKAGING"}
                   for name in ("11号-全盖纸箱", "12号-半盖纸箱", "12号-全盖纸箱")]
        options.sort(key=lambda item: _review_order("12号/全盖", "PACKAGING", item))
        self.assertEqual(options[0]["name"], "12号-全盖纸箱")


@override_settings(DEBUG=True, FILE_VIRUS_SCAN_ENABLED=False, CACHES={
    name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    for name in ("default", "configuration", "wecom", "bom_import")
})
class AiCatalogTests(DraftFixtures, APITestCase):
    tool = mcp.BomMcpTests.tool
    rpc = mcp.BomMcpTests.rpc

    def setUp(self):
        super().setUp()
        self.client = APIClient(enforce_csrf_checks=True)
        self.credentials(self.employee, "CREATE_DEMO")

    def credentials(self, employee, code):
        token = mcp.issue(employee, mcp.assign(employee, code))
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + token)

    def grant(self, *actions, user=None):
        (user or self.user).user_permissions.add(*Permission.objects.filter(
            content_type__app_label="material_catalog", codename__in=[a + "_materialcatalog" for a in actions],
        ))

    def source(self, name="特制定位销", spec="M8×18", *, cell_unit="PCS", **row):
        book = load_workbook(BytesIO(mcp.workbook(specification=spec)))
        book.active["D8"] = name
        book.active["K8"] = cell_unit
        stream = BytesIO()
        book.save(stream)
        result = self.tool("read_workbook", {"filename": "示例.xlsx",
                           "content_base64": base64.b64encode(stream.getvalue()).decode()})
        payload = self.payload()
        item = payload["extraction"]["rows"][0]
        item.pop("material_catalog_id")
        item.pop("material_selection")
        item.update({"name": name, "source_text": name + " " + spec, "pending_new": True, **row})
        submitted = self.tool("submit_extraction", {"workbook_id": result["workbook_id"], **payload})
        return {"extraction_id": submitted["extraction_id"], "sheet": "用料", "cell": "D8"}

    def test_create_and_retry_with_source_and_review_gate(self):
        self.grant("add", "change")
        # 原格为 PCS，提取行用“个”。两种公共单位都启用时必须采用原格的精确名称。
        pcs, _ = ProductionUnit.objects.get_or_create(
            unit_name="PCS", catalog_owner=None, defaults={"unit_code": "AI_CATALOG_PCS"},
        )
        source = self.source()
        name = {**source, "template_key": "HARDWARE"}
        result = self.tool("create_material_entry", name)
        self.assertEqual(result["decision"], "created", result)
        catalog = MaterialCatalog.objects.get(pk=result["catalog_id"])
        self.assertEqual(catalog.name, "特制定位销")
        self.assertEqual(catalog.allowed_units.get().unit_id, pcs.pk)
        self.assertEqual(self.tool("create_material_entry", name)["decision"], "existing")
        args = {**source, "catalog_id": str(catalog.pk), "field_key": "specification", "value": "M8×18"}
        result = self.tool("create_material_entry", args)
        self.assertEqual(result["decision"], "created", result)
        self.assertEqual(result["option_id"], str(catalog.attribute_values.get().pk))
        self.assertEqual(self.tool("create_material_entry", args)["decision"], "existing")
        logs = AiCatalogOrigin.objects.filter(employee_id=self.employee.pk, task_number=self.task.task_number,
                                              sheet="用料", name_cell="D8", catalog_id=catalog.pk)
        self.assertEqual(logs.count(), 2)
        self.assertEqual(logs.get(kind="CATALOG").cell, "D8")
        self.assertEqual(logs.get(kind="OPTION").cell, "E8")
        self.assertEqual(logs.get(kind="OPTION").source_text, "M8×18")
        search = self.tool("search_catalog", {"text": catalog.name, "category": "五金件",
                                            "specification": "M8×18", "unit": "个"})
        self.assertNotEqual(search["decision"], "auto")

    def test_falls_back_to_the_only_active_equivalent_unit(self):
        self.grant("add")
        ProductionUnit.objects.filter(unit_name="PCS", catalog_owner=None).update(status=ReferenceStatus.INACTIVE)
        result = self.tool("create_material_entry", {**self.source(), "template_key": "HARDWARE"})
        self.assertEqual(result["decision"], "created", result)
        catalog = MaterialCatalog.objects.get(pk=result["catalog_id"])
        self.assertEqual(catalog.allowed_units.get().unit_id, unit("个").pk)

    def test_add_and_change_are_separate_permissions_and_employee_scoped(self):
        source = self.source()
        args = {**source, "template_key": "HARDWARE"}
        self.tool("create_material_entry", args, error=403)
        self.grant("add")
        created = self.tool("create_material_entry", args)
        value = {**source, "catalog_id": created["catalog_id"], "field_key": "specification", "value": "M8×18"}
        self.tool("create_material_entry", value, error=403)
        other = self.employee_user("SECOND_DEMO")
        self.grant("add", "change", user=other)
        self.credentials(other.employee_profile, "SECOND_OPERATOR")
        self.tool("create_material_entry", args, error=404)
        self.assertFalse(AiCatalogOrigin.objects.filter(kind="OPTION").exists())

    def test_typo_specific_generic_other_section_and_archived_all_block(self):
        self.grant("add")
        directory("HARDWARE", "HARDWARE", "放松螺帽", {}, "个")
        directory("AUXILIARY", "TAPE", "织带", {}, "米")
        directory("PLASTIC", "PLASTIC", "护角罩", {}, "个")
        MaterialCatalog.objects.filter(name="护角罩").update(archived_at=timezone.now())
        for name in ("防松螺帽", "平纹织带", "护角罩"):
            with self.subTest(name=name):
                if name == "平纹织带":
                    source = self.source(name, "2.5cm宽", cell_unit="米", unit="米", category="辅料类")
                    template = "TAPE"
                else:
                    source, template = self.source(name), "HARDWARE"
                result = self.tool("create_material_entry", {**source, "template_key": template})
                self.assertEqual(result["decision"], "review", result)
                self.assertTrue(result["candidates"])
        self.assertFalse(AiCatalogOrigin.objects.exists())

    def test_existing_equivalent_and_pending_written_form_never_duplicated(self):
        self.grant("change")
        catalog = MaterialCatalog.objects.get(pk=self.item["material_catalog_id"])
        option = catalog.attribute_values.create(scope="BASE", field_key="size", value="16")
        args = {**self.source("连接块", "Φ16"), "catalog_id": str(catalog.pk),
                "field_key": "size", "value": "Φ16", "value_cell": "E8"}
        result = self.tool("create_material_entry", args)
        self.assertEqual(result["decision"], "existing", result)
        self.assertEqual(result["option_id"], str(option.pk))
        BomAttributeAlias.objects.create(employee=self.employee, task_id=self.task.pk, task_number=self.task.task_number,
            workbook_sha256="a" * 64, sheet="用料", cell="D8", source="窄款", source_key="窄款", meaning="小号",
            option=catalog.attribute_values.get(value="小号"), catalog_name=catalog.name, field_key="specification",
            category_key="HARDWARE", value="小号", request_digest="b" * 64)
        alias = {**args, **self.source("连接块", "窄款"), "field_key": "specification", "value": "窄款"}
        self.assertEqual(self.tool("create_material_entry", alias)["decision"], "review")
        BomAttributeAlias.objects.update(confirmed_at=timezone.now())
        self.assertEqual(self.tool("create_material_entry", alias)["decision"], "existing")
        self.assertFalse(AiCatalogOrigin.objects.exists())

    def test_value_in_composite_cell_must_be_an_independent_attribute(self):
        self.grant("change")
        args = {**self.source("连接块", "M8 × 18/蓝白锌"), "catalog_id": self.item["material_catalog_id"],
                "field_key": "surface_finish", "value_cell": "E8"}
        self.tool("create_material_entry", {**args, "value": "18"}, error=400)
        refused = self.tool("create_material_entry", {**args, "value": "M8 × 18"})
        self.assertEqual(refused["decision"], "review")
        new = self.tool("create_material_entry", {**args, "value": "蓝白锌"})
        self.assertEqual(new["decision"], "created", new)
        self.assertEqual(AiCatalogOrigin.objects.get().source_text, "M8 × 18/蓝白锌")

    def test_reject_forged_sources_templates_and_non_options(self):
        self.grant("add", "change")
        name = {**self.source(), "template_key": "HARDWARE"}
        for change in ({"cell": "A1"}, {"template_key": "BAG"}, {"field_key": "color"},
                       self.source(category="辅料类"), self.source(unit="米"),
                       self.source(pending_new=False)):
            self.tool("create_material_entry", {**name, **change}, error=400)
        args = {**self.source("连接块"), "catalog_id": self.item["material_catalog_id"],
                "field_key": "specification", "value": "M8×18"}
        for change in ({"value": "8"}, {"value_cell": "U8"}, {"value": "另一张表的型号"},
                       {"parent_id": str(uuid4())}, {"field_key": "unit"}, {"field_key": "thickness"}):
            self.tool("create_material_entry", {**args, **change}, error=400)
        self.assertFalse(AiCatalogOrigin.objects.exists())
