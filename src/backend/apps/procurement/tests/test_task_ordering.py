from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.boms.confirmations import keep_confirmed_content, record_confirmation
from apps.boms.models import BomSectionType, BomStatus
from apps.boms.services import delete_locked_boms
from apps.core.menu_todos import _purchases_to_order
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.organizations.models import Employee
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

    def confirm_again(self, *boms, reason="改用量"):
        for bom in boms:
            bom.refresh_from_db()
            saved = record_confirmation(bom, reason=reason, actor_employee=self.employee, confirmed_at=timezone.now())
            refresh_after_bom_confirmed(bom, actor_employee=self.employee, request=None, changes=saved.changes)

    def change_red(self, quantity):
        """红款螺钉改总数再确认，走的是确认 BOM 时的同两步。"""
        keep_confirmed_content(self.red_bom)
        self.red_screw.budget_quantity = quantity
        self.red_screw.save(update_fields=["budget_quantity", "updated_at"])
        self.confirm_again(self.red_bom)

    def note(self, page):
        return page["bom_changes"][0]["changes"][0].get("note")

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

    def test_finished_line_follows_the_bom_and_only_the_difference_is_bought(self):
        """已下完单的料：BOM 加量就回到待下单，建议量是差额；补完又是已采购。"""
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.assertEqual(self.row()["status"], "DONE")
        self.change_red("1800")
        self.assertEqual(self.row(status="OPEN")["status"], "PURCHASING")
        request = type("Request", (), {"user": self.user, "employee": self.employee})()
        self.assertEqual(self.meta["total"], self.meta["open_count"])
        self.assertEqual(_purchases_to_order(request, timezone.localdate()), self.meta["open_count"])

        page = self.open()
        current, = page["lines"]
        self.assertEqual((current["id"], current["is_ordered"]), (line["id"], False))
        self.assertEqual(Decimal(current["required_quantity"]), 2200)
        self.assertEqual(Decimal(current["remaining_purchase_quantity"]), 200)
        self.assertEqual(self.note(page), "2000 PCS，还差 200 PCS")
        self.ok(self.place([self.terms(current, actual_purchase_quantity="200")]))
        self.assertEqual(self.row()["status"], "DONE")

    def test_less_in_the_bom_leaves_the_order_alone_and_says_how_much_is_extra(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.change_red("1000")
        page = self.open()
        self.assertTrue(page["lines"][0]["is_ordered"])
        self.assertEqual(self.note(page), "2000 PCS，比 BOM 多 600 PCS")
        self.assertEqual(self.row()["status"], "DONE")
        self.assertEqual(PurchaseOrderLine.objects.get().actual_purchase_quantity, 2000)

    def test_finished_material_replaced_in_bom_stays_ordered_and_new_one_is_offered(self):
        self.blue_bom.sections.get().lines.all().delete()
        self.add_hardware("蓝款垫片", self.blue_bom, number=1)
        self.open()
        lines = {line["source_snapshot"]["part_name_snapshot"]: line for line in self.open()["lines"]}
        old = lines[self.red_screw.part_name]
        self.ok(self.place([self.terms(old, actual_purchase_quantity="1600")]))
        keep_confirmed_content(self.red_bom)
        replacement = self.add_hardware("红款新螺丝", self.red_bom, number=9)
        kept = {key: getattr(self.red_screw, key) for key in ("material_catalog", "material_selection_snapshot", "part_name")}
        for key in kept:
            setattr(self.red_screw, key, getattr(replacement, key))
        replacement.delete()
        self.red_screw.budget_quantity = "1600"
        self.red_screw.save()
        self.confirm_again(self.red_bom, reason="换料")
        page = self.open()
        current = {line["id"]: line for line in page["lines"]}
        self.assertTrue(current[old["id"]]["is_ordered"])
        self.assertEqual(self.note(page), "1600 PCS，BOM 已不用")
        self.assertEqual(len([line for line in page["lines"] if not line["is_ordered"]]), 2)

        # 又换回来：认回原来那一行，不能按全量再买一遍。
        for key, value in kept.items():
            setattr(self.red_screw, key, value)
        self.red_screw.budget_quantity = "1700"
        self.red_screw.save()
        self.confirm_again(self.red_bom, reason="换回来")
        page = self.open()
        line = next(line for line in page["lines"] if line["id"] == old["id"])
        self.assertEqual(Decimal(line["remaining_purchase_quantity"]), 100)
        self.assertEqual(len(page["lines"]), 2)

    def test_shared_material_dropped_by_one_product_says_how_much_is_extra(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        keep_confirmed_content(self.blue_bom)
        self.blue_bom.sections.get().lines.all().delete()
        self.confirm_again(self.blue_bom)
        page = self.open()
        self.assertEqual(page["bom_changes"][0]["changes"][0]["kind"], "REMOVED")
        self.assertEqual(self.note(page), "2000 PCS，比 BOM 多 400 PCS")
        self.assertTrue(page["lines"][0]["is_ordered"])

    def test_material_deleted_and_added_back_is_not_bought_twice(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        for screw in type(self.red_screw).objects.filter(section__bom__in=[self.red_bom, self.blue_bom]):
            screw.component_identity = uuid4()
            screw.save(update_fields=["component_identity"])
        self.confirm_again(self.red_bom, self.blue_bom)
        current, = self.open()["lines"]
        self.assertEqual((current["id"], current["is_ordered"]), (line["id"], True))
        self.assertEqual(self.row()["status"], "DONE")

    def test_old_order_without_its_source_list_is_left_alone_but_the_gap_is_shown(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        saved = PurchaseOrderLine.objects.get()
        saved.calculation_snapshot.pop("group_source_contributions")
        saved.save(update_fields=["calculation_snapshot"])
        self.change_red("1800")
        page = self.open()
        self.assertTrue(page["lines"][0]["is_ordered"])
        self.assertEqual(self.note(page), "2000 PCS，还差 200 PCS，点“再买一些”补")

    def rename_red(self, quantity):
        """红款螺钉的品名归档，BOM 改用新品名；属性一样，还是同一种料。"""
        old = self.red_screw.material_catalog
        new = MaterialCatalog.objects.create(category_key="HARDWARE", template_key="HARDWARE", name="十字平头螺钉")
        new.allowed_units.create(scope="BASE", unit=self.inventory_material.unit)
        for value in old.attribute_values.all():
            new.attribute_values.create(scope=value.scope, field_key=value.field_key, value=value.value)
        MaterialCatalog.objects.filter(pk=old.pk).update(archived_at=timezone.now(), replacement_catalog=new)
        selected = self.red_screw.material_selection_snapshot
        keep_confirmed_content(self.red_bom)
        self.red_screw.material_catalog = new
        self.red_screw.material_selection_snapshot = build_material_snapshot(
            catalog=new, scope="BASE", processing_state="RAW", attributes=selected["attributes"], unit_id=selected["unit_id"],
            required_fields=list(selected["attributes"]))
        self.red_screw.budget_quantity = quantity
        self.red_screw.save()
        self.confirm_again(self.red_bom)

    def test_renamed_material_already_bought_is_not_bought_again(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.rename_red("1600")
        page = self.open()
        self.assertEqual([(row["id"], row["is_ordered"]) for row in page["lines"]], [(line["id"], True)])
        self.assertEqual(page["bom_changes"], [], "只是品名档案换了，不算改动")
        self.assertEqual(self.row()["status"], "DONE")

    def test_renamed_material_with_more_needed_buys_the_difference_under_the_ordered_name(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line)]))
        self.rename_red("1800")
        current, = self.open()["lines"]
        self.assertEqual((current["id"], current["compatibility_issues"]), (line["id"], []))
        self.assertEqual(Decimal(current["remaining_purchase_quantity"]), 200)
        self.ok(self.place([self.terms(current, actual_purchase_quantity="200")]))
        first, second = PurchaseOrderLine.objects.order_by("created_at")
        self.assertEqual(first.material_catalog_id, second.material_catalog_id)
        self.assertEqual(self.open()["lines"][0]["compatibility_issues"], [])
        self.assertEqual(self.row()["status"], "DONE")

    def test_old_order_still_offers_the_new_material_when_the_bom_changes_it(self):
        self.blue_bom.sections.get().lines.all().delete()
        self.add_hardware("蓝款垫片", self.blue_bom, number=1)
        page = self.open()
        old = next(row for row in page["lines"] if row["source_snapshot"]["part_name_snapshot"] == self.red_screw.part_name)
        self.ok(self.place([self.terms(old, actual_purchase_quantity="1600")]))
        saved = PurchaseOrderLine.objects.get()
        saved.calculation_snapshot.pop("group_source_contributions")
        saved.save(update_fields=["calculation_snapshot"])
        keep_confirmed_content(self.red_bom)
        other = self.add_hardware("尼龙螺母", self.red_bom, number=9)
        for key in ("material_catalog", "material_selection_snapshot", "part_name"):
            setattr(self.red_screw, key, getattr(other, key))
        other.delete()
        self.red_screw.save()
        self.confirm_again(self.red_bom)
        page = self.open()
        state = {row["source_snapshot"]["part_name_snapshot"]: row for row in page["lines"]}
        self.assertTrue(state[old["source_snapshot"]["part_name_snapshot"]]["is_ordered"])
        self.assertFalse(state["尼龙螺母"]["is_ordered"])
        self.assertEqual(self.note(page), "1600 PCS，BOM 已不用")
        # 新料能照常下单，再打开也不会变样。
        self.ok(self.place([self.terms(state["尼龙螺母"], actual_purchase_quantity="1600")]))
        self.confirm_again(self.red_bom)
        state = {row["source_snapshot"]["part_name_snapshot"]: row for row in self.open()["lines"]}
        self.assertTrue(state["尼龙螺母"]["is_ordered"])
        self.assertEqual([row["compatibility_issues"] for row in state.values()], [[], [], []])

    # ---- BOM 修改提示 ----
    def test_bom_change_is_announced_until_seen_and_again_after_the_next_one(self):
        self.change_red("1700")
        self.assertEqual([item["is_new"] for item in self.open()["bom_changes"]], [False], "打开以前改过的不提示")
        self.change_red("1800")
        page = self.open()
        self.assertEqual([item["is_new"] for item in page["bom_changes"]], [True, False])
        latest = page["bom_changes"][0]
        self.assertEqual((latest["reason"], latest["employee_name"]), ("改用量", self.employee.display_name))
        self.assertEqual((latest["changes"][0]["before"], latest["changes"][0]["after"]), ("共 1700 PCS", "共 1800 PCS"))
        etag = self.etag
        page = self.ok(self.client.post(f"{self.url}bom-changes-seen/", {"until": latest["recorded_at"]}, format="json"))
        self.assertFalse(any(item["is_new"] for item in page["bom_changes"]))
        self.assertEqual(self.etag, etag, "收起提示不算改采购单")
        self.change_red("1900")
        self.assertTrue(self.open()["bom_changes"][0]["is_new"])

    def test_order_marked_offline_still_announces_changes(self):
        self.open()
        self.ok(self.client.post(f"{self.url}offline/", {"offline": True}, format="json"))
        self.change_red("1800")
        page = self.open()
        self.assertTrue(page["bom_changes"][0]["is_new"])
        self.assertNotIn("note", page["bom_changes"][0]["changes"][0])
        self.assertEqual(Decimal(page["lines"][0]["required_quantity"]), 2000)

    def test_skipped_material_says_so_when_the_bom_needs_more(self):
        line = self.open()["lines"][0]
        self.ok(self.post("skip", {"line_id": line["id"], "reason": "IN_STOCK"}))
        self.change_red("1800")
        self.assertEqual(self.note(self.open()), "不买（有库存）")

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

    # ---- 采购标“有问题”，和给 BOM 看的采购情况 ----
    def flag(self, line, reason="QUANTITY", note=""):
        return self.post("flag", {"line_id": line["id"], "reason": reason, "note": note})

    def bom_flags(self, *boms):
        ids = ",".join(str(bom.pk) for bom in boms)
        return self.bom_maker().get(f"/api/v1/boms/purchase-flags/?ids={ids}").data["data"]

    def results(self, bom):
        return self.bom_maker().get(f"/api/v1/boms/{bom.pk}/purchase-results/").data["data"]

    def bom_maker(self):
        """只有看 BOM 的权限就够，不用有采购权限。"""
        users = type(self.user).objects
        user = users.filter(username="bom-maker").first()
        if user is None:
            user = users.create_user(username="bom-maker", password=None)
            Employee.objects.create(user=user, employee_code="BOMMAKER", display_name="做 BOM 的人")
            user.user_permissions.set(Permission.objects.filter(
                content_type__app_label="boms", codename__in=["view_bom", "view_all_bom"]))
        client = APIClient()
        client.force_authenticate(users.get(pk=user.pk))
        return client

    def test_flagged_line_cannot_be_ordered_but_the_rest_can_and_the_task_stays_open(self):
        self.add_hardware("蝶形螺母", self.red_bom)
        screw, nut = sorted(self.open()["lines"], key=lambda row: row["source_snapshot"]["part_name_snapshot"] == "蝶形螺母")
        self.ok(self.post("save", {"lines": [self.terms(screw)]}))
        page = self.ok(self.flag(screw, note="少算了两颗"))
        flagged = next(row for row in page["lines"] if row["id"] == screw["id"])
        self.assertEqual((flagged["problem_reason"], flagged["problem_text"]), ("QUANTITY", "用量不对。少算了两颗"))
        self.assertEqual(flagged["terms"]["unit_price"], "0.03", "已填的内容留着")
        self.assertEqual(self.place([self.terms(screw)]).status_code, 409)
        self.ok(self.place([self.terms(nut, actual_purchase_quantity="800")]))
        row = self.row(status="OPEN")
        self.assertEqual((row["status"], row["progress_percent"]), ("PURCHASING", 50))
        request = type("Request", (), {"user": self.user, "employee": self.employee})()
        self.assertEqual(_purchases_to_order(request, timezone.localdate()), self.meta["total"])

        # 两张 BOM 都用这种螺钉，各自那一行都标出来。
        flags = self.bom_flags(self.red_bom, self.blue_bom)
        self.assertEqual({pk: [item["bom_line_id"] for item in rows] for pk, rows in flags.items()},
                         {str(self.red_bom.pk): [str(self.red_screw.pk)],
                          str(self.blue_bom.pk): [str(self.blue_bom.sections.get().lines.get().pk)]})
        self.assertEqual(flags[str(self.red_bom.pk)][0]["message"],
                         f"配件类第 1 行「十字螺钉」：采购说用量不对。少算了两颗（{self.employee.display_name}）")

        page = self.ok(self.flag(screw, reason=""))
        self.assertEqual(next(row for row in page["lines"] if row["id"] == screw["id"])["problem_text"], "")
        self.assertEqual(self.bom_flags(self.red_bom), {})
        self.ok(self.place([self.terms(screw)]))
        self.assertEqual(self.row()["status"], "DONE")

    def test_flag_goes_away_only_when_the_bom_changes_that_line(self):
        nut = self.add_hardware("蝶形螺母", self.red_bom)
        lines = {row["source_snapshot"]["part_name_snapshot"]: row for row in self.open()["lines"]}
        self.ok(self.flag(lines["十字螺钉"], "SPECIFICATION"))
        keep_confirmed_content(self.red_bom)
        nut.budget_quantity = "900"
        nut.save(update_fields=["budget_quantity", "updated_at"])
        self.confirm_again(self.red_bom)
        self.assertEqual(PurchaseGroupLine.objects.exclude(problem_reason="").count(), 1, "没改到的行，标记留着")
        self.change_red("1800")
        self.assertFalse(PurchaseGroupLine.objects.exclude(problem_reason="").exists())
        line = next(row for row in self.open()["lines"] if row["id"] == lines["十字螺钉"]["id"])
        self.assertEqual((line["problem_text"], Decimal(line["required_quantity"])), ("", 2200))
        self.assertTrue(AuditLog.objects.filter(action="LINE_FLAG_ANSWERED").exists())

    def test_finished_or_skipped_line_cannot_be_flagged(self):
        line = self.open()["lines"][0]
        self.ok(self.post("skip", {"line_id": line["id"], "reason": "IN_STOCK"}))
        self.assertEqual(self.flag(line).status_code, 409)
        self.ok(self.post("skip", {"line_id": line["id"], "reason": ""}))
        self.ok(self.place([self.terms(line)]))
        self.assertEqual(self.flag(line).status_code, 409)

    def test_bom_shows_only_lines_where_purchasing_differs(self):
        self.assertEqual(self.results(self.red_bom), [], "还没开始采购")
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line, actual_purchase_quantity="500")]))
        self.assertEqual(self.results(self.red_bom), [], "买了一部分还在进行中，不算不一样")
        self.ok(self.place([self.terms(line, actual_purchase_quantity="1700")]))
        row, = self.results(self.red_bom)
        self.assertEqual({key: row[key] for key in ("name", "required", "ordered", "result")},
                         {"name": "十字螺钉", "required": "2000 PCS", "ordered": "2200 PCS", "result": "多下 200 PCS（和另外 1 款合并下单）"})
        self.assertFalse({"supplier", "supplier_name", "unit_price"} & set(row))
        self.assertEqual(self.results(self.blue_bom)[0]["result"], row["result"])

    def test_bom_shows_skipped_and_flagged_lines_and_nothing_when_equal(self):
        line = self.open()["lines"][0]
        self.ok(self.post("skip", {"line_id": line["id"], "reason": "IN_STOCK"}))
        self.assertEqual([(row["ordered"], row["result"]) for row in self.results(self.red_bom)],
                         [("", "不买：有库存（和另外 1 款合并下单）")])
        self.ok(self.post("skip", {"line_id": line["id"], "reason": ""}))
        self.ok(self.flag(line, "MATERIAL"))
        self.assertIn("采购说物料选错", self.results(self.red_bom)[0]["result"])
        self.ok(self.flag(line, ""))
        self.ok(self.place([self.terms(line)]))
        self.assertEqual(self.results(self.red_bom), [])

    def test_purchase_finished_by_hand_shows_what_was_not_bought(self):
        line = self.open()["lines"][0]
        self.ok(self.place([self.terms(line, actual_purchase_quantity="1500")]))
        PurchaseGroup.objects.update(manual_completed_at=timezone.now())
        self.assertIn("少下 500 PCS", self.results(self.red_bom)[0]["result"])
        PurchaseGroup.objects.update(ordered_offline=True)
        self.assertEqual(self.results(self.red_bom), [], "在系统外买的，买了多少不知道")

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

    def test_whole_category_is_marked_at_once_or_not_at_all(self):
        self.add_hardware("蝶形螺母", self.red_bom)
        lines = self.open()["lines"]
        ids = [line["id"] for line in lines]
        self.assertEqual(len(ids), 2)
        page = self.ok(self.post("flag", {"line_ids": ids, "reason": "SPECIFICATION", "note": "没有这个长度"}))
        self.assertEqual({line["problem_text"] for line in page["lines"]}, {"规格没法下单。没有这个长度"})
        self.assertEqual(AuditLog.objects.filter(action="LINE_FLAGGED").count(), 2)
        page = self.ok(self.post("skip", {"line_ids": ids, "reason": "SUPPLIED"}))
        self.assertEqual({(line["skip_reason"], line["problem_text"]) for line in page["lines"]}, {("SUPPLIED", "")})
        self.ok(self.post("skip", {"line_ids": ids, "reason": ""}))

        # 有一样标不了，整次都不生效，并说清楚是哪一样。
        self.ok(self.place([self.terms(lines[1], actual_purchase_quantity=lines[1]["required_quantity"])]))
        done = lines[1]["source_snapshot"]["part_name_snapshot"]
        refused = self.post("flag", {"line_ids": ids, "reason": "QUANTITY"})
        self.assertEqual(refused.status_code, 409)
        self.assertIn(f"「{done}」已经下完单了", str(refused.data))
        self.assertFalse(PurchaseGroupLine.objects.exclude(problem_reason="").exists())
        self.assertEqual(self.post("skip", {"line_ids": [ids[0], str(uuid4())], "reason": "OTHER"}).status_code, 404)
        self.assertFalse(PurchaseGroupLine.objects.exclude(skip_reason="").exists())
        self.assertEqual(self.post("skip", {"reason": "OTHER"}).status_code, 400)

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
