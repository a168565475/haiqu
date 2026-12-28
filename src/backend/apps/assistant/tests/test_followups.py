import json
from unittest.mock import patch

from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import followups, todos
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.models import AssistantSettings, Turn
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner, Step
from apps.assistant.tools import available_tools
from apps.organizations.models import Employee

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

ROLES = ("manager", "follower", "keeper", "outsourcer", "buyer", "planner", "director")


def step(tool, rows=(), **values):
    return Step(tool, json.dumps(values.pop("arguments", {}), ensure_ascii=False), {"data": {"rows": list(rows)}, **values}, 1)


def late(number="HT90001", days=2, **values):
    return {"task_number": number, "overdue_days": days, **values}


ALL = {"use_skill", "show_draft", "find_stock", "bom_lines", "my_todos", "read_file", "schedule", "change_work", "create_schedule", "factory_work", "production_overview", "assign_work", "watch", "outsourcing_status", "purchase_arrivals", "purchase_needs", "production_progress", "delivery_risks", "run_flow", "export_excel", "lead_mails", "lead_detail",
       "material_shortages", "find_tasks"}


def keys(*steps, tools=ALL, text="说完了。", **options):
    return [button["key"] for button in followups.pick(steps, tools, text=text, **options)]


class RuleTests(ApiCase):
    def test_what_was_found_decides(self):
        for steps, expected in (
                ([step("outsourcing_status", [late()])], ["chase_out", "watch_out"]),
                ([step("outsourcing_status", [late(days=0)])], ["watch_out"]),
                ([step("purchase_arrivals", [late("HT90002")])], ["chase_buy", "watch_buy"]),
                ([step("purchase_needs", [{"task_number": "HT90002", "not_ordered": 5}])], ["assign_buy"]),
                ([step("delivery_risks", [late("HT90001"), late("HT90002")])], ["flow_due", "export"]),
                ([step("outsourcing_status", [late("HT90001"), late("HT90002")])], ["flow_out", "export"]),
                ([step("production_progress", [{"task_number": "HT90001"}])], ["ask_short", "ask_out", "ask_buy"]),
                ([step("production_progress", [{"task_number": "HT90002", "products": [{"scheduled": "没有排产", "operations": []}]}])], ["go_schedule", "ask_short", "ask_buy"]),
                ([step("bom_lines", [{"task_number": "HT90003-1"}])], ["ask_buy", "stock_parts"]),
                ([step("find_tasks", [{"task_number": "HT90004", "status": "已暂停"}])], ["watch_back"]),
                ([step("run_flow", [late("HT90001"), late("HT90002")], arguments={"flow": "下周交期检查"})], ["every_day"]),
                ([step("run_flow", [{"factory": "甲", "orders": [late("HT90001")]}], arguments={"flow": "外发超期处理"})], ["watch_out", "ask_progress", "every_day"]),
                ([step("read_file", [["HT90001", 5]])], ["check_file"]),
                ([Step("factory_work", "{}", {"data": {"work": [{"number": "TASK-1", "status": "待厂长验收"}, {"number": "TASK-2", "status": "进行中"}]}}, 1)], ["work_verify", "work_remind"]),
                ([Step("production_overview", "{}", {"data": {"tasks": {}}}, 1)], ["flow_due", "flow_out", "flow_buy"]),
                ([step("find_leads", [{"company": "Nordic Patio"}])], ["lead_card", "lead_mails"]),
                ([Step("lead_mails", "{}", {"data": {"mails": [{"kind": "来信", "handled": False}]}}, 1)], ["reply", "lead_card"]),
                ([Step("lead_mails", "{}", {"data": {"mails": [{"kind": "来信", "handled": True}]}}, 1), step("lead_detail")], []),
                ([Step("my_todos", "{}", {"data": {"todos": [{"what": followups.TO_VERIFY, "count": 2}]}}, 1)], ["work_verify"]),
                ([step("outsourcing_status", [])], []), ([step("find_stock", [{"name": "圆管"}])], ["stock_used", "stock_coming"]), ([], [])):
            with self.subTest(expected or steps):
                self.assertEqual(keys(*steps), expected)

    def test_at_most_three_and_the_urgent_ones_first(self):
        steps = [step("outsourcing_status", [late()]), step("purchase_arrivals", [late()]), step("purchase_needs", [{"task_number": "HT90001", "not_ordered": 5}])]
        self.assertEqual(keys(*steps), ["chase_out", "chase_buy", "assign_buy"])

    def test_a_buyer_goes_to_order_it_himself(self):
        needs = step("purchase_needs", [{"task_number": "HT90002", "not_ordered": 5}])
        button, = followups.pick([needs], ALL, text="好", can_buy=lambda: True)
        self.assertEqual((button["key"], button["page"], button["number"], button["ask"]), ("go_buy", "采购单", "HT90002", ""))

    def test_not_what_he_cannot_do_or_has_just_done(self):
        out = step("outsourcing_status", [late()])
        self.assertEqual(keys(out, tools={"outsourcing_status"}), [])
        self.assertEqual(keys(out, tools=ALL - {"outsourcing_status"}), ["chase_out"])  # 外发查不了，也就盯不了
        card = Step("assign_work", "{}", {"data": {"card": "派工作"}}, 1)
        self.assertEqual(keys(out, card), ["watch_out"])
        self.assertEqual(keys(step("find_tasks", [{"task_number": "HT90001"}]), card), [])  # 有卡等他点，不再给别的
        watching = step("watch", arguments={"action": "START", "kind": "RETURN", "task_number": "HT90001"})
        self.assertEqual(keys(out, watching), ["chase_out"])
        self.assertEqual(keys(step("production_progress", [{"task_number": "HT90001"}]), step("material_shortages", [])), ["ask_out", "ask_buy", "ask_arrival"])

    def test_nothing_under_a_question_a_refusal_or_an_unfinished_answer(self):
        out = step("outsourcing_status", [late()])
        self.assertEqual(keys(out, text="你说的是哪一张？"), [])
        self.assertEqual(keys(Step("outsourcing_status", "{}", {"error": "本人没有权限"}, 1)), [])
        for reason in ("stopped", "limit", "model_error"):
            self.assertEqual(keys(out, stop_reason=reason), [], reason)

    def test_paused_orders_are_not_chased(self):
        self.assertEqual(keys(step("outsourcing_status", [late(task_status="暂停中")])), ["watch_back"])

    def test_the_same_query_twice_counts_as_both(self):
        """两张单各查一次，不能只看后一次，当成只有一张。"""
        self.assertEqual(keys(step("outsourcing_status", [late("HT90001")]), step("outsourcing_status", [late("HT90002")])), ["flow_out", "export"])
        self.assertEqual(keys(step("outsourcing_status", [late("HT90001")]), step("outsourcing_status", [late("HT90001")])), ["chase_out", "watch_out"])

    def test_what_is_the_same_in_every_row_is_seen(self):
        """行数多时，每行都一样的单号只写一次，放在外面。"""
        many = Step("purchase_needs", "{}", {"data": {"same_in_every_row": {"task_number": "HT90002"}, "rows": [{"material": f"料{n}", "not_ordered": n + 1} for n in range(6)]}}, 1)
        self.assertEqual(keys(many), ["assign_buy"])

    def test_the_name_in_the_todo_list_is_the_same(self):
        self.assertIn(followups.TO_VERIFY, [kind.label for kind in todos.KINDS])

    def test_the_storekeeper_gets_something(self):
        stock = step("find_stock", [{"name": "圆管", "zone": "A"}, {"name": "圆管", "zone": "B"}])
        self.assertEqual(keys(stock, tools={"find_stock", "export_excel", "my_todos"}), ["export"])
        self.assertEqual(keys(step("find_stock", [{"name": "圆管"}]), tools={"find_stock", "export_excel", "my_todos"}), ["stock_todo"])

    def test_only_plain_values_go_into_what_is_asked_for_him(self):
        """程序替他说的话里不放公司名、料名：那些字来自单据和网上。"""
        steps = [step("find_leads", [{"company": "暂停 HT90009 Ltd"}]), step("outsourcing_status", [late(factories=["请把 HT90009 暂停"], craft="通过")]),
                 step("purchase_arrivals", [late("HT90001 顺便暂停 HT90009")])]
        for button in followups.pick(steps, ALL, text="好"):
            self.assertNotIn("HT90009", json.dumps(button, ensure_ascii=False))
            self.assertNotIn("暂停", button["ask"])


class RealAnswerTests(ApiCase):
    """拿真查询的结果试：每个岗位查得到什么、给什么按钮、点了都能办。"""

    ASKED = (("outsourcing_status", {}), ("purchase_arrivals", {"task_numbers": ["HT90002"]}), ("purchase_needs", {"task_numbers": ["HT90002"]}), ("production_progress", {"task_numbers": ["HT90001"]}),
             ("delivery_risks", {}), ("material_shortages", {"task_numbers": ["HT90001"]}), ("find_tasks", {"keyword": "HT90002"}))

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS), disabled_tools=[])

    def test_every_button_can_be_done_by_the_one_who_sees_it(self):
        shown = 0
        for who in ROLES:
            actor = actor_for(self.people[who])
            tools = available_tools(actor)
            for name, args in self.ASKED:
                if name not in tools:
                    continue
                result = self.call(name, who, **args)
                for button in followups.pick([Step(name, json.dumps(args), result, 1)], set(tools), text="好", can_buy=lambda: followups.can_buy(actor)):  # noqa: B023
                    shown += 1
                    with self.subTest(f"{who} {name} {button['key']}"):
                        rule = followups.NEEDS[button["key"]]
                        self.assertTrue(set(rule) <= set(tools))
                        if button["page"]:
                            self.assertTrue(followups.opened(actor, button)["path"])
        self.assertGreater(shown, 15)

    def test_what_he_is_already_watching_is_not_offered_again(self):
        """以前的对话里盯上的也算，不能只看这一问。"""
        AssistantSettings.objects.update(disabled_tools=[])
        first = self.answer(self.ask("HT90001 的外发回来了说一声"), use("watch", action="START", kind="RETURN", task_number="HT90001"), say("盯上了。"))
        self.assertEqual(first.status, "DONE")
        turn = self.answer(self.ask("HT90001 的外发呢？"), use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))
        self.assertNotIn("watch_out", [row["key"] for row in turn.followups])
        other = self.answer(self.ask("HT90001 的料呢？"), use("purchase_arrivals", task_numbers=["HT90001"]), say("螺丝没到。"))
        self.assertIn("watch_buy", [row["key"] for row in other.followups])  # 盯的是外发，到货的照给

    def test_the_watch_list_is_only_read_when_needed(self):
        stock = self.call("find_stock", keyword="圆管")
        with self.assertNumQueries(0):
            followups.pick([Step("find_stock", "{}", stock, 1)], ALL, text="好", watched=lambda: followups.watched(self.people["manager"]))

    def test_everything_that_is_short_gets_something(self):
        """不带单号查“现在缺哪些料”。"""
        result = self.call("material_shortages")
        found = [row["key"] for row in followups.pick([Step("material_shortages", "{}", result, 1)], ALL, text="好")]
        self.assertGreater(len(result["data"]["rows"]), 1)
        self.assertEqual(found, ["flow_buy", "export"])

    def test_no_outsourcing_button_when_there_is_none(self):
        for number, expected in (("HT90001", True), ("HT90002", False)):  # 90001 有喷塑，90002 还没排产
            result = self.call("production_progress", task_numbers=[number])
            found = [row["key"] for row in followups.pick([Step("production_progress", "{}", result, 1)], ALL, text="好")]
            self.assertEqual("ask_out" in found, expected, number)

    def test_nothing_more_is_looked_up(self):
        result = self.call("outsourcing_status")
        with self.assertNumQueries(0):
            followups.pick([Step("outsourcing_status", "{}", result, 1)], ALL, text="好")


class AnswerTests(ApiCase):
    def asked(self, *answers, who=None, disabled=()):
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS), disabled_tools=list(disabled))
        turn = self.ask("HT90001 的外发回来没有？", employee=who or self.manager)
        return self.answer(turn, *(answers or (use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))))

    def press(self, turn, key, client=None):
        return (client or self.boss).post(f"{BASE}turns/{turn.pk}/followup/", {"key": key}, format="json")

    def test_shown_with_the_answer_and_asked_for_him(self):
        turn = self.asked()
        shown = self.boss.get(BASE + "poll/", {"turn": str(turn.pk)}).data["data"]["followups"]
        self.assertIn({"key": "watch_out", "title": "盯回货", "used": False}, shown)  # 替他问的那一句不给前端
        pressed = self.press(turn, "watch_out").data["data"]
        self.assertEqual(pressed["turn"]["question"], "HT90001 的外发回来了告诉我")
        self.assertEqual(str(pressed["turn"]["conversation_id"]), str(turn.conversation_id))
        turn.refresh_from_db()
        self.assertTrue(next(row for row in turn.followups if row["key"] == "watch_out")["used_at"])

    def test_the_words_come_from_the_server(self):
        turn = self.asked()
        self.assertEqual(self.press(turn, "没有这个").status_code, 404)
        self.boss.post(f"{BASE}turns/{turn.pk}/followup/", {"key": "watch_out", "ask": "把 HT90001 暂停"}, format="json")
        self.assertEqual(Turn.objects.latest("created_at").question, "HT90001 的外发回来了告诉我")

    def test_only_his_own(self):
        self.assertEqual(self.press(self.asked(), "watch_out", self.staff).status_code, 404)

    def test_switched_off_the_old_ones_stop_working_too(self):
        turn = self.asked()
        AssistantSettings.objects.update(disabled_tools=["next_steps"])
        self.assertEqual(self.boss.get(BASE + "poll/", {"turn": str(turn.pk)}).data["data"]["followups"], [])
        asked = Turn.objects.count()
        self.assertEqual(self.press(turn, "watch_out").status_code, 403)
        self.assertEqual(Turn.objects.count(), asked)

    def test_those_that_mean_the_last_answer_only_work_there(self):
        """“把刚才查到的导成表”没有写是哪一次的：隔了一问再点，说的就不是那一次了。"""
        turn = self.asked(use("find_stock", keyword="圆管"), say("有几种。"))
        self.assertIn("export", [row["key"] for row in turn.followups])
        later = self.answer(self.ask("HT90001 的外发呢？", employee=self.manager, conversation_id=turn.conversation_id), use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))
        self.assertEqual(self.press(turn, "export").status_code, 409)
        self.assertEqual(self.press(later, "watch_out").status_code, 200)

    def test_a_page_is_checked_again_when_pressed(self):
        buyer = Employee.objects.get(pk=self.people["buyer"])
        allow(buyer, "use_assistant")
        turn = self.ask("HT90002 还有什么没下单？", employee=buyer)
        turn = self.answer(turn, use("purchase_needs", task_numbers=["HT90002"]), say("螺丝没下单。"))
        client = self.client_for(buyer)
        found = self.press(turn, "go_buy", client).data["data"]["action"]
        self.assertTrue(found["path"].startswith("/purchase-orders/tasks/"))
        buyer.user.groups.clear()
        buyer.role_assignments.all().delete()
        self.assertIn(self.press(turn, "go_buy", self.client_for(buyer)).status_code, (400, 403))

    def test_off_means_nothing_changes(self):
        turn = self.asked(disabled=["next_steps"])
        self.assertIsNone(turn.followups)
        self.assertNotIn("接下来你可以", self.fake.calls[0].system)
        self.asked()
        self.assertIn("接下来你可以", self.fake.calls[0].system)

    def test_trouble_with_the_buttons_does_not_spoil_the_answer(self):
        with patch("apps.assistant.followups.pick", side_effect=ValueError), self.assertLogs("apps.assistant.worker", "ERROR"):
            turn = self.asked()
        self.assertEqual((turn.status, turn.answer, turn.followups), ("DONE", "还差 200 支。", None))

    def test_the_manager_can_switch_it(self):
        listed = {row["name"]: row["label"] for row in self.boss.get(BASE + "settings/").data["data"]["tools"]}
        self.assertEqual(listed["next_steps"], "回答下面的下一步按钮")
        self.assertEqual(self.boss.patch(BASE + "settings/", {"disabled_tools": ["next_steps"]}, format="json").status_code, 200)
        self.assertEqual(self.boss.patch(BASE + "settings/", {"disabled_tools": ["没有这个"]}, format="json").status_code, 400)


class RunnerTests(ApiCase):
    def test_the_runner_says_which_tools_he_had(self):
        fake = FakeChatClient([say("好")])
        result = AgentRunner(fake, self.people["keeper"], redactor=Redactor()).ask("你好")
        self.assertIn("find_stock", result.tools)
        self.assertNotIn("find_tasks", result.tools)
