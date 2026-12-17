"""应急暂停期间，确认限制跟随导入来源，不取决于当前操作者或可编辑的行数据。"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from rest_framework.test import APITestCase

from ..models import Bom, BomImportPolicy, BomStatus
from . import test_bom_api as fixtures
from .test_pending_save import PendingDraftFixtures


def lock_imports(employee):
    policy, _ = BomImportPolicy.objects.get_or_create(singleton=True)
    policy.allowed_employees.add(employee)
    policy.draft_only = True
    policy.save()
    return policy


class ImportDraftLockTests(PendingDraftFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.policy = lock_imports(self.employee)
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label="boms", codename="verify_bom"))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))

    def test_verify_and_save_then_verify_are_blocked_but_draft_edits_survive(self):
        self.assertIs(self.bom.source_metadata["import_plan_draft"], True)
        body, headers = self.submission(self.item)
        preview = self.client.post(self.url + "material-save-preview/", {**body, "intent": "verify"}, **headers)
        self.assertEqual(preview.status_code, 403, preview.data)
        denied = self.client.patch(self.url, {**body, "intent": "verify"}, **headers)
        self.assertEqual(denied.status_code, 403, denied.data)
        self.line.refresh_from_db()
        self.assertIsNone(self.line.material_catalog_id)
        saved = self.client.patch(self.url, body, **headers)
        self.assertEqual(saved.status_code, 200, saved.data)
        self.bom.refresh_from_db()
        self.assertIs(self.bom.source_metadata["import_plan_draft"], True)
        headers["HTTP_IF_MATCH"] = saved["ETag"]
        denied = self.client.post(self.url + "verify/", {}, **headers)
        self.assertEqual(denied.status_code, 403, denied.data)
        self.assertIn("已暂停确认导入单", str(denied.data))
        self.policy.draft_only = False
        self.policy.save()
        incomplete = self.client.post(self.url + "verify/", {}, **headers)
        self.assertEqual(incomplete.status_code, 400, incomplete.data)
        self.assertIn("请先核对并保存本 BOM 的产品信息", str(incomplete.data))
        self.bom.refresh_from_db()
        self.assertEqual(self.bom.status, BomStatus.PENDING_CONFIRMATION)
        self.assertIsNone(self.bom.confirmed_at)

    def test_copy_preserves_lock_and_blank_creation_does_not_inherit_it(self):
        for method, expected in (("COPY", 403), ("BLANK", 400)):
            with self.subTest(method=method):
                body = {"production_task_product_id": str(self.bom.product_line_id), "creation_method": method}
                if method == "COPY":
                    body["source_bom_id"] = str(self.bom.pk)
                created = self.client.post("/api/v1/boms/", body, format="json")
                self.assertEqual(created.status_code, 201, created.data)
                new = Bom.objects.get(pk=created.data["data"]["id"])
                self.assertEqual(new.source_metadata.get("import_plan_draft", False), method == "COPY")
                result = self.client.post(f"/api/v1/boms/{new.pk}/verify/", {}, format="json",
                                          HTTP_IF_MATCH=created["ETag"])
                self.assertEqual(result.status_code, expected, result.data)
                if method == "BLANK":
                    self.assertIn("请先核对并保存本 BOM 的产品信息", str(result.data))


@override_settings(FILE_VIRUS_SCAN_ENABLED=False)
class WorkbookDraftLockTests(APITestCase):
    setUp = fixtures.BomApiTests.setUp
    tearDown = fixtures.BomApiTests.tearDown

    def test_legacy_upload_cannot_create_a_bom_outside_the_pilot(self):
        BomImportPolicy.objects.get().allowed_employees.clear()
        preview = self.client.post("/api/v1/boms/preview-import/", {
            "production_task_product_id": str(self.product_line.pk),
            "workbook": fixtures.BomApiTests.workbook_bytes(self, cutting=False, line_quantity=10),
        }, format="multipart")
        self.assertEqual(preview.status_code, 403, preview.data)
        self.assertIn("试点", str(preview.data))
        response = self.client.post("/api/v1/boms/", {
            "production_task_product_id": str(self.product_line.pk), "creation_method": "IMPORT",
            "workbook": fixtures.BomApiTests.workbook_bytes(self, cutting=False, line_quantity=10),
        }, format="multipart")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertIn("试点", str(response.data))
        self.assertFalse(Bom.objects.exists())

    def test_new_excel_draft_is_isolated_while_unmarked_history_can_still_be_verified(self):
        lock_imports(self.employee)
        with patch("apps.boms.services._reuse_confirmed_product_review") as reuse, \
                patch("apps.boms.services.refresh_last_pipe_draft") as refresh:
            created = self.client.post("/api/v1/boms/", {
                "production_task_product_id": str(self.product_line.pk), "creation_method": "IMPORT",
                "workbook": fixtures.BomApiTests.workbook_bytes(self, cutting=False, line_quantity=10),
                "quantity_difference_reason": "核对过原表表头和任务件数。",
            }, format="multipart")
            self.assertEqual(created.status_code, 201, created.data)
            reuse.assert_not_called()
            refresh.assert_not_called()
        bom = Bom.objects.get(pk=created.data["data"]["id"])
        self.assertIs(bom.source_metadata["import_plan_draft"], True)
        self.assertIsNone(bom.product_information_confirmed_at)
        url = f"/api/v1/boms/{bom.pk}/verify/"
        denied = self.client.post(url, {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(denied.status_code, 403, denied.data)

        # 用同样的已解析行构造升级前的 IMPORT，保留其余来源依据，不能靠 IMPORT 枚举误拦。
        del bom.source_metadata["import_plan_draft"]
        bom.save(update_fields=["source_metadata"])
        fixtures.BomApiTests.complete_pipe_sources(self, bom.pk)
        reviewed = fixtures.BomApiTests.review_product_information(self, bom.pk, created["ETag"])
        verified = self.client.post(url, {}, format="json", HTTP_IF_MATCH=reviewed["ETag"])
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(verified.data["data"]["status"], BomStatus.VERIFIED)
