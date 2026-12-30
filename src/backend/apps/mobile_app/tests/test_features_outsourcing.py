"""外发在手机上的入口和待办：谁看得到、数对不对、行上写什么。"""
from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.mobile_app.features import outsourcing
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.outsourcing.models import TubeOutsourcingLine, TubeOutsourcingOrder
from apps.outsourcing.tests.test_cut_dispatch_flow import RETURN
from apps.outsourcing.tests.test_pickup_flow import DISPATCH, SETTINGS, VIEW
from apps.outsourcing.tests.test_sewing_group import SewingGroupFixture


class WeekEndTests(SimpleTestCase):
    def test_the_week_ends_on_sunday(self):
        for day in (date(2026, 12, 28), date(2026, 12, 29), date(2027, 1, 3)):
            self.assertEqual(outsourcing.week_end(day), date(2027, 1, 3))
        self.assertEqual(outsourcing.week_end(date(2027, 1, 4)), date(2027, 1, 10))


@override_settings(**SETTINGS, MOBILE_APP_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, FACTORY_WORK_ENABLED=False, CACHES={
    **settings.CACHES, "mobile_app": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "app-outsourcing"}})
class OutsourcingFeatureTests(SewingGroupFixture, APITestCase):
    def setUp(self):
        super().setUp()
        caches["mobile_app"].clear()
        self.addCleanup(caches["mobile_app"].clear)
        for craft, name in ((self.print_craft, "丝印"), (self.external_sewing, "车缝")):
            type(craft).objects.filter(pk=craft.pk).update(name=name)
        # 排产存的是改名以前的；手机上按任务单行现在的名字显示
        self.schedule_product.product_snapshot = {"product_name": "改名前的椅", "color_name": ""}
        self.schedule_product.save(update_fields=["product_snapshot"])
        self.task.__class__.objects.filter(pk=self.task.pk).update(task_number="SC-2612-0158")
        type(self.factory).objects.filter(pk=self.factory.pk).update(name="永兴丝印")
        self.today = timezone.localdate()
        self.templates = {"SCREEN_PRINTING": self.create_print_plan(self.factory)["id"], "SEWING": self.create_part_plan()["id"]}
        TubeOutsourcingOrder.objects.filter(pk__in=self.templates.values()).update(status="CANCELLED")

    def order(self, code, due, status="PROCESSING", *, name="月亮椅", **changes):
        """照样子再开一张：换一款产品，交期、状态照给的。due 是天数（今天起）或日期。"""
        due = due if isinstance(due, date) else self.today + timedelta(days=due)
        source, number = TubeOutsourcingOrder.objects.get(pk=self.templates[code]), TubeOutsourcingOrder.objects.count()
        line = self.duplicate(self.product_line, line_number=10 + number, product_name_snapshot=name,
                              color_name_snapshot="墨绿")
        order = self.duplicate(source, product_line=line, order_number=f"WF-2612-{number:04}", client_request_id=uuid4(),
                               planned_dispatch_date=due, expected_return_date=due, status=status, **changes)
        for row in source.lines.all():
            self.duplicate(row, order=order)
        return order

    def sent(self, order, quantity):
        """发出去了 quantity 件。"""
        batch = self.duplicate(order, is_plan=False, plan=order, order_number=order.order_number + "-1", client_request_id=uuid4(),
                               status="PROCESSING")
        self.duplicate(order.lines.get(), order=batch, quantity=quantity)
        batch.actions.create(kind="DISPATCH", client_request_id=uuid4(), request_payload_hash="0" * 64,
                             actual_dispatch_date=self.today, actor_employee=self.employee)

    def login_as(self, role_code, scope="MODULE", codes=(VIEW, CUT_PIECE_PRINTING)):
        self.scoped_actor()
        for code in codes:
            self.grant(code, scope)
        role = RoleProfile.objects.filter(role_code=role_code).first() or RoleProfile.objects.create(
            role_code=role_code, display_name=role_code, auth_group=Group.objects.create(name=role_code))
        EmployeeRoleAssignment.objects.create(employee=self.scope_employee, role_profile=role,
                                              effective_from=timezone.now() - timedelta(minutes=1))

    def todo(self):
        caches["mobile_app"].clear()
        response = self.client.get("/api/v1/app/todo/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def section(self, key):
        return next((item for item in self.todo()["sections"] if item["key"] == key), None)

    def entries(self):
        groups = self.client.get("/api/v1/app/config/").data["data"]["workbench"]
        return [(group["title"], entry["key"], entry["title"]) for group in groups for entry in group["entries"]]

    @override_settings(FACTORY_WORK_ENABLED=True)
    def test_the_outsourcing_job_sees_three_board_rows_in_the_drawn_order(self):
        self.login_as("OUTSOURCING")
        self.order("SEWING", -1)
        self.assertEqual(self.todo()["board"], [
            {"title": "超期没回", "value": 1, "target": {"kind": "outsourcing_list", "overdue": True}},
            {"title": "本周到期", "value": 0, "target": {"kind": "outsourcing_list"}},
            {"title": "交给我的事", "value": 0, "target": None}])
        self.assertEqual(self.entries(), [("外发", "outsourcing.printing", "丝印"), ("外发", "outsourcing.sewing", "车缝")])

    def test_sections_come_overdue_then_mine_then_this_week(self):
        self.login_as("OUTSOURCING")
        self.order("SEWING", -1)
        self.order("SEWING", 0)
        with patch("apps.mobile_app.features.work.personal_list", return_value={"items": [
                {"title": "催丝印", "manager": "王厂长", "due_at": timezone.localtime().isoformat(), "can_feedback": True}]}), \
                override_settings(FACTORY_WORK_ENABLED=True):
            data = self.todo()
        self.assertEqual([item["key"] for item in data["sections"]],
                         ["outsourcing.overdue", "work.mine", "outsourcing.due_this_week"])

    def test_an_overdue_printing_order_becomes_a_red_row(self):
        self.login_as("OUTSOURCING")
        order = self.order("SCREEN_PRINTING", -3)
        self.sent(order, 320)
        row, = self.section("outsourcing.overdue")["rows"]
        self.assertEqual(row, {
            "title": "月亮椅", "soft": "墨绿", "tail": "丝印还差 320", "number": "SC-2612-0158", "sub": "永兴丝印",
            "side": "超 3 天", "tone": "danger",
            "target": {"kind": "outsourcing_order", "id": str(order.pk), "access": "CUT_PIECE_PRINTING"}})

    def test_a_printing_order_opens_as_one_for_the_administrator_too(self):
        """超级管理员在外发列表里看丝印单，走的是外发查看那一支；手机上还是要打开丝印单。"""
        order = self.order("SCREEN_PRINTING", -3)
        self.client.force_authenticate(self.user)
        row, = self.section("outsourcing.overdue")["rows"]
        self.assertEqual(row["target"], {"kind": "outsourcing_order", "id": str(order.pk), "access": "CUT_PIECE_PRINTING"})
        self.assertEqual(self.client.get(f"/api/v1/cut-piece-printing-orders/{order.pk}/").status_code, 200)

    def test_printing_on_sewn_parts_is_not_a_cut_piece_order(self):
        """印在车缝好的部位上的单，工艺也是丝印，但丝印单那个接口打不开它，照外发单打开。"""
        plan = self.create_part_plan("SEWING", self.print_craft)
        TubeOutsourcingOrder.objects.filter(pk=plan["id"]).update(expected_return_date=self.today - timedelta(days=1),
                                                                 planned_dispatch_date=self.today - timedelta(days=1))
        self.login_as("OUTSOURCING")
        row, = self.section("outsourcing.overdue")["rows"]
        self.assertEqual((row["target"]["access"], row["tail"]), ("TUBE", "丝印还差 100"))
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{plan['id']}/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/cut-piece-printing-orders/{plan['id']}/").status_code, 404)

    def test_a_printing_order_with_nothing_sent_says_so(self):
        self.login_as("OUTSOURCING")
        self.order("SCREEN_PRINTING", -1, "PENDING_DISPATCH")
        self.assertEqual(self.section("outsourcing.overdue")["rows"][0]["tail"], "丝印还没发")

    def test_a_printing_order_with_everything_back_says_so(self):
        row = {"current_product": {"product_name": "月亮椅", "color_name": "墨绿"}, "production_task_number": "SC-2612-0158",
               "line_factory_names": ["永兴丝印", "顺发车缝"], "id": "1", "detail_access": "CUT_PIECE_PRINTING", "overdue_days": 0, "product_count": 1,
               "delivery_date": date(2026, 12, 30), "craft": {"name": "丝印"},
               "plan_summary": {"quantity_totals": [{"unit": "片", "dispatched_quantity": "1200", "receivable_quantity": "0"}]}}
        shown = outsourcing.order_row(row)
        self.assertEqual((shown.tail, shown.sub, shown.side, shown.tone), ("丝印已回齐", "永兴丝印、顺发车缝", "12-30 交", ""))

    def test_a_sewing_order_counts_down_from_the_plan(self):
        self.login_as("OUTSOURCING")
        order = self.order("SEWING", date(2027, 1, 2))
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 29)):
            row, = self.section("outsourcing.due_this_week")["rows"]
        self.assertEqual((row["tail"], row["side"], row["tone"]), ("车缝还差 100", "01-02 交", ""))
        self.assertEqual(row["target"], {"kind": "outsourcing_order", "id": str(order.pk), "access": "TUBE"})

    def test_a_sewing_order_fully_returned_says_so(self):
        """多回的不算欠：还差不会是负数。"""
        row = {"current_product": {"product_name": "", "color_name": ""}, "production_task_number": "", "line_factory_names": [], "id": "1", "detail_access": "TUBE",
               "overdue_days": 0, "product_count": 1, "delivery_date": date(2027, 1, 2), "craft": {"name": "车缝"},
               "plan_summary": {"quantity_totals": [{"unit": "件", "bom_quantity": "600", "received_quantity": "610"}]}}
        shown = outsourcing.order_row(row)
        self.assertEqual((shown.tail, shown.side), ("车缝已回齐", "01-02 交"))

    def test_a_merged_order_says_how_many_colours_it_has(self):
        """几个颜色合成一张的，不能写成只是其中一色。"""
        self.login_as("OUTSOURCING")
        root = self.order("SEWING", -1)
        for _ in range(3):
            self.order("SEWING", -1, sewing_group=root)
        row, = self.section("outsourcing.overdue")["rows"]
        self.assertEqual((row["title"], row["soft"], row["tail"], row["target"]["id"]), ("月亮椅", "4 色", "车缝还差 400", str(root.pk)))

    def test_a_merged_order_of_different_products_names_the_first(self):
        self.login_as("OUTSOURCING")
        root = self.order("SEWING", -1)
        self.order("SEWING", -1, name="露营椅", sewing_group=root)
        row, = self.section("outsourcing.overdue")["rows"]
        self.assertEqual((row["title"], row["soft"]), ("月亮椅", "等 2 款"))

    def test_the_numbers_are_what_the_lists_show(self):
        """入口和看板上的数，和点进去外发列表里的条数一样；外协、厂长都是。"""
        root = self.order("SEWING", -1)
        self.order("SEWING", -1, sewing_group=root)
        inside = self.order("SEWING", -1, "PENDING_DISPATCH")
        inside.source_snapshot["sewing_part_assignments"] = {"internal": [], "has_external": False, "internal_factory_id": None}
        inside.save(update_fields=["source_snapshot"])
        for days in (-1, 0):
            self.order("SEWING", days)
            self.order("SCREEN_PRINTING", days)

        def listed(**params):
            response = self.client.get("/api/v1/unified-outsourcing-orders/", {"overdue": "true", **params})
            return response.data["meta"]["total"]
        for role in ("OUTSOURCING", "FACTORY_MANAGER"):
            if role == "FACTORY_MANAGER":
                EmployeeRoleAssignment.objects.filter(role_profile__role_code="OUTSOURCING").update(
                    role_profile=RoleProfile.objects.filter(role_code=role).first() or RoleProfile.objects.create(
                        role_code=role, display_name="厂长", auth_group=Group.objects.create(name=role)))
            else:
                self.login_as(role)
            with self.subTest(role=role):
                data = self.todo()
                self.assertEqual(data["badges"], {"outsourcing.printing": listed(craft_id=str(self.print_craft.pk)),
                                                  "outsourcing.sewing": listed(craft_id=str(self.external_sewing.pk))})
                self.assertEqual(data["badges"], {"outsourcing.printing": 1, "outsourcing.sewing": 2})
                self.assertEqual([row["value"] for row in data["board"][:1]], [listed()] if role == "OUTSOURCING" else [])

    def test_this_week_runs_from_today_to_sunday(self):
        self.login_as("OUTSOURCING")
        for day in (date(2026, 12, 28), date(2026, 12, 29), date(2027, 1, 3), date(2027, 1, 4)):
            self.order("SEWING", day)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 29)):  # 周二
            section = self.section("outsourcing.due_this_week")
        self.assertEqual((section["count"], [row["side"] for row in section["rows"]]), (2, ["12-29 交", "01-03 交"]))

    def test_the_page_lists_five_and_says_there_are_more(self):
        self.login_as("OUTSOURCING")
        for days in range(-7, 0):
            self.order("SEWING", days)
        section = self.section("outsourcing.overdue")
        self.assertEqual((section["count"], section["more"], [row["side"] for row in section["rows"]]),
                         (7, True, [f"超 {days} 天" for days in (7, 6, 5, 4, 3)]))

    def test_the_factory_manager_gets_badges_but_no_board_rows(self):
        self.login_as("FACTORY_MANAGER")
        self.order("SCREEN_PRINTING", -1)
        data = self.todo()
        self.assertEqual((data["board"], data["sections"], data["badges"]), ([], [], {"outsourcing.printing": 1}))

    def test_the_merchandiser_sees_only_the_printing_entry(self):
        self.login_as("MERCHANDISER", "FOLLOWED")
        self.order("SCREEN_PRINTING", -1)
        self.order("SEWING", -1)
        self.assertEqual(self.entries(), [("外发", "outsourcing.printing", "丝印")])
        self.assertEqual([row["value"] for row in self.todo()["board"][:2]], [0, 0])  # 不是他跟的单
        self.task.followers.add(self.scope_employee)
        data = self.todo()
        self.assertEqual((data["board"][0]["value"], data["badges"]), (1, {"outsourcing.printing": 1}))

    def test_badges_count_each_craft_separately(self):
        self.login_as("OUTSOURCING")
        for code in ("SCREEN_PRINTING", "SCREEN_PRINTING", "SEWING"):
            self.order(code, -2)
        self.order("SEWING", -2, "COMPLETED")
        data = self.todo()
        self.assertEqual(data["badges"], {"outsourcing.printing": 2, "outsourcing.sewing": 1})
        self.assertEqual(data["board"][0]["value"], 3)

    def test_someone_who_sees_neither_craft_gets_nothing(self):
        self.login_as("OUTSOURCING", codes=())
        self.grant(VIEW, "CRAFT", [self.craft])  # 只看得到喷塑
        self.order("SEWING", -1)
        data = self.todo()
        self.assertEqual((data["board"], data["badges"], self.entries()), ([], {}, []))

    def sewing_scope(self):
        """没有这个入口是 None，有入口、没写 scope 是空。"""
        groups = self.client.get("/api/v1/app/config/").data["data"]["workbench"]
        return next((entry.get("scope", "") for group in groups for entry in group["entries"]
                     if entry["key"] == "outsourcing.sewing"), None)

    def test_the_warehouse_keeper_comes_in_by_the_warehouse_way(self):
        """仓管没有查看外发单的权限：入口告诉手机走仓库那条路，看到的单和电脑端仓库工作台一样，打得开、能看还差多少。"""
        self.login_as("WAREHOUSE_KEEPER", codes=(DISPATCH, RETURN))
        order = self.order("SEWING", -1)
        inside = self.order("SEWING", -1, "PENDING_DISPATCH")
        inside.source_snapshot["sewing_part_assignments"] = {"internal": [], "has_external": False, "internal_factory_id": None}
        inside.save(update_fields=["source_snapshot"])
        self.assertEqual((self.entries(), self.sewing_scope()), ([("外发", "outsourcing.sewing", "车缝")], "warehouse"))
        lists, detail = "/api/v1/unified-outsourcing-orders/", f"/api/v1/tube-outsourcing-orders/{order.pk}/"
        for url in (lists, detail):
            self.assertEqual(self.client.get(url).status_code, 403)
        rows = self.client.get(lists, {"warehouse_stage": "all", "craft_id": str(self.external_sewing.pk), "open_only": "true"}).data["data"]
        self.assertEqual([row["id"] for row in rows], [str(order.pk)])  # 全在本厂做的不归他收
        opened = self.client.get(detail, {"warehouse_stage": "all"})
        self.assertEqual((opened.status_code, opened.data["data"]["permissions"]["can_receive"]), (200, True))
        targets = self.client.get(detail + "receipt-targets/").data["data"]["products"]
        self.assertEqual([line["remaining_quantity"] for product in targets for line in product["lines"]], [100])
        self.assertEqual((self.todo()["board"], self.todo()["sections"], self.todo()["badges"]), ([], [], {}))  # 这一步没有待办

    def test_whoever_may_look_comes_in_the_usual_way(self):
        self.login_as("OUTSOURCING")
        self.assertEqual(self.sewing_scope(), "")
        self.grant(RETURN)  # 厂长那样，能看又能收
        self.assertEqual(self.sewing_scope(), "")

    def test_receiving_only_another_craft_opens_nothing_here(self):
        """喷塑那个岗位只收喷塑，看不到车缝入口。"""
        self.login_as("COATING_MATERIALS", codes=())
        for code in (VIEW, RETURN):
            self.grant(code, "CRAFT", [self.craft])
        self.assertIsNone(self.sewing_scope())

    def test_looking_at_one_craft_and_receiving_every_craft_uses_the_warehouse_way(self):
        self.login_as("COATING_MATERIALS", codes=())
        self.grant(VIEW, "CRAFT", [self.craft])
        self.grant(RETURN)
        self.assertEqual(self.sewing_scope(), "warehouse")

    def test_sending_alone_does_not_open_the_entry(self):
        self.login_as("OTHER_SENDER", codes=(DISPATCH,))
        self.assertIsNone(self.sewing_scope())
