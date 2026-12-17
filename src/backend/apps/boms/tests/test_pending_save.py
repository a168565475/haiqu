"""从待核导入单经正式编辑预检、PATCH，再重新读取行和目录。"""
from django.contrib.auth.models import Permission
from rest_framework.test import APITestCase

from apps.material_catalog.models import MaterialCatalog
from apps.products.models import RawMaterialInformation
from ..api.serializers import FIXED_BOM_SECTIONS
from ..models import Bom, BomLine
from .test_import_plan_drafts import DraftFixtures, directory


class PendingDraftFixtures(DraftFixtures):
    def setUp(self):
        super().setUp()
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label="boms", codename="change_bom"))
        pending = {k: v for k, v in self.item.items() if k not in ("material_catalog_id", "material_selection")}
        pending.update(pending_new=True, name="现场旧称", source_text="现场旧称 小号", specification="小号")
        self.save(self.build(pending))
        self.bom = Bom.objects.get()
        self.url = f"/api/v1/boms/{self.bom.pk}/"
        self.line = BomLine.objects.get()
        # 普通计划接口没有工作簿。补上等同于服务端原格核查后的虚构快照。
        self.source = {k: pending[k] for k in (
            "sheet", "cell", "name", "specification", "category", "unit", "source_text",
        )}
        self.source["verified"] = True
        self.line.raw_values["import_plan"]["source_catalog"] = self.source
        self.line.save(update_fields=["raw_values"])

    def submission(self, choice=None):
        detail = self.client.get(self.url)
        self.assertEqual(detail.status_code, 200, detail.data)
        existing = {section["title"]: section for section in detail.data["data"]["sections"]}
        sections = []
        for title, kind in FIXED_BOM_SECTIONS:
            section = {"title": title, "section_type": kind, "lines": []}
            if title in existing:
                section["id"] = existing[title]["id"]
                for current in existing[title]["lines"]:
                    line = {k: current[k] for k in ("id", "part_name", "unit_consumption")}
                    if current["id"] == str(self.line.pk) and choice:
                        catalog = MaterialCatalog.objects.get(pk=choice["material_catalog_id"])
                        line["material_catalog_id"] = str(catalog.pk)
                        line["material_selection"] = dict(
                            choice["material_selection"], scope="BASE", processing_state="RAW",
                            catalog_version=catalog.updated_at.isoformat(),
                        )
                    section["lines"].append(line)
            sections.append(section)
        return {"sections": sections}, {"format": "json", "HTTP_IF_MATCH": detail["ETag"]}

    def select(self, choice):
        body, headers = self.submission(choice)
        response = self.client.patch(self.url, body, **headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.line.refresh_from_db()


class PendingSaveTests(PendingDraftFixtures, APITestCase):
    def test_partial_save_does_not_create_other_pending_materials(self):
        section = self.bom.sections.create(title="面料类", section_type="FABRIC", line_number=2)
        other = BomLine.objects.create(
            section=section, line_number=1, category="面料类", part_name="帆布", unit="米", unit_consumption="1",
            material="棉", specification="12安", raw_values={
                "import_plan": {"pending_new": True}, "import_material_matching_deferred": True,
                "fabric_color_name": "黑色", "fabric_width": "1.5",
            },
        )
        before = RawMaterialInformation.objects.count(), MaterialCatalog.objects.count()
        body, headers = self.submission(self.item)
        preview = self.client.post(self.url + "material-save-preview/", body, **headers)
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["data"]["new_materials"], [])
        self.line.refresh_from_db()
        self.assertIsNone(self.line.material_catalog_id)
        self.assertNotIn("manual_catalog", self.line.raw_values["import_plan"])
        self.select(self.item)
        origin = self.line.raw_values["import_plan"]
        self.assertFalse(origin["pending_new"])
        self.assertNotIn("import_material_matching_deferred", self.line.raw_values)
        self.assertEqual(origin["source_catalog"], self.source)
        self.assertEqual(origin["manual_catalog"], {
            "employee_id": str(self.employee.pk), "line_id": str(self.line.pk),
            "bom_id": str(self.bom.pk), "catalog_id": self.item["material_catalog_id"],
        })
        self.assertEqual((self.line.unit_consumption, self.line.total_consumption), ("2", ""))
        other.refresh_from_db()
        self.assertIsNone(other.material_catalog_id)
        self.assertTrue(other.raw_values["import_material_matching_deferred"])
        self.assertEqual(before, (RawMaterialInformation.objects.count(), MaterialCatalog.objects.count()))

    def test_cancelled_preview_and_replacement_keep_only_final_choice(self):
        body, headers = self.submission(self.item)
        preview = self.client.post(self.url + "material-save-preview/", body, **headers)
        self.assertEqual(preview.status_code, 200, preview.data)
        self.select(None)
        self.assertTrue(self.line.raw_values["import_plan"]["pending_new"])
        self.assertNotIn("manual_catalog", self.line.raw_values["import_plan"])
        self.select(self.item)
        replacement = directory("HARDWARE", "HARDWARE", "连接件甲", {"specification": "小号"}, "个")
        self.select(replacement)
        self.assertEqual(self.line.raw_values["import_plan"]["manual_catalog"]["catalog_id"],
                         replacement["material_catalog_id"])
        stale = self.client.patch(self.url, body, **headers)
        self.assertEqual(stale.status_code, 412, stale.data)
        self.line.refresh_from_db()
        self.assertEqual(str(self.line.material_catalog_id), replacement["material_catalog_id"])
