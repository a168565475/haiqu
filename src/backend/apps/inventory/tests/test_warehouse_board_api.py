"""仓库看板汇总：库存、出入库与原记录页同源同权限，数量不跨单位相加。"""
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.organizations.models import EmployeeRoleAssignment, RoleProfile

from ..models import WarehouseZone
from .test_material_transfer_audit import TransferFixture
from .test_public_stock_services import PublicStockFixture


URL = "/api/v1/warehouse-board/"


def board(case):
    response = case.client.get(URL)
    case.assertEqual(response.status_code, 200, response.data)
    return response.data["data"]


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=False)
class WarehouseBoardApiTests(TransferFixture, APITestCase):
    def transfer(self, *items, direction="IN"):
        response = self.post(self.payload(*items, direction=direction))
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["data"]

    def use_permissions(self, *codenames):
        self.user.user_permissions.set(Permission.objects.filter(content_type__app_label="inventory", codename__in=codenames))
        self.user = get_user_model().objects.get(pk=self.user.pk)
        self.client.force_authenticate(self.user)

    def test_movements_match_the_record_page_and_count_documents_not_quantity(self):
        second = WarehouseZone.objects.create(warehouse=self.warehouse, zone_name="副库区")
        self.transfer(self.item(quantity="30"))
        self.transfer(self.item(quantity="12", zone=second))
        out = self.transfer(self.item(quantity="5"), direction="OUT")
        data = board(self)
        inbound, outbound = data["inbound"]["data"], data["outbound"]["data"]
        self.assertEqual((inbound["today"], outbound["today"]), (2, 1))
        self.assertEqual(inbound["today_kinds"], {"TRANSFER_IN": 2})
        self.assertEqual(inbound["ranking"], [{"name": "审核五金", "count": 2}])
        self.assertEqual((len(inbound["daily"]), inbound["daily"][-1]["count"]), (timezone.localdate().day, 2))
        row, = outbound["recent"]
        self.assertEqual((row["number"], row["type"], row["quantity"], row["unit"], row["warehouse"]),
                         (out["transfer_number"], "普通发出", 5, "PCS", "审核材料仓"))
        for direction, section in (("IN", inbound), ("OUT", outbound)):
            page = self.client.get("/api/v1/material-stock-records/", {"direction": direction, "section": "HARDWARE"})
            self.assertEqual(page.status_code, 200, page.data)
            self.assertEqual({row["id"] for row in page.data["data"]}, {row["id"] for row in section["recent"]})

    def test_same_material_in_two_zones_is_one_kind_with_two_rows(self):
        second = WarehouseZone.objects.create(warehouse=self.warehouse, zone_name="副库区")
        self.transfer(self.item(quantity="30"))
        self.transfer(self.item(quantity="12", zone=second))
        stock = board(self)["stock"]["data"]
        self.assertEqual((stock["raw_count"], stock["semi_count"]), (1, 0))
        self.assertEqual(sorted(row["quantity"] for row in stock["items"]), [12, 30])
        self.assertEqual(stock["ages"][0], {"name": "0–30 天", "count": 1})
        self.assertEqual(sum(row["count"] for row in stock["ages"]), 1)

    def test_sections_follow_their_own_permission(self):
        self.transfer()
        self.use_permissions("view_materialinbound")
        data = board(self)
        self.assertEqual([data[key]["state"] for key in ("stock", "inbound", "outbound")], ["READY", "FORBIDDEN", "FORBIDDEN"])
        self.use_permissions("receive_material")
        data = board(self)
        # 只有收货权限时能看入库，不能看出库，和材料收发记录一致
        self.assertEqual([data[key]["state"] for key in ("stock", "inbound", "outbound")], ["FORBIDDEN", "READY", "FORBIDDEN"])
        self.use_permissions()
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_queues_are_blank_without_the_keeper_role(self):
        self.assertEqual(board(self)["queues"], {"purchase": None, "issue": None, "quality": None})
        role, _ = RoleProfile.objects.get_or_create(role_code="WAREHOUSE_KEEPER", defaults={
            "display_name": "仓管", "auth_group": Group.objects.create(name="warehouse-board-test")})
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=role, effective_from=timezone.now())
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        queues = board(self)["queues"]
        workbench = self.client.get("/api/v1/warehouse-workbench/").data["data"]["queues"]
        self.assertEqual((queues["purchase"], queues["issue"]), (workbench["purchase"]["count"], workbench["issue"]["count"]))
        self.assertEqual(queues["purchase"], 0)

    def test_is_read_only(self):
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(URL, {}, format="json").status_code, 405)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False)
class WarehouseBoardSemiTests(PublicStockFixture, APITestCase):
    def test_semi_finished_returns_are_counted_with_their_own_permission(self):
        self.credit(40, identity=self.semi_identity, zone=self.semi_zone, **self.source(
            source_type="TUBE_OUTSOURCING_RETURN", source_id=uuid4(), production_task=self.task,
            snapshot={"receipt_number": "WFHK-TEST"}))
        self.user.user_permissions.set(Permission.objects.filter(codename__in=[
            "view_materialinbound", "view_internalsemifinishedreceipt", "view_productiontask"]))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        data = board(self)
        row, = data["inbound"]["data"]["recent"]
        self.assertEqual((row["type"], row["number"], row["name"], row["quantity"], row["unit"], row["warehouse"]),
                         ("外发回货", "WFHK-TEST", "前脚管", 40, "支", "公共半成品测试仓"))
        self.assertEqual(data["inbound"]["data"]["today_kinds"], {"TUBE_OUTSOURCING_RETURN": 1})
        self.assertEqual((data["stock"]["data"]["semi_count"], data["stock"]["data"]["items"][0]["quantity"]), (1, Decimal(40)))
        self.assertEqual(data["outbound"]["state"], "EMPTY")
