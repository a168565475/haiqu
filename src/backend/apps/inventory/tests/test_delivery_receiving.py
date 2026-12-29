"""仓管按材料或供应商收一车货：一张表列出各类别，提交后仍按类别各生成入库单。"""
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import MaterialSectionGrant
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.material_catalog.models import MaterialCatalog
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseOrder
from apps.procurement.tests.test_multi_product_purchase import MultiProductPurchaseFixture

from ..models import MaterialInbound, MaterialInboundLine, PublicStockBalance, PublicStockMovement, WarehouseZone

ROOT = "/api/v1/material-inventory/"


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True)
class DeliveryReceivingTests(MultiProductPurchaseFixture, ScopedActorMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.supplier.supplier_categories = ["HARDWARE", "FABRIC"]
        self.supplier.save(update_fields=["supplier_categories"])

    def page(self):
        result = self.client.get(ROOT + "delivery-lines/", {"production_task_id": str(self.task.pk)})
        self.assertEqual(result.status_code, 200, result.data)
        self.assertTrue(result["ETag"])
        return result

    def rows(self, page, section):
        return [row for row in page.data["data"]["lines"] if row["material_section"] == section]

    def body(self, items, **changes):
        return {"production_task_id": str(self.task.pk), "client_request_id": str(uuid4()),
                "inbound_date": timezone.localdate().isoformat(), "remark": "",
                "items": [{"supplier_id": str(self.supplier.pk), "zone_id": str(self.zone.pk), "remark": "", **item}
                          for item in items], **changes}

    def post(self, page, body, expected=201):
        response = self.client.post(ROOT + "deliveries/", body, format="json", HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def order_screws(self, quantity):
        self.create_group()
        order = self.batch(quantity)
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="PURCHASING")
        return order

    def test_one_sheet_covers_two_categories_and_still_makes_one_receipt_each(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        page = self.page()
        screw, = self.rows(page, "HARDWARE")
        fabrics = self.rows(page, "FABRIC")
        self.assertEqual(screw["material_section_display"], "五金")
        self.assertEqual(len(fabrics), 2)
        body = self.body([{"line_key": screw["id"], "received_quantity": "2000"},
                          *({"line_key": row["id"], "received_quantity": "50"} for row in fabrics)])
        result = self.post(page, body)
        receipts = MaterialInbound.objects.order_by("material_section")
        self.assertCountEqual([receipt.material_section_key for receipt in receipts], ["HARDWARE", "FABRIC"])
        self.assertEqual({receipt.status for receipt in receipts}, {"PENDING_QUALITY"})
        self.assertEqual(sum(move.quantity for move in PublicStockMovement.objects.all()), 2100)
        # 同一车货算一次仓库动作：各张入库单的明细都记着同一个提交标识。
        marks = {line.calculation_snapshot.get("task_receipt_id") for line in MaterialInboundLine.objects.all()}
        self.assertEqual(marks, {body["client_request_id"]})
        summary = {row["material_section"]: row for row in result.data["data"]["sections"]}
        self.assertEqual((summary["HARDWARE"]["material_section_display"], summary["HARDWARE"]["line_count"]), ("五金", 1))
        self.assertEqual(summary["FABRIC"]["line_count"], 2)
        self.assertEqual(len(summary["HARDWARE"]["inbound_numbers"]), 1)
        # 没收到结果再点一次：不重复入库；同一个标识换了内容要拦下。
        replayed = self.post(page, body, 200)
        self.assertEqual(replayed.data["data"]["sections"], result.data["data"]["sections"])
        changed = {**body, "items": [{**body["items"][0], "received_quantity": "2001"}, *body["items"][1:]]}
        self.post(page, changed, 409)
        self.assertEqual(MaterialInbound.objects.count(), 2)
        history = self.page().data["data"]["inbounds"]
        self.assertEqual(len(history), 1, "同一车货在收货记录里只算一次")

    def test_unarrived_quantity_follows_what_was_ordered_from_each_supplier(self):
        self.order_screws("800")
        page = self.page()
        screw, = page.data["data"]["lines"]
        ordered, = screw["supplier_totals"]
        self.assertEqual((str(ordered["supplier_id"]), Decimal(ordered["remaining_quantity"])), (str(self.supplier.pk), 800))
        self.assertEqual([str(row["id"]) for row in page.data["data"]["pending_suppliers"]], [str(self.supplier.pk)])
        listed, = self.client.get(ROOT + "procurement-inbound-orders/").data["data"]
        self.assertEqual(listed["pending_suppliers"], [self.supplier.supplier_name])
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "300"}]))
        page = self.page()
        ordered, = page.data["data"]["lines"][0]["supplier_totals"]
        self.assertEqual(Decimal(ordered["remaining_quantity"]), 500)
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "500"}]))
        page = self.page()
        self.assertEqual(Decimal(page.data["data"]["lines"][0]["supplier_totals"][0]["remaining_quantity"]), 0)
        self.assertEqual(page.data["data"]["pending_suppliers"], [])
        listed, = self.client.get(ROOT + "procurement-inbound-orders/").data["data"]
        self.assertEqual(listed["pending_suppliers"], [])
        self.assertEqual(PublicStockBalance.objects.get().quantity, 800)

    def test_goods_without_a_purchase_have_no_unarrived_quantity(self):
        screw, = self.page().data["data"]["lines"]
        self.assertEqual(screw["supplier_totals"], [])
        self.assertEqual(self.page().data["data"]["pending_suppliers"], [])

    def test_supplier_ordered_from_can_deliver_even_without_the_category_ticked(self):
        self.order_screws("800")
        self.supplier.supplier_categories = ["FABRIC"]
        self.supplier.save(update_fields=["supplier_categories"])
        page = self.page()
        screw, = page.data["data"]["lines"]
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "800"}]))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 800)
        # 没向它下过单的，仍然要求档案里勾了这一类。
        page = self.page()
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "5",
                                    "supplier_id": str(self.disabled_supplier.pk)}]), 400)

    def test_disabled_supplier_cannot_deliver_even_after_an_order(self):
        self.order_screws("800")
        self.supplier.is_disabled = True
        self.supplier.save(update_fields=["is_disabled"])
        page = self.page()
        screw, = page.data["data"]["lines"]
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "800"}]), 400)
        self.assertFalse(MaterialInbound.objects.exists())
        self.assertFalse(PublicStockMovement.objects.exists())

    def test_order_closed_short_by_purchasing_is_no_longer_waited_for(self):
        order = self.order_screws("800")
        page = self.page()
        screw, = page.data["data"]["lines"]
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "780"}]))
        waiting, = self.page().data["data"]["lines"][0]["supplier_totals"]
        self.assertEqual(Decimal(waiting["remaining_quantity"]), 20)
        # 采购把这张单结案了：差的 20 不会再来，收货表和列表都不该再等这家。
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="COMPLETED")
        page = self.page()
        closed, = page.data["data"]["lines"][0]["supplier_totals"]
        self.assertEqual((Decimal(closed["purchased_quantity"]), Decimal(closed["remaining_quantity"])), (800, 0))
        self.assertEqual(page.data["data"]["pending_suppliers"], [])
        listed, = self.client.get(ROOT + "procurement-inbound-orders/").data["data"]
        self.assertEqual(listed["pending_suppliers"], [])

    def test_stale_page_or_missing_version_changes_nothing(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        page = self.page()
        screw, = self.rows(page, "HARDWARE")
        fabric = self.rows(page, "FABRIC")[0]
        body = self.body([{"line_key": screw["id"], "received_quantity": "100"},
                          {"line_key": fabric["id"], "received_quantity": "10"}])
        missing = self.client.post(ROOT + "deliveries/", body, format="json")
        self.assertEqual(missing.status_code, 428, missing.data)
        self.red_screw.budget_quantity = "1700"
        self.red_screw.save(update_fields=["budget_quantity"])
        self.post(page, body, 412)
        unknown = self.body([{"line_key": "0" * 64, "received_quantity": "1"}])
        self.post(self.page(), unknown, 400)
        self.assertFalse(MaterialInbound.objects.exists())
        self.assertFalse(PublicStockMovement.objects.exists())

    def test_a_failing_category_rolls_back_the_whole_delivery(self):
        self.add_fabrics([("黑", "B1"), ("黑", "B2")])
        page = self.page()
        screw, = self.rows(page, "HARDWARE")
        fabric = self.rows(page, "FABRIC")[0]
        # 面料行交了根数，计量方式不对；五金行本身没问题，也不能先入库。
        body = self.body([{"line_key": screw["id"], "received_quantity": "100"},
                          {"line_key": fabric["id"], "received_bar_count": 3}])
        self.post(page, body, 400)
        self.assertFalse(MaterialInbound.objects.exists())
        self.assertFalse(PublicStockMovement.objects.exists())

    def screw_catalog(self):
        return MaterialCatalog.objects.get(pk=self.page().data["data"]["lines"][0]["material_catalog_id"])

    def suggested(self):
        screw, = self.page().data["data"]["lines"]
        return screw["suggested_zone_id"]

    def receive_screws(self, zone=None):
        page = self.page()
        screw, = page.data["data"]["lines"]
        return self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "10",
                                           "zone_id": str((zone or self.zone).pk)}]))

    def second_floor(self):
        return WarehouseZone.objects.create(warehouse=self.zone.warehouse, zone_name="另一层")

    def test_first_receipt_teaches_the_material_its_place_for_everyone(self):
        other = self.second_floor()
        self.assertIsNone(self.suggested())
        self.receive_screws(other)
        catalog = self.screw_catalog()
        self.assertEqual(catalog.base_zone, other)
        # 只记楼层，不替人限定默认仓库；换谁来收都一样带出。
        self.assertIsNone(catalog.base_warehouse_id)
        user = get_user_model().objects.create_superuser(username="other-keeper", password="unused-in-test", email="")
        Employee.objects.create(user=user, employee_code="OTHER_KEEPER", display_name="别的仓管")
        self.client.force_authenticate(user)
        self.assertEqual(self.suggested(), str(other.pk))
        self.assertTrue(AuditLog.objects.filter(object_id=catalog.pk, action="PLACE_LEARNED").exists())

    def test_receiving_elsewhere_once_does_not_change_the_material(self):
        other = self.second_floor()
        MaterialCatalog.objects.filter(pk=self.screw_catalog().pk).update(base_warehouse=self.zone.warehouse, base_zone=other)
        self.receive_screws(self.zone)
        self.assertEqual(self.screw_catalog().base_zone, other)
        self.assertEqual(self.suggested(), str(other.pk))

    def test_warehouse_without_floor_is_only_clear_when_it_has_one_floor(self):
        MaterialCatalog.objects.filter(pk=self.screw_catalog().pk).update(base_warehouse=self.zone.warehouse)
        self.assertEqual(self.suggested(), str(self.zone.pk))
        other = self.second_floor()
        self.assertIsNone(self.suggested())
        self.receive_screws(other)
        self.assertEqual(self.suggested(), str(other.pk))

    def retire(self, catalog, replacement=None):
        MaterialCatalog.objects.filter(pk=catalog.pk).update(
            archived_at=timezone.now(), archive_reason="改名", replacement_catalog=replacement)

    def test_an_old_name_on_the_order_follows_the_name_now_used(self):
        old = self.screw_catalog()
        new = MaterialCatalog.objects.create(category_key=old.category_key, template_key=old.template_key, name="改名后的螺丝")
        self.retire(old, new)
        self.assertIsNone(self.suggested())
        other = self.second_floor()
        self.receive_screws(other)
        new.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual((new.base_zone, old.base_zone), (other, None))
        self.assertEqual(self.suggested(), str(other.pk))

    def test_a_retired_name_without_a_new_one_keeps_its_own_place(self):
        old = self.screw_catalog()
        self.retire(old)
        other = self.second_floor()
        self.receive_screws(other)
        self.assertEqual(self.suggested(), str(other.pk))

    def test_suppliers_who_supplied_the_material_before_come_with_the_line(self):
        page = self.page()
        self.assertEqual(page.data["data"]["lines"][0]["known_supplier_ids"], [])
        self.assertTrue(all(row["pinyin_search"] for row in page.data["data"]["suppliers"]))
        line, = page.data["data"]["lines"]
        self.post(page, self.body([{"line_key": line["id"], "received_quantity": "10"}]))
        line, = self.page().data["data"]["lines"]
        expected = [str(self.supplier.pk)] if line["material_catalog_id"] else []
        self.assertEqual(line["known_supplier_ids"], expected)
        self.assertTrue(line["material_catalog_id"], "用例的材料要有物料档案，不然没测到")

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_receiver_limited_to_hardware_only_sees_and_receives_hardware(self):
        self.add_fabrics([("红", "R"), ("蓝", "B")])
        everything = self.page()
        fabric = self.rows(everything, "FABRIC")[0]
        self.scoped_actor()
        query = {"production_task_id": str(self.task.pk)}
        self.assertEqual(self.client.get(ROOT + "delivery-lines/", query).status_code, 403)
        grant = self.grant("inventory.receive_material", "MATERIAL")
        MaterialSectionGrant.objects.create(grant=grant, sections=["HARDWARE"])
        page = self.page()
        self.assertEqual({row["material_section"] for row in page.data["data"]["lines"]}, {"HARDWARE"})
        self.post(page, self.body([{"line_key": fabric["id"], "received_quantity": "10"}]), 400)
        screw, = page.data["data"]["lines"]
        self.post(page, self.body([{"line_key": screw["id"], "received_quantity": "10"}]))
        self.assertEqual(MaterialInbound.objects.get().received_by_employee, self.scope_employee)
