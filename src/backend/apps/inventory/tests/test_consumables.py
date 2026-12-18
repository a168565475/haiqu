from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connections
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.access_control.catalog import projected_permission_ids
from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile

from ..models import Consumable, ConsumableMovement


ROOT = "/api/v1/consumables/"
PASSWORD = "consumable-integration-test"
ACCESS_SETTINGS = {
    "ACCESS_MANAGEMENT_ENABLED": True,
    "MODULE_ACCESS_ENABLED": True,
    "SALES_ACCESS_ENABLED": False,
}


def create_warehouse_employee(username, display_name, password, *, can_register=True):
    user = get_user_model().objects.create_user(username, password=password)
    employee = Employee.objects.create(user=user, employee_code=username.upper(), display_name=display_name)
    role = RoleProfile.objects.create(
        role_code=username.upper(), display_name="仓库", auth_group=Group.objects.create(name=username),
    )
    EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
    codenames = ["view_consumable", "add_consumablemovement"] if can_register else ["view_consumable"]
    permissions = Permission.objects.filter(content_type__app_label="inventory", codename__in=codenames)
    for permission in permissions:
        RoleActionGrant.objects.create(role=role, permission=permission, scope="MODULE")
    role.auth_group.permissions.set(projected_permission_ids([(permission, "MODULE") for permission in permissions]))
    return employee


class ConsumableFixture:
    def setUp(self):
        super().setUp()
        self.employee = create_warehouse_employee("qa_consumable", "小李", PASSWORD)
        self.client = self.login("qa_consumable")

    def login(self, username):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/me/")
        response = client.post(
            "/api/auth/login/", {"username": username, "password": PASSWORD},
            format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["user"]["is_superuser"])
        self.assertIn("inventory.view_consumable", response.data["user"]["permissions"])
        return client

    def inbound(self, **fields):
        return {
            "client_request_id": str(uuid4()), "name": "手套", "specification": "M 码", "unit": "双",
            "quantity": "60", "supplier_name": "甲", "unit_price": "1.20", **fields,
        }

    def outbound(self, **fields):
        return {
            "client_request_id": str(uuid4()), "consumable_id": str(Consumable.objects.get().pk),
            "quantity": "20", "recipient_name": "小王", **fields,
        }

    def post(self, action, payload, client=None):
        client = client or self.client
        return client.post(
            f"{ROOT}{action}/", payload, format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )

    def assert_stock(self, total_in, total_out, available):
        response = self.client.get(ROOT)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["meta"]["total"], 1)
        row = response.data["data"][0]
        self.assertEqual(
            (row["name"], row["specification"], row["unit"], row["total_in"], row["total_out"], row["available_quantity"]),
            ("手套", "M 码", "双", total_in, total_out, available),
        )
        return row


@override_settings(**ACCESS_SETTINGS)
class ConsumableApiTests(ConsumableFixture, APITestCase):
    def test_same_spec_sums_suppliers_and_preserves_original_movements(self):
        first = self.inbound()
        second = self.inbound(name=" 手套 ", quantity="40", supplier_name="乙", unit_price="1.75")
        for payload in (first, second):
            created = self.post("inbound", payload)
            self.assertEqual(created.status_code, 201, created.data)
            replay = self.post("inbound", payload)
            self.assertEqual(replay.status_code, 200, replay.data)
            self.assertEqual(replay.data, created.data)

        outbound = self.outbound(actor_name="代填姓名")
        created = self.post("outbound", outbound)
        self.assertEqual(created.status_code, 201, created.data)
        replay = self.post("outbound", outbound)
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data, created.data)
        changed = self.post("outbound", {**outbound, "quantity": "25"})
        self.assertEqual(changed.status_code, 409, changed.data)
        changed_item = self.post("inbound", {**first, "specification": "L 码"})
        self.assertEqual(changed_item.status_code, 409, changed_item.data)

        stock = self.assert_stock("100.0000", "20.0000", "80.0000")
        self.assertEqual(self.client.get(f"{ROOT}options/").data["data"][0]["id"], stock["id"])
        records = self.client.get(f"{ROOT}{stock['id']}/movements/").data["data"]
        self.assertEqual(
            [(row["direction"], row["quantity"], row["supplier_name"], row["unit_price"],
              row["recipient_name"], row["actor_name"]) for row in reversed(records)],
            [
                ("IN", "60.0000", "甲", "1.2000", "", "小李"),
                ("IN", "40.0000", "乙", "1.7500", "", "小李"),
                ("OUT", "20.0000", "", None, "小王", "小李"),
            ],
        )
        self.assertEqual(ConsumableMovement.objects.get(direction="OUT").actor_employee, self.employee)
        self.assertEqual(AuditLog.objects.filter(object_type="inventory.ConsumableMovement").count(), 3)

        self.assertEqual(self.post("inbound", self.inbound(specification="L 码")).status_code, 201)
        options = self.client.get(f"{ROOT}options/").data
        self.assertCountEqual(options["supplier_names"], ["甲", "乙"])
        first_page = self.client.get(ROOT, {"page_size": 1}).data
        second_page = self.client.get(ROOT, {"page_size": 1, "page": 2}).data
        self.assertEqual(first_page["meta"]["total"], 2)
        self.assertEqual(first_page["data"][0]["specification"], "L 码")
        self.assertEqual(second_page["data"], [stock])

    def test_movement_direction_filter_keeps_business_dates_and_paginates_filtered_rows(self):
        self.assertEqual(self.post("inbound", self.inbound()).status_code, 201)
        item = Consumable.objects.get()
        self.assertEqual(self.post("outbound", self.outbound()).status_code, 201)
        # 后导入的历史单应按业务日期排在日常入库之后。
        item.movements.create(
            direction="IN", quantity=5, actor_name="历史经办人", client_request_id=uuid4(),
            source_reference="旧台账-01", source_date=date(2025, 4, 11),
        )
        url = f"{ROOT}{item.pk}/movements/"
        page = self.client.get(url, {"direction": "IN", "page_size": 1, "page": 2})
        self.assertEqual(page.status_code, 200, page.data)
        self.assertEqual(page.data["meta"]["total"], 2)
        row, = page.data["data"]
        self.assertEqual((row["direction"], row["source_date"], row["source_reference"]),
                         ("IN", "2025-04-11", "旧台账-01"))
        issued, = self.client.get(url, {"direction": "OUT"}).data["data"]
        self.assertEqual((issued["direction"], issued["recipient_name"], issued["actor_name"]),
                         ("OUT", "小王", "小李"))
        invalid = self.client.get(url, {"direction": "INVALID"})
        self.assertEqual(invalid.status_code, 400, invalid.data)
        self.assertIn("direction", invalid.data["error"]["field_errors"])

    def test_optional_inbound_price_preserves_missing_and_zero(self):
        omitted = self.inbound()
        del omitted["unit_price"]
        for payload, expected in (
            (omitted, None), (self.inbound(unit_price=None), None), (self.inbound(unit_price="0"), "0.0000"),
        ):
            created = self.post("inbound", payload)
            self.assertEqual(created.status_code, 201, created.data)
            self.assertEqual(created.data["data"]["unit_price"], expected)
            replay = self.post("inbound", payload)
            self.assertEqual(replay.status_code, 200, replay.data)
            self.assertEqual(replay.data, created.data)

        stock = self.assert_stock("180.0000", "0.0000", "180.0000")
        movements = self.client.get(f"{ROOT}{stock['id']}/movements/").data["data"]
        self.assertCountEqual([row["unit_price"] for row in movements], [None, None, "0.0000"])

    def test_invalid_receipts_and_over_issue_leave_ledger_intact(self):
        for field, value in (("quantity", "0"), ("quantity", "0.00001"), ("unit_price", "-1"), ("supplier_name", " ")):
            with self.subTest(field=field, value=value):
                response = self.post("inbound", self.inbound(**{field: value}))
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(field, response.data["error"]["field_errors"])
        self.assertEqual(Consumable.objects.count(), 0)
        self.assertEqual(self.post("inbound", self.inbound(quantity="1.2500", unit_price="0")).status_code, 201)
        response = self.post("inbound", self.inbound(unit="箱"))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("双", response.data["error"]["message"])
        outbound = self.outbound(quantity="1.2501")
        response = self.post("outbound", outbound)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("库存不足", response.data["error"]["message"])
        self.assert_stock("1.2500", "0.0000", "1.2500")
        self.assertEqual(self.post("outbound", {**outbound, "quantity": "1.2500"}).status_code, 201)
        self.assert_stock("1.2500", "1.2500", "0.0000")
        self.assertEqual(ConsumableMovement.objects.count(), 2)

    def test_session_and_csrf_and_read_only_role(self):
        self.assertEqual(APIClient().get(ROOT).status_code, 401)
        payload = self.inbound()
        self.assertEqual(self.client.post(f"{ROOT}inbound/", payload, format="json").status_code, 403)
        self.assertEqual(self.post("inbound", payload).status_code, 201)

        create_warehouse_employee("qa_consumable_reader", "只读仓库员工", PASSWORD, can_register=False)
        reader = self.login("qa_consumable_reader")
        self.assertEqual(reader.get(ROOT).status_code, 200)
        self.assertEqual(self.post("inbound", self.inbound(), reader).status_code, 403)
        self.assertEqual(self.post("outbound", self.outbound(), reader).status_code, 403)
        self.assert_stock("60.0000", "0.0000", "60.0000")


@override_settings(**ACCESS_SETTINGS)
class ConcurrentConsumableApiTests(ConsumableFixture, APITransactionTestCase):
    def test_parallel_replay_and_parallel_stock_deduction(self):
        def submit_pair(action, payloads):
            barrier = Barrier(2, timeout=20)

            def submit(payload):
                try:
                    client = self.login("qa_consumable")
                    barrier.wait()
                    response = self.post(action, payload, client)
                    return response.status_code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(submit, payloads))

        receipt = self.inbound(quantity="5")
        self.assertEqual(submit_pair("inbound", [receipt, receipt]), [200, 201])
        self.assertEqual(submit_pair("outbound", [self.outbound(quantity="4"), self.outbound(quantity="4")]), [201, 400])
        self.assert_stock("5.0000", "4.0000", "1.0000")
