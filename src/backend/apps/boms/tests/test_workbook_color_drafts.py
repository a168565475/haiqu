"""虚构用料表经预览、员工确认和整批回读。"""
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from openpyxl import Workbook
from rest_framework.test import APITestCase

from apps.files.models import BusinessFile

from ..models import Bom, BomImportDraftReceipt, BomLine, BomStatus
from .test_import_plan_drafts import DraftFixtures


BASE = "/api/v1/boms/"


def workbook_bytes(*, quantity=20):
    book = Workbook()
    sheet = book.active
    sheet.title = "用料"
    for cell, value in {
        "A2": "产品编号", "C2": "DEMO01", "A3": "产品名称", "C3": "示例成品",
        "A4": "产品规格", "C4": "60×80", "E4": "生产单号", "H4": "HT29991",
        "A5": "产品数量", "C5": quantity, "A6": "所有材料按生产单要求采购",
        "A8": "配件清单", "A9": "序号", "B9": "类别", "D9": "配件名称", "E9": "规格",
        "I9": "单耗", "J9": "订单量", "K9": "单位",
        "A10": 1, "B10": "五金件", "D10": "连接块", "E10": "小号", "I10": 2, "J10": quantity, "K10": "个",
    }.items():
        sheet[cell] = value
    for start, color in [(12, "红色"), (16, "蓝色")]:
        sheet[f"A{start}"] = color + "面辅料清单"
        for col, label in {"A": "序号", "B": "配件名称", "D": "裁片名称", "G": "裁片量", "H": "原材料",
                           "K": "单位", "L": "单采购量", "M": "订单量", "N": "总采购量"}.items():
            sheet[f"{col}{start+1}"] = label
        for col, value in {"A": 1, "B": "椅面", "D": f"{color}椅面大片", "G": 1,
                           "H": f"{color}300D牛津布/1.5M门幅", "K": "米", "L": 0.5, "M": 10, "N": 5}.items():
            sheet[f"{col}{start+2}"] = value
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


@override_settings(FILE_VIRUS_SCAN_ENABLED=False)
class ColorDraftTests(DraftFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.task.task_number = "HT29991"
        self.task.save()
        self.products.append(self.new_product(2, 10))
        for line, color in zip(self.task.products.order_by("line_number"), ["红色", "蓝色"]):
            line.product_code_snapshot = "DEMO01"
            line.specification_snapshot = "60×80"
            line.color_name_snapshot = color
            line.save()
        self.raw = workbook_bytes()

    def upload(self, raw=None):
        return {"production_task_product_id": self.products[0]["id"],
                "workbook": SimpleUploadedFile("示例用料.xlsx", raw or self.raw)}

    def preview(self):
        response = self.client.post(BASE + "preview-import/", self.upload(), format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        plan = response.data["data"]["color_plan"]
        self.assertEqual(response["ETag"], plan["etag"])
        self.assertEqual(len(plan["blocks"]), 2)
        return plan

    def save(self, plan, *, confirmed=True, assignments=None, raw=None, etag=True):
        if assignments is None:
            assignments = [{"key": b["key"], "product_id": b["product_id"]} for b in plan["blocks"]]
        data = {**self.upload(raw), "token": plan["token"], "assignments": json.dumps(assignments)}
        if confirmed is not None:
            data["confirmed"] = confirmed
        headers = {"HTTP_IF_MATCH": plan["etag"]} if etag else {}
        return self.client.post(BASE + "color-drafts/", data, format="multipart", **headers)

    def test_requires_confirmation_complete_mapping_and_original(self):
        plan = self.preview()
        self.assertFalse(Bom.objects.exists())
        ordinary = self.client.post(BASE, {**self.upload(), "creation_method": "IMPORT"}, format="multipart")
        self.assertEqual(ordinary.status_code, 400)
        for confirmed in (None, False):
            self.assertEqual(self.save(plan, confirmed=confirmed).status_code, 400)
        self.assertEqual(self.save(plan, etag=False).status_code, 428)
        self.assertEqual(self.save(plan, raw=workbook_bytes(quantity=25)).status_code, 400)
        self.assertEqual(self.save({**plan, "token": "invalid"}).status_code, 400)
        wrong = [{"key": b["key"], "product_id": self.products[0]["id"]} for b in plan["blocks"]]
        for values in (wrong, wrong[:1], [{**row, "quantity": 1} for row in wrong]):
            self.assertEqual(self.save(plan, assignments=values).status_code, 400)
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())

    def test_ordinary_preview_and_create_remain_single_product(self):
        from openpyxl import load_workbook

        book = load_workbook(BytesIO(self.raw))
        book.active.delete_rows(16, 3)
        book.active["C5"] = book.active["J10"] = 10
        output = BytesIO()
        book.save(output)
        book.close()
        self.raw = output.getvalue()
        preview = self.client.post(BASE + "preview-import/", self.upload(), format="multipart")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertNotIn("color_plan", preview.data["data"])
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            response = self.client.post(BASE, {**self.upload(), "creation_method": "IMPORT",
                                               "defer_import_material_matching": True}, format="multipart")
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(Bom.objects.count(), 1)

    def test_manual_exchange_atomic_replay_and_unchanged_task(self):
        plan = self.preview()
        exchanged = [
            {"key": b["key"], "product_id": other["product_id"]}
            for b, other in zip(plan["blocks"], reversed(plan["blocks"]))
        ]
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            saved = self.save(plan, assignments=exchanged)
            self.assertEqual(saved.status_code, 201, saved.data)
            rows = saved.data["data"]["drafts"]
            self.assertFalse(saved.data["data"]["replayed"])
            self.assertEqual({row["product_id"] for row in rows}, {p["id"] for p in self.products})
            self.assertEqual(len(rows), 2)
            for row in rows:
                bom = Bom.objects.get(pk=row["id"])
                self.assertEqual(bom.status, BomStatus.PENDING_CONFIRMATION)
                self.assertIsNone(bom.product_information_confirmed_at)
                self.assertEqual(bom.source_quantity, 10)
                self.assertEqual(bom.order_quantity, 10)
                self.assertEqual(bom.source_sheet_name, "用料")
                self.assertTrue(bom.source_metadata["color_allocation"]["manual_change"])
                self.assertEqual((Path(media) / bom.source_file.storage_key).read_bytes(), self.raw)
                detail = BomLine.objects.filter(section__bom=bom)
                self.assertEqual(detail.get(source_row_number=10).unit_consumption, "2")
                expected = 18 if bom.product_line.color_name_snapshot == "红色" else 14
                self.assertEqual(set(detail.values_list("source_row_number", flat=True)), {10, expected})
            self.assertEqual(Bom.objects.values("source_file").distinct().order_by().count(), 1)
            self.assertEqual(list(self.task.products.order_by("line_number").values_list(
                "color_name_snapshot", "quantity")), [("红色", 10), ("蓝色", 10)])
            retry = self.save(plan, assignments=list(reversed(exchanged)))
            self.assertEqual(retry.status_code, 200, retry.data)
            self.assertTrue(retry.data["data"]["replayed"])
            self.assertEqual(retry.data["data"]["drafts"], rows)
            self.assertEqual(self.save(plan).status_code, 409)
            self.assertEqual(Bom.objects.count(), 2)
            self.assertEqual(BomImportDraftReceipt.objects.count(), 1)

    def test_permissions_employee_and_version_rechecked(self):
        plan = self.preview()
        self.client.force_authenticate(self.employee_user("NO_COLOR", grants=False))
        self.assertEqual(self.save(plan).status_code, 403)
        self.client.force_authenticate(self.employee_user("OTHER_COLOR"))
        self.assertEqual(self.save(plan).status_code, 403)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.save({**plan, "etag": '"expired"'}).status_code, 409)
        self.task.products.filter(line_number=2).update(quantity=20)
        self.assertEqual(self.save(plan).status_code, 409)
        self.assertFalse(Bom.objects.exists())

    def test_existing_bom_blocks_entire_request(self):
        plan = self.preview()
        existing = Bom.objects.create(
            bom_number="DEMO-COLOR-1", production_task=self.task, product_line_id=self.products[1]["id"],
            creation_method="BLANK", status=BomStatus.VERIFIED, order_quantity=10,
        )
        self.assertEqual(self.save(plan).status_code, 409)
        self.assertEqual(list(Bom.objects.values_list("pk", "status")), [(existing.pk, BomStatus.VERIFIED)])

    def test_second_draft_error_rolls_back_both_drafts_receipt_and_file(self):
        from ..workbook_color_drafts import _readback

        plan = self.preview()
        count = 0

        def readback(bom, header):
            nonlocal count
            count += 1
            if count == 2:
                BomLine.objects.filter(section__bom=bom, source_row_number=10).update(unit_consumption="7")
            return _readback(bom, header)

        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media), \
                patch("apps.boms.workbook_color_drafts._readback", side_effect=readback):
            self.assertEqual(self.save(plan).status_code, 409)
            self.assertEqual(count, 2)
            self.assertFalse(Bom.objects.exists())
            self.assertFalse(BomImportDraftReceipt.objects.exists())
            self.assertFalse(BusinessFile.objects.filter(original_name="示例用料.xlsx").exists())
            self.assertFalse(any(p.is_file() for p in Path(media).rglob("*")))
