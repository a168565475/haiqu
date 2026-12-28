"""三个固定流程：结果要和页面、查询工具对得上；没权限的说清楚；建议默认不勾。"""
import json
from datetime import date, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.assistant import flow_tools
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.scoring import own_numbers
from apps.assistant.flows import FLOWS, delivery, materials, outsourcing
from apps.assistant.history import build_history
from apps.assistant.models import AssistantSettings, Proposal, Turn, default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.tools import TOOLS, available_tools, execute_tool
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask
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
                numbers = ("HT90001", "HT90002", "HT90003-1", "HT90003-2", "HT90006", "HT90007", "HT90008")
                for number in numbers:
                    expected = sorted([row["material"] for name in ("purchase_arrivals", "purchase_needs") for row in self.rows(name, who, task_numbers=[number])])
                    task, = self.data(who, BUY, task_numbers=[number])["rows"]
                    self.assertEqual(sorted(row["material"] for row in task["materials"]), expected, number)
                result = self.run_flow(who, BUY).result
                self.assertEqual({row["task_number"] for row in result["data"]["rows"]}, set(numbers))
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


class PausedTaskTests(FlowCase):
    """暂停的单先不用买、不用催：不算进条数，也不出建议，但要说有哪几张。直接查的那一头见 ``test_tools``。"""

    def left_out(self, result):
        return next((text for text in result["warnings"] if text.startswith("暂停的单没有算进来")), "")

    def test_overdue_outsourcing_of_a_paused_order_is_not_chased(self):
        ProductionTask.objects.filter(task_number="HT90001").update(status="PAUSED")
        for args in ({}, {"task_numbers": ["HT90001"]}):
            result = self.run_flow("director", OUT, **args)
            data = result.result["data"]
            self.assertEqual((data["summary"], data["rows"], data.get("advice", [])), ("除了暂停的单，没有超期没回的外发", [], []))
            self.assertIn("HT90001（1 笔）", self.left_out(result.result))
            self.assertFalse(any("没有超期没回的外发" in text for text in result.result["warnings"]))  # 有，只是暂停了
        self.assertFalse(Proposal.objects.exists())

    def test_a_paused_order_he_names_is_not_said_to_lack_nothing(self):
        result = self.run_flow("manager", BUY, task_numbers=["HT90004"]).result
        self.assertEqual(result["data"]["summary"], "除了暂停的单，没有没到的采购，也没有还没下单的料")
        self.assertIn("HT90004（45 种料）", self.left_out(result))

    def test_the_same_orders_as_asking_directly(self):
        ProductionTask.objects.filter(task_number="HT90003-1").update(status="PAUSED")
        for who in ("manager", "buyer"):
            rows = [row for name in ("purchase_arrivals", "purchase_needs") for row in self.rows(name, who)]
            paused = {row["task_number"] for row in rows if row.get("task_status")}
            result = self.run_flow(who, BUY).result
            self.assertEqual(paused, {"HT90003-1", "HT90004"})
            self.assertEqual({row["task_number"] for row in result["data"]["rows"]}, {row["task_number"] for row in rows} - paused)
            self.assertTrue(all(number in self.left_out(result) for number in paused))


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
        with patch("apps.assistant.flows.materials.gaps", return_value=materials.Gaps({}, {}, [], [], [])):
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
        planner = self.run_flow("planner", DUE).result
        self.assertTrue(any("看不了外发" in text for text in planner["warnings"]))
        self.assertNotIn(delivery.FINE, {row["verdict"] for row in planner["data"]["rows"]})
        with patch("apps.assistant.tool_queries.can_read_purchases", return_value=False):
            result = self.run_flow("manager", DUE).result
        self.assertTrue(any("看不了采购" in text for text in result["warnings"]))
        self.assertFalse(any(row["materials"] for row in result["data"]["rows"]))

    def test_what_the_manager_closed_stays_closed(self):
        """管理员单独关掉的查询，流程不能绕过去查：主要的关了就跑不了，附带的关了就跳过，并写明没有查。"""
        def run(flow, *closed, who="manager"):
            return execute_tool(self.people[who], "run_flow", json.dumps({"flow": flow}), disabled=closed).result

        for flow, closed in ((OUT, ["outsourcing_status"]), (BUY, ["purchase_arrivals", "purchase_needs"]), (DUE, ["find_tasks"])):
            with self.subTest(flow):
                self.assertIn("管理员没有开放", run(flow, *closed)["error"])
                actor = actor_for(self.people["manager"])
                actor.disabled = tuple(closed)
                self.assertNotIn(flow, flow_tools.open_flows(actor, flow_tools.source_permissions(actor)[0]))
        everything = ["find_tasks", "delivery_risks", "purchase_arrivals", "purchase_needs", "outsourcing_status"]
        for flow in FLOWS:
            self.assertEqual(set(run(flow, *everything)), {"error"})
        self.assertNotIn("run_flow", available_tools(actor_for(self.people["manager"]), everything))
        # 只关一半：另一半照查，关掉的那一半一个字都不能带出来
        half = run(BUY, "purchase_arrivals")
        states = {row["state"] for task in half["data"]["rows"] for row in task["materials"]}
        self.assertFalse(states & {materials.LATE, materials.NEAR, materials.COMING, materials.NO_DATE})
        self.assertNotIn("示例永固五金", json.dumps(half, ensure_ascii=False))
        self.assertTrue(any("采购到货" in text for text in half["warnings"]))
        due = run(DUE, "delivery_risks", "purchase_arrivals", "purchase_needs", "outsourcing_status")
        self.assertTrue(all(not row["materials"] and not row["outside_overdue"] and "why" in row and row["why"] is None for row in due["data"]["rows"]))
        self.assertEqual({row["verdict"] for row in due["data"]["rows"]}, {delivery.LATE, delivery.PARTLY})  # 没查的不能写成没问题
        self.assertEqual(sum("管理员没有开放" in text for text in due["warnings"]), 3)

    def test_found_numbers_are_not_called_missing(self):
        """给了单号又查到了东西，不能同时说“没有查到这张单”。看不了生产任务的采购最容易碰到。"""
        for who, flow, number in (("buyer", BUY, "HT90002"), ("manager", BUY, "HT90002"), ("outsourcer", OUT, "HT90001"), ("manager", DUE, "HT90001"), ("manager", BUY, "HT90003")):
            with self.subTest(f"{who} {flow}"):
                result = self.run_flow(who, flow, task_numbers=[number]).result
                self.assertTrue(result["data"]["rows"])
                self.assertFalse(any("没有查到" in text for text in result.get("warnings", [])), result.get("warnings"))
        for who, flow in (("buyer", BUY), ("outsourcer", OUT), ("manager", DUE)):
            self.assertTrue(any("没有查到生产任务 HT99999" in text for text in self.run_flow(who, flow, task_numbers=["HT99999"]).result["warnings"]))
        self.assertTrue(any("HT90002 没有超期没回的外发" in text for text in self.run_flow("manager", OUT, task_numbers=["HT90002"]).result["warnings"]))
        tomorrow = str(timezone.localdate() + timedelta(days=1))  # 不说到哪天就看到下周日，周一、周二跑时 HT90007 也在里面
        self.assertTrue(any("HT90007 不在这次看的日期里" in text for text in self.run_flow("manager", DUE, task_numbers=["HT90007"], due_to=tomorrow).result["warnings"]))

    def test_off_until_the_manager_opens_it(self):
        self.assertIn("run_flow", default_disabled_tools())
        self.assertNotIn("run_flow", available_tools(actor_for(self.people["manager"]), default_disabled_tools()))
        self.assertTrue(TOOLS["run_flow"].topic)  # 设置页的功能清单里有它


class ManyLinesTests(SimpleTestCase):
    """真实的厂里几十张单缺上千笔料：每张单只列最急的，要催的按供应商、按单归在一起。"""

    def lines(self, state, count, **values):
        return [{"state": state, "material": f"料{index}", "specification": "", "quantity": "5 个", "supplier": "甲厂", "due_date": "2099-01-02", "buy_before": "2099-01-02",
                 "days_late": count - index, "opener": "p1", **values} for index in range(count)]

    def test_each_order_shows_only_the_most_urgent(self):
        rows = [*self.lines(materials.LATE, 2), *self.lines(materials.BUY_NOW, 30)]
        many, few = materials.listed("HT1", rows, 30), materials.listed("HT1", rows, 1)
        self.assertEqual((len(many["materials"]), many["more"][:9], many["counts"]), (3, "还有 29 种没列", "逾期没到 2 笔，该买还没买 30 笔"))
        self.assertEqual(len(few["materials"]), 12)
        self.assertNotIn("more", materials.listed("HT1", rows[:3], 30))

    def test_one_call_per_supplier_and_one_line_per_order(self):
        tasks = {f"HT{number}": [*self.lines(materials.LATE, 3), *self.lines(materials.BUY_NOW, 20), *self.lines(materials.UNSURE, 2, why="没确认")] for number in range(1, 6)}
        tasks["HT9"] = self.lines(materials.LATE, 1, supplier="乙厂", opener="p2", days_late=40)
        texts = [item.text for item in materials.advise(tasks)]
        self.assertEqual(texts[0], "催乙厂到货：HT9 的料0，还差 5 个，约定 01-02，已晚 40 天")  # 晚得最久的在前
        self.assertEqual(texts[1], "催甲厂到货：HT1、HT2、HT3 等 5 张单，一共 15 笔，最久的已晚 3 天")
        self.assertEqual(texts[2], "给 HT1 买 20 种料，最急的是 料0，最迟 01-02 要买，已晚 20 天")
        self.assertEqual(len(texts), 2 + 5 + 5)
        self.assertEqual([(row["supplier"], row["lines"], row["worst_days_late"]) for row in materials.by_supplier(tasks)], [("乙厂", 1, 40), ("甲厂", 15, 3)])

    def test_overdue_outsourcing_is_one_call_per_factory(self):
        def row(number, days, factory="丙厂"):
            return {"id": "x"}, {"factories": [factory], "task_number": number, "craft": "喷", "overdue_days": days, "not_returned": [{"unit": "支", "quantity": 5}]}, "p1"

        texts = [item.text for item in outsourcing.chase([row("HT1", 9), row("HT2", 3), row("HT3", 1, "丁厂")])]
        self.assertEqual(texts, ["催丙厂回货：HT1、HT2，一共 2 笔，最久的已晚 9 天", "催丁厂回货：HT3 喷，还差 5 支，已晚 1 天"])


class AdviceTests(FlowCase):
    def test_the_card_is_there_but_nothing_is_ticked(self):
        """厂长跑：能派给开单人的放进一张卡，默认不勾；不点确认，什么都没有派。"""
        director = Employee.objects.get(pk=self.people["director"])
        before = FactoryWork.objects.count()
        turn = self.answer(self.ask("下周要交的单过一遍", employee=director), use("run_flow", flow=DUE), say("HT90001 已超期，卡上都没有勾。"))
        card = turn.proposals.get()
        self.assertEqual((card.by_request, card.action, card.status), (False, "work-create", "WAITING"))
        self.assertEqual([item.title[:14] for item in card.items.all()], ["催示例永固五金到货：HT90", "催示例明亮喷塑厂回货：HT9"])
        # 催到货派给开采购单的采购，催回货派给开外发单的外协
        self.assertEqual([item.parameters["assignee_id"] for item in card.items.all()], [str(self.people["buyer"]), str(self.people["outsourcer"])])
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
        self.assertEqual(found.action, {"title": "采购单", "path": "/purchase-orders", "now": False})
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
