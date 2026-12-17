"""从 ERP 员工入口核对范围、原格、候选及选定后的回读。"""
from django.contrib.auth.models import Permission
from rest_framework.test import APITestCase

from ..models import Bom, BomLine
from .test_import_plan_drafts import directory
from .test_pending_save import PendingDraftFixtures


class PendingCatalogTests(PendingDraftFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.endpoint = self.url + "pending-catalog/"
        self.source.update(name="连接块", source_text="D8 连接块  E8 小号")
        self.line.save(update_fields=["raw_values"])

    def test_authorized_choices_and_deferred_save(self):
        for suffix in ("甲", "乙", "丙"):
            directory("HARDWARE", "HARDWARE", "连接块" + suffix, {"specification": "大号"}, "个")
        response = self.client.get(self.endpoint)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Cache-Control"], "no-store")
        row, = response.data["data"]["items"]
        self.assertEqual((row["line_id"], row["sheet"], row["cell"], row["source_text"]),
                         (str(self.line.pk), "用料", "D8", "D8 连接块  E8 小号"))
        first, second, third = row["candidates"]
        self.assertEqual((first["name"], first["category"], first["specification"], first["confirmed_bom_count"]),
                         ("连接块", "五金件", "小号", 0))
        self.assertIsNone(second["selection"])
        self.assertIsNone(third["selection"])
        body, headers = self.submission()
        line, = [r for s in body["sections"] for r in s["lines"]]
        line.update(material_catalog_id=first["id"], material_selection=first["selection"])
        saved = self.client.patch(self.url, body, **headers)
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(self.client.get(self.endpoint).data["data"]["items"], [])
        self.line.refresh_from_db()
        self.assertEqual(str(self.line.material_catalog_id), first["id"])
        self.assertEqual(self.line.raw_values["import_plan"]["source_catalog"], self.source)

    def test_no_access_to_unavailable_catalog_and_verified_bom(self):
        self.user.user_permissions.remove(*self.user.user_permissions.filter(codename="view_materialcatalog"))
        self.client.force_authenticate(self.user.__class__.objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)
        self.client.force_authenticate(self.employee_user("NO_ACCESS", grants=False))
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)
        self.client.force_authenticate(self.employee_user("READ_ONLY"))
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)
        self.client.force_authenticate(self.user.__class__.objects.get(pk=self.user.pk))
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label="material_catalog",
                                                               codename="view_materialcatalog"))
        Bom.objects.filter(pk=self.bom.pk).update(status="VERIFIED")
        self.assertEqual(self.client.get(self.endpoint).status_code, 400)
        self.assertIsNone(BomLine.objects.get(pk=self.line.pk).material_catalog_id)
