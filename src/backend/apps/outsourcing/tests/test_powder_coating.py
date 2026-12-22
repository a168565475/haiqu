import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.core.delivery_reminders import business_today
from apps.inventory.models import PublicStockMovement
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.workshop_config.models import Craft

from ..models import TubeOutsourcingOrder
from .plan_reader_fixture import PlanReaderFixture
from .test_plan_orders_api import PlanApiFixture
from .test_plan_record_corrections import CorrectionApiMixin
from .test_tube_orders_api import BASE


URL = "/api/v1/powder-coating-movements/"
REMINDERS = "/api/v1/powder-coating-reminders/"


class PowderCoatingFixture(PlanApiFixture):
    def split_movements(self, *, keep_open=False):
        self.metal_bom_line.part_name = "前脚管"
        self.metal_bom_line.specification = "20×1.0"
        self.metal_bom_line.save(update_fields=["part_name", "specification"])
        identity = build_semi_finished_identity(bom_line=self.metal_bom_line, completed_craft=self.craft, unit=self.piece_unit)
        credit_public_stock(identity=identity, zone=self.semi_zone, quantity=320,
                            source_type="TEST_POWDER_OPENING", source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
                            actor_employee=self.employee)
        order = self.plan(quantity="200" if keep_open else "750")
        dispatches = (("METAL", "100"), ("PUBLIC_SEMI", "100")) if keep_open else (("METAL", "400"), ("PUBLIC_SEMI", "300"))
        for source, quantity in dispatches:
            order = self.write_plan(order, "dispatch", {
                **self.dispatch_payload(source, quantity), "actual_dispatch_date": str(self.today - timedelta(days=1)),
            })
        for quantity in (("60", "40") if keep_open else ("200", "150")):
            order = self.write_plan(order, "receipt", self.receipt_payload(order, quantity))
        return order


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True,
                   TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PowderCoatingApiTests(CorrectionApiMixin, ScopedActorMixin, PowderCoatingFixture, APITestCase):
    def rows(self, direction="dispatch", **query):
        response = self.client.get(URL, {"task_number": self.task.task_number.lower(), "direction": direction, **query})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def reminders(self, **query):
        response = self.client.get(REMINDERS, query)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_part_deadline_is_used_in_both_movements_and_in_the_reminder(self):
        plan = self.plan()
        due = business_today() + timedelta(days=2)
        TubeOutsourcingOrder.objects.get(pk=plan["id"]).lines.update(expected_return_date=due)
        sent = self.write_plan(plan, "dispatch", self.dispatch_payload(quantity="20"))
        self.write_plan(sent, "receipt", self.receipt_payload(sent, quantity="5"))
        for direction in ("dispatch", "receipt"):
            row, = self.rows(direction)
            self.assertEqual(row["expected_return_date"], due.isoformat())
        row, = self.reminders()
        self.assertEqual((row["reminder"]["due"], row["reminder"]["quantity"]), (due.isoformat(), "15"))

    def test_two_same_day_batches_and_two_receipts_match_their_vouchers(self):
        order = self.split_movements()
        original = self.client.get(BASE + order["id"] + "/").data["data"]
        before = PublicStockMovement.objects.count()
        for direction, records, number, date, quantity, expected in (
            ("dispatch", original["dispatch_records"], "order_number", "actual_dispatch_date", "quantity", ["300", "400"]),
            ("receipt", original["receipt_records"], "receipt_number", "receipt_date", "received_quantity", ["150", "200"]),
        ):
            with self.subTest(direction=direction):
                rows = self.rows(direction, task_number="")
                self.assertEqual([row["quantity"] for row in rows], expected)
                by_voucher = {record[number]: record for record in records}
                for row in rows:
                    record = by_voucher[row["voucher_number"]]
                    self.assertEqual((row["business_date"], row["quantity"]), (record[date], record["lines"][0][quantity]))
                    self.assertEqual((row["task_number"], row["order_id"], row["part_name"], row["factory_name"],
                                      row["specification"], row["spray_color"], row["unit"]),
                                     (self.task.task_number, order["id"], "前脚管", self.factory.name, "20×1.0", "黑色", "支"))
                self.assertEqual(self.rows(direction, page=2, page_size=1), [rows[1]])
        self.assertEqual(PublicStockMovement.objects.count(), before)

    def test_current_reminder_is_attached_to_both_voucher_lists(self):
        order = self.split_movements(keep_open=True)
        original = TubeOutsourcingOrder.objects.get(pk=order["id"])
        today = business_today()
        for days, status in ((-2, "OVERDUE"), (0, "DUE_TODAY"), (3, "NEAR_DUE"), (4, "UPCOMING")):
            with self.subTest(days=days):
                original.expected_return_date = today + timedelta(days=days)
                original.save(update_fields=["expected_return_date"])
                row, = self.reminders(owner=self.factory.name, page_size=1)
                reminder = row["reminder"]
                self.assertEqual((row["task_number"], row["part_name"], row["order_id"], reminder["status"],
                                  reminder["quantity"], reminder["unit"], reminder["due"]),
                                 (self.task.task_number, "前脚管", order["id"], status, "100", "支",
                                  original.expected_return_date.isoformat()))
                self.assertEqual(len(self.reminders(follow_up="FOLLOW_UP")), int(status != "UPCOMING"))
                for direction, quantities in (("dispatch", ["100", "100"]), ("receipt", ["40", "60"])):
                    rows = self.rows(direction, task_number="", owner=self.factory.name)
                    self.assertEqual([row["quantity"] for row in rows], quantities)
                    self.assertEqual(len({row["id"] for row in rows}), 2)
                    for movement in rows:
                        self.assertEqual(movement["expected_return_date"], original.expected_return_date.isoformat())
                        self.assertEqual(movement["reminder"], {"status": status, "label": reminder["label"]})
                    filtered = self.rows(direction, task_number="", follow_up="FOLLOW_UP")
                    self.assertEqual(len(filtered), 2 if status != "UPCOMING" else 0)
        self.assertEqual(self.reminders(owner="不存在的加工点"), [])
        self.assertEqual(self.reminders(task_number="其他任务"), [])
        self.assertEqual([row["quantity"] for row in self.rows(order_id=order["id"])], ["100", "100"])
        self.assertEqual([row["quantity"] for row in self.rows("receipt", order_id=order["id"])], ["40", "60"])
        self.assertEqual(self.rows(order_id=uuid.uuid4()), [])
        order = self.client.get(BASE + order["id"] + "/").data["data"]
        self.write_plan(order, "receipt", self.receipt_payload(order, "100"))
        self.assertEqual(self.reminders(), [])
        self.assertEqual(len(self.rows(task_number="", owner=self.factory.name)), 2)
        self.assertEqual(self.rows(task_number="", follow_up="FOLLOW_UP"), [])

    def test_corrections_and_voids_follow_the_current_original(self):
        order = self.split_movements()
        changed = self.correct(order, self.correction_payload(order, kind="RECEIPT", quantity=180))
        updated = next(row for row in changed["receipt_records"] if row["lines"][0]["received_quantity"] == "180")
        self.assertEqual([(row["business_date"], row["quantity"]) for row in self.rows("receipt")
                          if row["voucher_number"] == updated["receipt_number"]], [(updated["receipt_date"], "180")])
        self.assertEqual([row["quantity"] for row in self.rows("receipt")], ["150", "180"])
        changed = self.correct(changed, self.correction_payload(changed, kind="RECEIPT", operation="DELETE", record=updated))
        changed = self.correct(changed, self.correction_payload(changed, operation="DELETE", record=changed["dispatch_records"][0]))
        self.assertEqual([row["quantity"] for row in self.rows("receipt")], ["150"])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.rows()[0]["voucher_number"], changed["dispatch_records"][0]["order_number"])

    def test_non_powder_and_out_of_scope_records_are_excluded(self):
        order = self.split_movements(keep_open=True)
        other = Craft.objects.create(name="其他工艺", craft_type="EXTERNAL", outsourcing_code="CUTTING")
        self.scoped_actor()
        self.assertEqual(self.client.get(URL, {"task_number": self.task.task_number}).status_code, 403)
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.client.get(REMINDERS).status_code, 403)
        legacy = Permission.objects.get(content_type__app_label="outsourcing", codename="view_outsourcingorder")
        self.scope_user.user_permissions.add(legacy)
        self.client.force_authenticate(get_user_model().objects.get(pk=self.scope_user.pk))
        self.assertEqual(self.client.get(BASE + order["id"] + "/").status_code, 404)
        for direction in ("dispatch", "receipt"):
            self.assertEqual(self.rows(direction), [])
            self.assertEqual(self.rows(direction, task_number=""), [])
        self.assertEqual(self.reminders(), [])
        self.scope_user.user_permissions.remove(legacy)
        self.grant("outsourcing.view_outsourcingorder", "CRAFT", [other])
        self.assertEqual(self.rows(task_number=""), [])
        self.assertEqual(self.reminders(), [])
        self.grant("outsourcing.view_outsourcingorder", "CRAFT", [self.spray])
        self.assertEqual(len(self.rows(task_number="")), 2)
        self.assertEqual([row["order_id"] for row in self.reminders()], [order["id"]])
        self.assertEqual(self.rows(task_number=f"{self.task.task_number}-OTHER"), [])
        TubeOutsourcingOrder.objects.filter(product_line=self.product_line).update(craft=other)
        for direction in ("dispatch", "receipt"):
            self.assertEqual(self.rows(direction), [])

    def test_authentication_input_and_read_only_method(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.assertEqual(self.client.get(URL).status_code, 200)
        self.assertEqual(self.client.post(URL, {}).status_code, 405)
        self.assertEqual(APIClient().get(REMINDERS).status_code, 401)
        self.assertEqual(self.client.post(REMINDERS, {}).status_code, 405)
        self.assertEqual(self.client.get(REMINDERS, {"follow_up": "INVALID"}).status_code, 400)
        for query in ({"task_number": "x" * 51}, {"direction": "invalid"}, {"page_size": 101},
                      {"owner": "x" * 151}, {"follow_up": "INVALID"}):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(URL, query).status_code, 400)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PowderCoatingPlanListTests(PlanReaderFixture, APITestCase):
    def due_plan(self, parts, dues):
        """每个部位各自约定交期；部位交期随实际发货批次带到收发行和催回提醒。"""
        order = self.plan_with_lines("RAW_PIPE", [self.part_line(part, "20") for part in parts])
        plan = TubeOutsourcingOrder.objects.get(pk=order["id"])
        for part, due in zip(parts, dues):
            plan.lines.filter(component_identity=part.component_identity).update(expected_return_date=due)
        return order

    def test_follow_up_prioritizes_status_due_date_and_business_date_before_pagination(self):
        today = business_today()
        cases = ((-5, -3), (-2, 0), (0, -1), (3, 0), (-5, -2))
        self.metal_bom_line.part_name = "部位1"
        self.metal_bom_line.save(update_fields=["part_name"])
        parts = [self.metal_bom_line, *self.extra_parts("部位2", "部位3", "部位4", "部位5")]
        order = self.due_plan(parts, [today + timedelta(days=due) for due, _ in cases])
        by_dates = {}
        for part, (due_offset, dispatch_offset) in zip(parts, cases):
            order = self.dispatch_part(order, part, "20", day=today + timedelta(days=dispatch_offset))
            by_dates[due_offset, dispatch_offset] = part.part_name

        all_rows = self.client.get(URL).data["data"]
        self.assertEqual(len(all_rows), 5)
        self.assertEqual({row["order_id"] for row in all_rows}, {order["id"]})
        self.assertEqual([row["business_date"] for row in all_rows],
                         sorted((row["business_date"] for row in all_rows), reverse=True))
        query = {"follow_up": "FOLLOW_UP", "page_size": 2}
        first = self.client.get(URL, query)
        second = self.client.get(URL, {**query, "page": 2})
        third = self.client.get(URL, {**query, "page": 3})
        self.assertEqual([first.status_code, second.status_code, third.status_code], [200, 200, 200])
        self.assertEqual(first.data["meta"]["total"], 5)
        rows = first.data["data"] + second.data["data"] + third.data["data"]
        self.assertEqual([row["part_name"] for row in rows],
                         [by_dates[key] for key in ((-5, -2), (-5, -3), (-2, 0), (0, -1), (3, 0))])

    def test_blank_task_factory_filters_history_and_status_before_pagination(self):
        today = business_today()
        due = today - timedelta(days=2)
        self.metal_bom_line.part_name = "已收齐部位"
        self.metal_bom_line.save(update_fields=["part_name"])
        overdue_part, pending_part = self.extra_parts("逾期部位", "未发部位")
        order = self.due_plan([self.metal_bom_line, overdue_part, pending_part], [due, due, due])
        order = self.dispatch_part(order, overdue_part, "20", day=today - timedelta(days=5))
        order = self.dispatch_part(order, self.metal_bom_line, "20")
        received_line, = [line for line in order["lines"] if line["component_identity"] == self.component]
        self.receive_plan(order, "20", lines=[received_line])

        query = {"owner": self.factory.name, "page_size": 1}
        all_dispatch = self.client.get(URL, query)
        active_dispatch = self.client.get(URL, {**query, "follow_up": "OVERDUE"})
        self.assertEqual((all_dispatch.status_code, active_dispatch.status_code), (200, 200))
        self.assertEqual(all_dispatch.data["meta"]["total"], 2)
        historical, = all_dispatch.data["data"]
        self.assertEqual((historical["part_name"], historical["expected_return_date"], historical["reminder"]),
                         ("已收齐部位", due.isoformat(), None))
        self.assertEqual(active_dispatch.data["meta"]["total"], 1)
        current, = active_dispatch.data["data"]
        self.assertEqual((current["part_name"], current["quantity"], current["reminder"]["status"]),
                         ("逾期部位", "20", "OVERDUE"))
        received = self.client.get(URL, {**query, "direction": "receipt"})
        movement, = received.data["data"]
        self.assertEqual((movement["part_name"], movement["quantity"], movement["reminder"]), ("已收齐部位", "20", None))
        self.assertEqual(self.client.get(URL, {**query, "direction": "receipt", "follow_up": "OVERDUE"}).data["data"], [])

    def test_one_voucher_has_one_row_per_part_with_its_own_factory(self):
        order = self.receive_plan(self.multi_part_plan(), "8")
        rows = self.client.get(URL, {"task_number": self.task.task_number, "direction": "receipt"}).data["data"]
        self.assertEqual(len({row["voucher_number"] for row in rows}), 1)
        self.assertEqual({row["voucher_number"] for row in rows}, {order["receipt_records"][0]["receipt_number"]})
        self.assertCountEqual([(row["part_name"], row["factory_name"], row["quantity"]) for row in rows],
                              [(row["part_name"], row["factory_name"], "8") for row in order["lines"]])
        filtered = self.client.get(URL, {"direction": "receipt", "owner": "第二喷塑", "page_size": 1})
        self.assertEqual((filtered.status_code, filtered.data["meta"]["total"]), (200, 1))
        self.assertEqual(filtered.data["data"][0]["part_name"], "后脚管")
