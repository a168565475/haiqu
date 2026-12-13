from pathlib import Path

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.boms.models import Bom
from apps.production_tasks.models import ProductionTaskStatus

from . import test_bom_api as fixtures


@override_settings(FILE_VIRUS_SCAN_ENABLED=False)
class ImportProductNameTests(APITestCase):
    setUp = fixtures.BomApiTests.setUp
    tearDown = fixtures.BomApiTests.tearDown
    workbook_bytes = fixtures.BomApiTests.workbook_bytes

    def test_customer_name_on_original_workbook_is_a_warning_for_selected_row(self):
        self.task.status = ProductionTaskStatus.DRAFT
        self.task.save(update_fields=["status"])
        source_name = "客户订单品名（含颜色）"
        upload = self.workbook_bytes(product_name=source_name)
        original = upload.read()
        payload = {"production_task_product_id": str(self.product_line.pk), "workbook": upload}
        for code in (self.product.product_code, ""):
            with self.subTest(erp_product_code=code):
                self.product_line.product_code_snapshot = code
                self.product_line.save(update_fields=["product_code_snapshot"])
                upload.seek(0)
                preview = self.client.post("/api/v1/boms/preview-import/", payload, format="multipart")
                self.assertEqual(preview.status_code, 200, preview.data)
                data = preview.data["data"]
                self.assertEqual(data["identity_errors"], [])
                self.assertEqual(len(data["identity_warnings"]), 1)
                self.assertIn(source_name, data["identity_warnings"][0])
                self.assertIn(self.product.product_name, data["identity_warnings"][0])

        upload.seek(0)
        created = self.client.post("/api/v1/boms/", {**payload, "creation_method": "IMPORT"}, format="multipart")
        self.assertEqual(created.status_code, 201, created.data)
        bom = Bom.objects.get(pk=created.data["data"]["id"])
        self.assertEqual(bom.product_line_id, self.product_line.pk)
        self.assertEqual(bom.source_metadata["product_name"], source_name)
        self.assertFalse(created.data["data"]["product_information_confirmed"])
        self.assertEqual(created.data["data"]["source_metadata"]["product_name_warning"], data["identity_warnings"][0])
        self.assertEqual((Path(self.media_dir.name) / bom.source_file.storage_key).read_bytes(), original)

    def test_other_product_code_still_blocks_the_original_workbook(self):
        self.product_line.product_code_snapshot = "ERP-OTHER-CODE"
        self.product_line.save(update_fields=["product_code_snapshot"])
        payload = {"production_task_product_id": str(self.product_line.pk),
                   "workbook": self.workbook_bytes(product_name="订单简称")}
        preview = self.client.post("/api/v1/boms/preview-import/", payload, format="multipart")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertIn("产品编号与所选生产任务产品不一致。", preview.data["data"]["identity_errors"])
        payload["workbook"].seek(0)
        created = self.client.post("/api/v1/boms/", {**payload, "creation_method": "IMPORT"}, format="multipart")
        self.assertEqual(created.status_code, 400, created.data)
        self.assertFalse(Bom.objects.exists())
