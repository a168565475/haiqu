from pathlib import Path

from django.test import override_settings
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.boms.models import Bom
from apps.production_tasks.models import ProductionTaskStatus

from ..services import create_bom
from ..workbook_import import validate_workbook_identity, workbook_product_name_warning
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
        plan = {"metadata": {"product_name": source_name, "product_code": self.product.product_code,
                             "production_task_number": self.task.task_number}}
        for code in (self.product.product_code, ""):
            with self.subTest(erp_product_code=code):
                self.product_line.product_code_snapshot = code
                self.product_line.save(update_fields=["product_code_snapshot"])
                self.assertEqual(validate_workbook_identity(plan, self.product_line), [])
                warning = workbook_product_name_warning(plan, self.product_line)
                self.assertIn(source_name, warning)
                self.assertIn(self.product.product_name, warning)

        upload.seek(0)
        bom = create_bom(product_line=self.product_line, creation_method="IMPORT",
                         actor_employee=self.employee, uploaded_file=upload)
        self.assertEqual(bom.product_line_id, self.product_line.pk)
        self.assertEqual(bom.source_metadata["product_name"], source_name)
        self.assertIsNone(bom.product_information_confirmed_at)
        self.assertEqual(bom.source_metadata["product_name_warning"], warning)
        self.assertEqual((Path(self.media_dir.name) / bom.source_file.storage_key).read_bytes(), original)

    def test_other_product_code_still_blocks_the_original_workbook(self):
        self.product_line.product_code_snapshot = "ERP-OTHER-CODE"
        self.product_line.save(update_fields=["product_code_snapshot"])
        with self.assertRaisesMessage(ValidationError, "产品编号与所选生产任务产品不一致"):
            create_bom(product_line=self.product_line, creation_method="IMPORT",
                       actor_employee=self.employee, uploaded_file=self.workbook_bytes(product_name="订单简称"))
        self.assertFalse(Bom.objects.exists())
