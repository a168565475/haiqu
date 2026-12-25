from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.boms.models import BomSectionType, BomStatus
from apps.boms.services import delete_locked_boms
from apps.core.menu_todos import _purchases_to_order
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.production_tasks.models import ProductionTask

from ..models import (
    PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderLine, Supplier, SupplierPurchaseSheet,
)
from ..task_order_selectors import task_order_states
from ..task_ordering import refresh_after_bom_confirmed
from .test_multi_product_purchase import MultiProductPurchaseFixture


BASE = "/api/v1/purchase-task-orders/"


class TaskOrderingTests(MultiProductPurchaseFixture, APITestCase):
    """任务单里两款产品：红款螺钉 1600，蓝款螺钉 400，是同一种料。"""

    def setUp(self):
        super().setUp()
        type(self.red_bom).objects.update(confirmed_at=timezone.now())
        self.other_supplier = Supplier.objects.create(
            supplier_number="GYS90003", supplier_type="MATERIAL", supplier_categories=["HARDWARE"], supplier_name="乙五金厂",
            payment_cycle="MONTHLY", phone="13800000003")
        self.url = f"{BASE}{self.task.pk}/"

    # ---- 小工具 ----
    def ok(self, response, status=200):
        self.assertEqual(response.status_code, status, response.data)
        if response.has_header("ETag"):
            self.etag = response["ETag"]
        return response.data["data"]

    def open(self):
        return self.ok(self.client.post(f"{self.url}open/"))

    def post(self, name, data):
        return self.client.post(f"{self.url}{name}/", data, format="json", HTTP_IF_MATCH=self.etag)

    def terms(self, line, **changes):
        return {"id": line["id"], "supplier_id": str(self.supplier.pk), "actual_purchase_quantity": "2000", "unit_price": "0.03",
                "delivery_date": (timezone.localdate() + timedelta(days=7)).isoformat(), **changes}

    def place(self, lines, *, line_ids=None, **changes):
        return self.post("place", {"request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": lines,
                                   "line_ids": line_ids or [line["id"] for line in lines], **changes})

    def row(self, **query):
        response = self.client.get(BASE, query)
        self.ok(response)
        self.meta = response.data["meta"]
        return next((row for row in response.data["data"] if row["production_task_id"] == str(self.task.pk)), None)

    def add_hardware(self, name, bom, quantity="800", number=2):
        catalog = MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name=name)
        unit = self.inventory_material.unit
        catalog.allowed_units.create(scope="BASE", unit=unit)
        catalog.attribute_values.create(scope="BASE", field_key="specification", value="M6")
        selected = build_material_snapshot(catalog=catalog, scope="BASE", processing_state="RAW",
            attributes={"specification": "M6"}, unit_id=unit.pk, required_fields=["specification"])
        return bom.sections.get().lines.create(line_number=number, part_name=name, category="五金件", unit="PCS",
            budget_quantity=quantity, material_catalog=catalog, material_selection_snapshot=selected)

    def confirm_again(self, *boms):
        for bom in boms:
            bom.refresh_from_db()
            refresh_after_bom_confirmed(bom, actor_employee=self.employee, request=None)

    # ---- 列表和打开 ----
    def test_confirmed_task_appears_without_creating_anything_and_opens_into_one_order(self):
        row = self.row()
        self.assertEqual((row["status"], row["progress_percent"]), ("PENDING", 0))
        self.assertEqual(set(row["products"][0]), {"product_name", "specification", "color_name", "material", "quantity", "unit_name"})
        self.assertFalse(PurchaseGroup.objects.exists())

        page = self.open()
        self.assertEqual(len(page["lines"]), 1)
        self.assertEqual(Decimal(page["lines"][0]["required_quantity"]), 2000)
        self.assertEqual(PurchaseGroup.objects.count(), 1)
        etag = self.etag
        self.open()
        self.assertEqual(self.etag, etag, "没有变化时再打开不应改动采购单")

    def test_only_verified_boms_are_offered_and_later_confirmation_joins_the_same_order(self):
        type(self.blue_bom).objects.filter(pk=self.blue_bom.pk).update(status=BomStatus.PENDING_CONFIRMATION)
        page = self.open()
        self.assertEqual(Decimal(page["lines"][0]["required_quantity"]), 1600)
        self.assertEqual([item["blocked_reason"] for item in page["products"]], ["", "BOM 还没确认"])
        self.assertEqual(page["lines"][0]["blocked_reason"], "")

        type(self.blue_bom).objects.filter(pk=self.blue_bom.pk).update(status=BomStatus.VERIFIED)
        self.confirm_again(self.blue_bom)
        line = PurchaseGroupLine.objects.get()
        self.assertEqual(line.required_quantity, 2000)

    def test_long_confirmed_task_is_listed_like_any_other(self):
        type(self.red_bom).objects.update(confirmed_at=timezone.now() - timedelta(days=300))
        self.assertEqual(self.row()["status"], "PENDING")

    def test_badge_equals_the_open_list(self):
        request = type("Request", (), {"user": self.user, "employee": self.employee})()
        self.assertIsNotNone(self.row(status="OPEN"))
        self.assertEqual(self.meta["total"], self.meta["open_count"])
        self.assertEqual(_purchases_to_order(request, timezone.localdate()), self.meta["open_count"])

    # ---- BOM 变化 ----
    def test_unordered_line_follows_reconfirmed_bom_and_keeps_supplier(self):
        line = self.open()["lines"][0]
        self.ok(self.post("save", {"lines": [self.terms(line)]}))
        self.red_screw.budget_quantity = "1800"
        self.red_screw.save(update_fields=["budget_quantity", "updated_at"])
        self.confirm_again(self.red_bom)
        current = self.open()["lines"][0]
        self.assertEqual(current["id"], line["id"])
        self.assertEqual(Decimal(current["required_quantity"]), 2200)
        self.assertEqual(current["terms"]["supplier_id"], str(self.supplier.pk))
        self.assertNotIn("actual_purchase_quantity", current["terms"], "需求变了，旧数量不能留着")

    def test_ordered_line_does_not_move_when_bom_changes(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.red_screw.budget_quantity = "1000"
        self.red_screw.save(update_fields=["budget_quantity", "updated_at"])
        self.confirm_again(self.red_bom)
        current = self.open()["lines"][0]
        self.assertTrue(current["is_ordered"])
        self.assertEqual(Decimal(current["required_quantity"]), 2000)

    def test_partly_ordered_line_recalculates_only_what_is_left(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line, actual_purchase_quantity="500")]))
        self.red_screw.budget_quantity = "1800"
        self.red_screw.save(update_fields=["budget_quantity", "updated_at"])
        self.confirm_again(self.red_bom)
        current = self.open()["lines"][0]
        self.assertEqual(current["compatibility_issues"], [])
        self.assertEqual(Decimal(current["remaining_purchase_quantity"]), 1700)

    def test_removed_and_added_bom_lines_are_followed(self):
        extra = self.add_hardware("蝶形螺母", self.red_bom)
        self.assertEqual(len(self.open()["lines"]), 2)
        extra.delete()
        self.add_hardware("垫片", self.red_bom)
        self.confirm_again(self.red_bom)
        names = {line["source_snapshot"]["part_name_snapshot"] for line in self.open()["lines"]}
        self.assertEqual(names, {"十字螺钉", "垫片"})

    def test_partly_ordered_material_replaced_in_bom_leaves_only_the_new_material(self):
        nut = self.add_hardware("蝶形螺母", self.red_bom)
        lines = {line["source_snapshot"]["part_name_snapshot"]: line for line in self.open()["lines"]}
        self.ok(self.place([self.terms(lines["蝶形螺母"], actual_purchase_quantity="300")]))
        other = self.add_hardware("尼龙螺母", self.red_bom, number=3)
        nut.material_catalog, nut.material_selection_snapshot = other.material_catalog, other.material_selection_snapshot
        nut.part_name = "尼龙螺母"
        nut.save()
        other.delete()
        for _ in range(2):  # 再对齐一次，结果不能变
            self.confirm_again(self.red_bom)
            state = {line["source_snapshot"]["part_name_snapshot"]: line for line in self.open()["lines"]}
            self.assertTrue(state["蝶形螺母"]["is_ordered"])
            self.assertEqual(Decimal(state["尼龙螺母"]["remaining_purchase_quantity"]), 800)

    def test_shared_material_waits_while_one_bom_is_being_changed(self):
        nut = self.add_hardware("蝶形螺母", self.red_bom)
        page = self.open()
        type(self.blue_bom).objects.filter(pk=self.blue_bom.pk).update(status=BomStatus.PENDING_CONFIRMATION)
        page = self.open()
        lines = {line["source_snapshot"]["part_name_snapshot"]: line for line in page["lines"]}
        self.assertIn("BOM 还没确认", lines["十字螺钉"]["blocked_reason"])
        self.assertEqual(lines["蝶形螺母"]["blocked_reason"], "")
        self.assertEqual(self.place([self.terms(lines["十字螺钉"])]).status_code, 409)
        self.ok(self.place([self.terms(lines["蝶形螺母"], actual_purchase_quantity=nut.budget_quantity)]))

    # ---- 有问题的行 ----
    def test_one_bad_line_does_not_block_the_others(self):
        self.add_hardware("没填用量的螺母", self.red_bom, quantity="")
        page = self.open()
        self.assertEqual([(row["name"], row["reason"]) for row in page["problem_lines"]], [("没填用量的螺母", "没填用量")])
        self.assertEqual(len(page["lines"]), 1)
        self.ok(self.place([self.terms(page["lines"][0])]))
        row = self.row()
        self.assertEqual((row["status"], row["progress_percent"]), ("PURCHASING", 50))

    # ---- 保存和下单 ----
    def test_half_filled_terms_are_kept(self):
        line = self.open()["lines"][0]
        self.ok(self.post("save", {"lines": [{"id": line["id"], "unit_price": "0.0300"}]}))
        self.assertEqual(self.open()["lines"][0]["terms"], {"unit_price": "0.03"})
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_place_confirms_publishes_and_moves_task_to_ordered(self):
        nut = self.add_hardware("蝶形螺母", self.red_bom)
        lines = self.open()["lines"]
        by_name = {line["source_snapshot"]["part_name_snapshot"]: line for line in lines}
        page = self.ok(self.place([
            self.terms(by_name["十字螺钉"]),
            self.terms(by_name["蝶形螺母"], supplier_id=str(self.other_supplier.pk), actual_purchase_quantity=nut.budget_quantity)]))
        self.assertEqual(len(page["suppliers"]), 2)
        self.assertEqual({row["sheet_status"] for row in page["suppliers"]}, {"PUBLISHED"})
        self.assertEqual({row["waiting_line_count"] for row in page["suppliers"]}, {1})
        self.assertEqual(PurchaseOrder.objects.get().status, "PURCHASING")
        row = self.row()
        self.assertEqual((row["status"], row["progress_percent"]), ("DONE", 100))
        self.assertIsNone(self.row(status="OPEN"))

    def test_one_search_finds_orders_in_every_state(self):
        self.assertIsNotNone(self.row(search=self.task.task_number))
        self.assertIsNone(self.row(search=self.supplier.supplier_name))
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line, actual_purchase_quantity="500")]))
        row = self.row(search=self.supplier.supplier_name)
        self.assertEqual((row["status"], row["progress_percent"]), ("PURCHASING", 25))
        self.ok(self.place([self.terms(line, actual_purchase_quantity="1500")]))
        self.assertEqual(self.row(search=self.supplier.supplier_name)["status"], "DONE")
        self.assertIsNone(self.row(search=self.supplier.supplier_name, status="PENDING"))

    def test_only_complete_lines_are_ordered_and_the_rest_stays_filled(self):
        self.add_hardware("蝶形螺母", self.red_bom)
        lines = {line["source_snapshot"]["part_name_snapshot"]: line for line in self.open()["lines"]}
        good = self.terms(lines["十字螺钉"])
        half = {"id": lines["蝶形螺母"]["id"], "unit_price": "1"}
        rejected = self.place([good, half])
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("还差供应商、数量、交期", str(rejected.data))
        self.assertFalse(PurchaseOrder.objects.exists())
        page = self.ok(self.place([good, half], line_ids=[good["id"]]))
        left = {line["id"]: line for line in page["lines"]}
        self.assertEqual(left[half["id"]]["terms"], {"unit_price": "1"})
        self.assertEqual(left[good["id"]]["terms"], {})

    def test_repeated_request_does_not_order_twice(self):
        line = self.open()["lines"][0]
        data = {"request_id": str(uuid4()), "currency_id": str(self.cny.pk), "lines": [self.terms(line)], "line_ids": [line["id"]]}
        etag = self.etag
        first = self.ok(self.post("place", data))
        self.etag = etag
        second = self.ok(self.post("place", data))
        self.assertEqual(first["placed_order_id"], second["placed_order_id"])
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_preview_first_leaves_sheets_as_drafts(self):
        line = self.open()["lines"][0]
        page = self.ok(self.place([self.terms(line)], publish=False))
        self.assertEqual(page["suppliers"][0]["sheet_status"], "DRAFT")
        self.assertEqual(SupplierPurchaseSheet.objects.get().status, "DRAFT")
        self.assertEqual(PurchaseOrder.objects.get().status, "SUBMITTED")

    def test_stale_page_is_rejected(self):
        line = self.open()["lines"][0]
        etag = self.etag
        self.ok(self.post("save", {"lines": [self.terms(line)]}))
        self.etag = etag
        self.assertEqual(self.post("save", {"lines": []}).status_code, 412)

    def test_bom_changed_after_page_was_loaded_blocks_order(self):
        line = self.open()["lines"][0]
        self.red_screw.budget_quantity = "1800"
        self.red_screw.save(update_fields=["budget_quantity", "updated_at"])
        response = self.place([self.terms(line)])
        self.assertEqual(response.status_code, 409)
        self.assertIn("BOM 刚刚改过", str(response.data))
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_buying_more_of_a_finished_line_is_recorded_as_supplement(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.assertEqual(self.place([self.terms(line, actual_purchase_quantity="50")]).status_code, 409)
        self.ok(self.place([self.terms(line, actual_purchase_quantity="50", extra=True)]))
        self.assertEqual(sorted(PurchaseOrder.objects.values_list("batch_type", flat=True)), ["NORMAL", "SUPPLEMENT"])

    # ---- 不买、线下 ----
    def test_skipped_line_leaves_todo_and_can_come_back(self):
        line = self.open()["lines"][0]
        self.ok(self.post("skip", {"line_id": line["id"], "reason": "IN_STOCK"}))
        self.assertEqual(self.row()["status"], "DONE")
        self.assertEqual(self.meta["open_count"], 0)
        self.confirm_again(self.red_bom)
        self.assertEqual(self.open()["lines"][0]["skip_reason"], "IN_STOCK")
        self.ok(self.post("skip", {"line_id": line["id"], "reason": ""}))
        self.assertEqual(self.row()["status"], "PENDING")

    def test_whole_task_offline_and_undo(self):
        self.ok(self.client.post(f"{self.url}offline/", {"offline": True}, format="json"))
        row = self.row()
        self.assertEqual((row["status"], row["progress_percent"], row["ordered_offline"]), ("DONE", 100, True))
        self.assertEqual(self.open()["closed"], "OFFLINE")
        self.ok(self.client.post(f"{self.url}offline/", {"offline": False}, format="json"))
        row = self.row()
        self.assertEqual((row["status"], row["ordered_offline"]), ("PENDING", False))

    # ---- 旧数据 ----
    def test_draft_from_old_page_is_folded_in_with_everything_filled(self):
        self.create_group()
        self.batch("1500", confirm=False)
        page = self.open()
        self.assertFalse(PurchaseOrder.objects.exists())
        terms = page["lines"][0]["terms"]
        self.assertEqual((terms["supplier_id"], terms["actual_purchase_quantity"], terms["unit_price"]),
                         (str(self.supplier.pk), "1500", "2"))
        log = AuditLog.objects.get(object_type="PURCHASE_ORDER", action="DELETED")
        self.assertEqual(log.before_data["lines"][0]["actual_purchase_quantity"], "1500")

    def test_old_single_product_demand_is_upgraded_and_takes_the_second_product(self):
        source = self.payload()["sources"][0]
        self.ok(self.client.post("/api/v1/purchase-groups/", {"production_task_id": str(self.task.pk), **source}, format="json"), 201)
        page = self.open()
        self.assertEqual(Decimal(page["lines"][0]["required_quantity"]), 2000)
        self.assertEqual(PurchaseGroup.objects.count(), 1)

    def test_deleting_a_bom_is_not_blocked_by_an_order_nobody_placed(self):
        self.open()
        delete_locked_boms(task=self.task, boms=[self.blue_bom], actor_employee=self.employee, request=None)
        self.assertEqual(PurchaseGroupLine.objects.get().required_quantity, 1600)
        delete_locked_boms(task=self.task, boms=[self.red_bom], actor_employee=self.employee, request=None)
        self.assertFalse(PurchaseGroup.objects.exists())

    def test_product_bought_before_tasks_had_one_order_is_not_offered_again(self):
        self.create_group()
        order = self.batch("1500", confirm=False)
        PurchaseOrderLine.objects.update(purchase_group_line=None)
        PurchaseOrder.objects.filter(pk=order["id"]).update(
            purchase_group=None, status="PURCHASING", batch_number=None, batch_request_id=None, batch_request_fingerprint="")
        PurchaseGroupLine.objects.all().delete()
        PurchaseGroup.objects.all().delete()
        # 旧单只认得出买的是红款，蓝款照常可以下单，红款不能再下一遍。
        self.assertIsNotNone(self.row())
        page = self.open()
        self.assertIn("以前已经在采购单", page["products"][0]["blocked_reason"])
        self.assertEqual([Decimal(line["required_quantity"]) for line in page["lines"]], [400])

    # ---- 带出上次 ----
    def test_last_supplier_and_price_prefer_same_specification(self):
        line = self.open()["lines"][0]
        self.assertIsNone(line["last_purchase"])
        self.ok(self.place([self.terms(line)]))
        task = self.make_task("SECOND")
        product = self.make_product_line(task, quantity=10)
        self.make_bom(product, section_type=BomSectionType.ACCESSORY, part_name=self.hardware.name, budget_quantity="10",
                      material_catalog=self.hardware, material_selection_snapshot=self.red_screw.material_selection_snapshot)
        page = self.ok(self.client.post(f"{BASE}{task.pk}/open/"))
        last = page["lines"][0]["last_purchase"]
        self.assertEqual((last["supplier_id"], last["unit_price"], last["same_specification"]),
                         (str(self.supplier.pk), "0.0300", True))

    def test_view_permission_alone_cannot_change_anything(self):
        self.open()
        self.user.user_permissions.set(self.user.user_permissions.model.objects.filter(codename="view_purchaseorder"))
        self.user = type(self.user).objects.get(pk=self.user.pk)
        self.client.force_authenticate(self.user)
        self.ok(self.client.get(self.url))
        self.assertEqual(self.client.post(f"{self.url}open/").status_code, 403)
        self.assertEqual(self.post("save", {"lines": []}).status_code, 403)
        self.assertEqual(self.post("place", {}).status_code, 403)
        self.assertEqual(task_order_states([self.task.pk])["status"], {self.task.pk: "PENDING"})
