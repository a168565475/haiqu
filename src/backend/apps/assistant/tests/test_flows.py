"""三个固定流程：结果要和页面、查询工具对得上；没权限的说清楚；建议默认不勾。"""
import json
from datetime import date, datetime, timedelta
from unittest.mock import patch

from django.utils import timezone

from apps.assistant import flow_tools
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.scoring import own_numbers
from apps.assistant.flows import FLOWS, delivery, materials
from apps.assistant.history import build_history
from apps.assistant.models import AssistantSettings, Proposal, Turn, default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.tools import TOOLS, available_tools, execute_tool
from apps.organizations.models import Employee
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.procurement.models import PurchaseOrder
from apps.workflow.models import FactoryWork

from .test_runner import say, use
from .test_service import LiveCase

OUT, BUY, DUE = "外发超期处理", "缺料跟催", "下周交期检查"


class FlowCase(LiveCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))

    def run_flow(self, who, flow, **args):
        return execute_tool(self.people[who], "run_flow", json.dumps({"flow": flow, **args}))

    def data(self, who, flow, **args):
        result = self.run_flow(who, flow, **args).result
        self.assertIn("data", result, result)
        return result["data"]


class SameAsThePagesTests(FlowCase):
    def test_overdue_outsourcing_is_the_same_as_the_query(self):
        for who in ("manager", "outsourcer"):
            with self.subTest(who):
                rows = self.rows("outsourcing_status", who, due="OVERDUE")
                shown = [order for group in self.data(who, OUT)["rows"] for order in group["orders"]]
                self.assertEqual([(row["task_number"], row["overdue_days"]) for row in shown], [(row["task_number"], row["overdue_days"]) for row in rows])
        data = self.data("manager", OUT)
        self.assertEqual(data["summary"], "超期没回的外发一共 1 笔，涉及 1 张生产任务单、1 家加工厂")
        self.assertEqual(data["rows"][0]["factory"], "示例明亮喷塑厂")
        self.assertRegex(data["advice"][0], r"^催示例明亮喷塑厂回货：HT90001 示例喷塑，还差 200 支，已晚 \d+ 天$")

    def test_materials_are_the_arrivals_plus_what_is_not_ordered(self):
        for who in ("manager", "buyer"):
            with self.subTest(who):
                expected = {(row["task_number"], row["material"]) for row in self.rows("purchase_arrivals", who)}
                for number in ("HT90001", "HT90002", "HT90003-1", "HT90003-2", "HT90006", "HT90007", "HT90008"):
                    expected |= {(number, row["material"]) for row in self.rows("purchase_needs", who, task_numbers=[number])}
                result = self.run_flow(who, BUY).result
                self.assertEqual({(task["task_number"], row["material"]) for task in result["data"]["rows"] for row in task["materials"]}, expected)
                self.assertTrue(any("暂停的单没有算进来：HT90004" in text for text in result["warnings"]))  # 暂停的不用催
        first = self.data("manager", BUY)["rows"][0]
        self.assertEqual((first["task_number"], first["materials"][0]["state"], first["materials"][0]["material"]), ("HT90001", "逾期没到", "六角螺丝"))

    def test_deliveries_cover_every_open_task_until_next_sunday(self):
        today = timezone.localdate()
        end = today + timedelta(days=13 - today.weekday())
        self.assertEqual(end.weekday(), 6)
        for who in ("manager", "planner"):
            with self.subTest(who):
                expected = {row["task_number"] for row in self.rows("find_tasks", who, status="OPEN", due_to=str(end))}
                self.assertEqual({row["task_number"] for row in self.data(who, DUE)["rows"]}, expected)
        rows = {row["task_number"]: row for row in self.data("manager", DUE)["rows"]}
        self.assertEqual(rows["HT90001"]["verdict"], "已超期")
        self.assertIn("示例喷塑", rows["HT90001"]["outside_overdue"][0])

    def test_risks_are_the_same_as_the_risk_query(self):
        rows = {row["task_number"]: row["verdict"] for row in self.data("manager", DUE)["rows"]}
        days = (timezone.localdate() + timedelta(days=13 - timezone.localdate().weekday()) - timezone.localdate()).days
        for risk in self.rows("delivery_risks", days=days):
            self.assertIn(rows[risk["task_number"]], (delivery.LATE, delivery.BEHIND, delivery.UNPLANNED, delivery.PAUSED))

    def test_no_money_and_no_erp_numbers(self):
        for who in ("manager", "buyer", "planner", "outsourcer", "director"):
            for flow in FLOWS:
                with self.subTest(f"{who} {flow}"):
                    text = json.dumps(self.run_flow(who, flow).result, ensure_ascii=False)
                    self.assertEqual(own_numbers(text), [])
                    for word in ("3.17", "6340", "88.66", "price", "amount", "opener"):
                        self.assertNotIn(word, text)


class AskedForLessTests(FlowCase):
    def test_only_the_numbers_factory_or_material_he_said(self):
        self.assertEqual([row["task_number"] for row in self.data("manager", BUY, task_numbers=["HT90002"])["rows"]], ["HT90002"])
        self.assertEqual({row["material"] for task in self.data("manager", BUY, keyword="坐垫布")["rows"] for row in task["materials"]}, {"坐垫布"})
        self.assertEqual(self.data("manager", OUT, keyword="不存在的厂")["summary"], "没有超期没回的外发")
        self.assertTrue(any("HT99999" in text for text in self.run_flow("manager", BUY, task_numbers=["HT99999"]).result["warnings"]))

    def test_dates(self):
        monday = date(2026, 12, 28)
        self.assertEqual(delivery._window({}, monday), (None, date(2027, 1, 10)))
        self.assertEqual(delivery._window({}, date(2027, 1, 3)), (None, date(2027, 1, 10)))  # 周日说“下周”，是接下来那一周
        self.assertEqual(delivery._window({"due_to": "2027-01-03"}, monday), (None, date(2027, 1, 3)))
        self.assertEqual(delivery._window({"due_from": "2026-12-28", "due_to": "2027-01-03"}, monday), (date(2026, 12, 28), date(2027, 1, 3)))
        far = timezone.localdate() + timedelta(days=400)
        self.assertIn("一张都没有", self.data("manager", DUE, due_from=str(far), due_to=str(far))["summary"])

    def test_nothing_found_is_said_plainly(self):
        with patch("apps.assistant.flows.materials.gaps", return_value=({}, {}, [])):
            result = self.run_flow("manager", BUY)
        self.assertEqual((result.result["data"]["summary"], result.result["data"]["rows"], result.action), ("没有没到的采购，也没有还没下单的料", [], None))
        self.assertFalse(Proposal.objects.exists())


class WhoMaySeeTests(FlowCase):
    def test_flows_need_the_right_to_look(self):
        allowed = {who: set(flow_tools.open_flows(actor_for(self.people[who]), flow_tools.source_permissions(actor_for(self.people[who]))[0])) for who in (
            "manager", "buyer", "planner", "outsourcer", "keeper", "nobody")}
        self.assertEqual(allowed["manager"], set(FLOWS))
        self.assertNotIn(BUY, allowed["outsourcer"])
        self.assertNotIn(OUT, allowed["buyer"])
        self.assertEqual(allowed["nobody"], set())
        self.assertNotIn("run_flow", available_tools(actor_for(self.people["nobody"])))
        self.assertIn("权限", self.run_flow("buyer", OUT).result["error"])

    def test_the_part_he_may_not_see_is_said(self):
        """看得了生产任务、看不了采购或外发的人：不能写成料都齐了、外发都回了。"""
        self.assertTrue(any("看不了外发" in text for text in self.run_flow("planner", DUE).result["warnings"]))
        with patch("apps.assistant.tool_queries.can_read_purchases", return_value=False):
            result = self.run_flow("manager", DUE).result
        self.assertTrue(any("看不了采购" in text for text in result["warnings"]))
        self.assertFalse(any(row["materials"] for row in result["data"]["rows"]))

    def test_off_until_the_manager_opens_it(self):
        self.assertIn("run_flow", default_disabled_tools())
        self.assertNotIn("run_flow", available_tools(actor_for(self.people["manager"]), default_disabled_tools()))
        self.assertTrue(TOOLS["run_flow"].topic)  # 设置页的功能清单里有它


class AdviceTests(FlowCase):
    def test_the_card_is_there_but_nothing_is_ticked(self):
        """厂长跑：能派给开单人的放进一张卡，默认不勾；不点确认，什么都没有派。"""
        director, clerk = Employee.objects.get(pk=self.people["director"]), Employee.objects.get(display_name="王示例")
        PurchaseOrder.objects.update(created_by_employee=clerk)  # 开单的人归他派
        TubeOutsourcingOrder.objects.update(created_by_employee=clerk)
        before = FactoryWork.objects.count()
        turn = self.answer(self.ask("下周要交的单过一遍", employee=director), use("run_flow", flow=DUE), say("HT90001 已超期，卡上都没有勾。"))
        card = turn.proposals.get()
        self.assertEqual((card.by_request, card.action, card.status), (False, "work-create", "WAITING"))
        self.assertEqual([item.title[:14] for item in card.items.all()], ["催示例永固五金到货：HT90", "催示例明亮喷塑厂回货：HT9"])
        self.assertEqual({item.parameters["assignee_id"] for item in card.items.all()}, {str(clerk.pk)})
        self.assertEqual(FactoryWork.objects.count(), before)  # 不点确认，什么都没有派
        self.assertIn("都没有勾", turn.steps.get().result["data"]["state"])
        self.assertFalse(any(row["title"].startswith("打开") for row in turn.actions))  # 有卡的不再放原单按钮
        # 接着问的时候，模型知道这张卡后来怎样了
        told = [json.loads(item.output) for item in build_history(turn.conversation, Turn(number=99), Redactor()) if hasattr(item, "output")]
        self.assertIn("还没有确认", told[0]["later"])

    def test_people_he_cannot_assign_get_no_card(self):
        for who in ("buyer", "manager", "outsourcer"):
            for flow in FLOWS:
                self.run_flow(who, flow)
        with patch("apps.assistant.flow_tools.assignees", lambda actor: Employee.objects.none()):
            found = self.run_flow("director", DUE)
        self.assertNotIn("card", found.result.get("data", {}))
        self.assertFalse(Proposal.objects.filter(employee_id=self.people["director"]).exists())

    def test_buying_gets_the_page(self):
        found = self.run_flow("buyer", BUY)
        self.assertEqual(found.action, {"title": "采购需求", "path": "/purchase-orders", "now": False})
        self.assertIn("button", found.result["data"])

    def test_late_in_the_day_is_due_tomorrow(self):
        for hour, day in ((9, 28), (16, 28), (17, 29), (22, 29)):
            due = flow_tools._due(timezone.make_aware(datetime(2026, 12, 28, hour, 30)))
            self.assertEqual((due.day, due.hour), (day, 18))

    def test_states(self):
        today = date(2026, 12, 28)
        row = {"not_received": 5, "overdue_days": 0, "due_date": "2027-01-20"}
        self.assertEqual(materials.coming_state(row, today), materials.COMING)
        self.assertEqual(materials.coming_state({**row, "due_date": "2026-12-30"}, today), materials.NEAR)
        self.assertEqual(materials.coming_state({**row, "due_date": None}, today), materials.NO_DATE)
        self.assertEqual(materials.coming_state({**row, "overdue_days": 2}, today), materials.LATE)
        self.assertEqual(materials.coming_state({**row, "not_received": 0}, today), materials.CHECKING)
        self.assertEqual(materials.buying_state({"not_ordered": 5, "buy_before": "2026-12-27"}, today), materials.BUY_NOW)
        self.assertEqual(materials.buying_state({"not_ordered": 5, "buy_before": None}, today), materials.TO_BUY)
        self.assertEqual(materials.buying_state({"not_ordered": None, "buy_before": None}, today), materials.UNSURE)
