import json
from decimal import Decimal

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import AssistantMessage, FakeChatClient, ToolCall, ToolMessage, UserMessage
from apps.assistant.grounding import unverified
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner, RunLimits
from apps.organizations.models import Employee

from .test_tools import DemoCase


def use(name, call_id="c1", **args):
    return AssistantMessage(tool_calls=(ToolCall(call_id, name, json.dumps(args, ensure_ascii=False)),), raw=({"type": "reasoning"},))


def say(text):
    return AssistantMessage(text)


class RunnerTests(DemoCase):
    def ask(self, question, *answers, who="manager", history=(), limits=RunLimits(), **kwargs):
        self.client_ = FakeChatClient(answers)
        runner = AgentRunner(self.client_, self.people[who], redactor=Redactor.from_database(), limits=limits, **kwargs)
        return runner.ask(question, history)

    def test_looks_up_then_answers(self):
        result = self.ask("黑色圆管还有多少？", use("find_stock", keyword="黑色 圆管"), say("还有 320 根。"),
                          cost=lambda i, o, c: Decimal("0.01"))
        self.assertEqual((result.text, result.stop_reason, result.rounds, result.unverified), ("还有 320 根。", "answered", 2, []))
        self.assertEqual([step.tool for step in result.steps], ["find_stock"])
        self.assertEqual((result.input_tokens, result.output_tokens, result.cost_usd), (200, 40, Decimal("0.02")))
        second = self.client_.calls[1]
        self.assertEqual(second.messages[1].raw, ({"type": "reasoning"},))  # 同一问内带回推理
        self.assertIn("320", second.messages[2].output)
        self.assertTrue(all(not getattr(item, "raw", ()) for item in result.messages))  # 留给下一问的不带

    def test_customer_names_never_reach_the_model(self):
        result = self.ask("北岸花园还有哪些单？", use("find_tasks", keyword="客户#1", status="OPEN"), say("客户#1 有 HT90001 等 3 张。"))
        sent = "".join(call.system + str(call.messages) for call in self.client_.calls)
        self.assertNotIn("北岸花园", sent)
        self.assertIn("客户#1", self.client_.calls[1].messages[2].output)
        self.assertEqual(json.loads(result.steps[0].arguments)["keyword"], "北岸花园")
        self.assertEqual(result.steps[0].result["total"], 3)
        self.assertEqual(result.text, "北岸花园 有 HT90001 等 3 张。")

    def test_bad_calls_go_back_to_the_model(self):
        broken = AssistantMessage(tool_calls=(ToolCall("a", "find_tasks", "{坏"), ToolCall("b", "no_such_tool", "{}")))
        result = self.ask("查单", broken, say("没查到。"))
        self.assertEqual(result.stop_reason, "answered")
        outputs = [item.output for item in self.client_.calls[1].messages if isinstance(item, ToolMessage)]
        self.assertEqual(len(outputs), 2)
        self.assertTrue(all("error" in output for output in outputs))

    def test_employee_disabled_in_the_middle_is_denied(self):
        def disable(request):
            Employee.objects.filter(pk=self.people["manager"]).update(status="LEFT")
            return use("find_tasks")

        result = self.ask("查单", disable, say("不该走到这里"))
        self.assertEqual((result.stop_reason, result.text, len(self.client_.calls)), ("denied", "", 1))

    def test_limits_force_a_final_answer_without_tools(self):
        for limits in (RunLimits(rounds=2), RunLimits(tool_calls=2), RunLimits(seconds=0)):
            with self.subTest(limits=limits):
                answers = [] if limits.seconds == 0 else [use("find_tasks"), use("find_tasks")]
                result = self.ask("查单", *answers, say("只查了一部分。"), limits=limits)
                self.assertEqual((result.stop_reason, result.text), ("limit", "只查了一部分。"))
                self.assertEqual(self.client_.calls[-1].tools, ())
                self.assertIn("不能再查", self.client_.calls[-1].system)

    def test_many_calls_in_one_round_stop_at_the_limit(self):
        many = AssistantMessage(tool_calls=tuple(ToolCall(str(i), "find_tasks", "{}") for i in range(5)))
        result = self.ask("查单", many, say("好"), limits=RunLimits(tool_calls=3))
        self.assertEqual(len(result.steps), 3)
        outputs = [item.output for item in self.client_.calls[1].messages if isinstance(item, ToolMessage)]
        self.assertEqual(sum("已经用完" in output for output in outputs), 2)  # 每个调用都要有回复，否则接口报错

    def test_model_failure_is_reported(self):
        result = self.ask("查单", LLMError("CONNECTION_FAILED", "连不上"))
        self.assertEqual((result.stop_reason, result.error, result.text), ("model_error", "CONNECTION_FAILED", ""))

    def test_follow_up_carries_history(self):
        first = self.ask("黑色圆管还有多少？", use("find_stock", keyword="黑色 圆管"), say("320 根。"))
        self.ask("方管呢？", say("我查一下"), history=first.messages)
        messages = self.client_.calls[0].messages
        self.assertEqual([type(item) for item in messages], [UserMessage, AssistantMessage, ToolMessage, AssistantMessage, UserMessage])

    def test_tools_offered_match_the_person(self):
        self.ask("有几张单？", say("没有权限"), who="nobody")
        self.assertEqual({tool.name for tool in self.client_.calls[0].tools}, {"open_page", "search_history", "remember", "read_file", "export_excel", "my_todos"})
        self.assertIn("周示例", self.client_.calls[0].system)
        self.assertIn("他不能让你查或办的只有这几类：生产任务和进度、缺料、外发加工、出勤和报工、库存、采购、还没下单的料、BOM 用料、公司资料库、开采购单、领料单。", self.client_.calls[0].system)
        self.ask("有几张单？", say("3 张"))
        self.assertNotIn("他不能让你查或办的", self.client_.calls[0].system)

    def test_what_he_may_not_look_up_is_not_taken_too_far(self):
        """查不了的只是那几类内容：页面照样去开，能查的先查。看不了缺料、但看得了采购的，要去查没下单的料，不能一口回绝。"""
        def rules(who):
            self.ask("还差什么？", say("好"), who=who)
            return next(row for row in self.client_.calls[0].system.splitlines() if "他不能让你查或办的" in row)

        hint = "去查还没下单的料和采购到货"
        for who, instead in (("planner", True), ("keeper", False), ("nobody", False)):
            with self.subTest(who):
                text = rules(who)
                self.assertIn("不管页面", text)
                self.assertIn("先把能查的查了", text)
                self.assertEqual(hint in text, instead)
                # 库存是另一个查询、另一项权限：只有真查不了库存的人，这一行里才能出现“库存”
                self.assertEqual("库存" in text, "find_stock" not in {tool.name for tool in self.client_.calls[0].tools})
        self.assertIn("没调用过，不要说他没有权限打开", self.client_.calls[0].system)

    def test_unverified_numbers_and_references(self):
        evidence = ["HT90001 有多少？", {"quantity": 1320, "due": "2026-12-24"}]
        self.assertEqual(unverified("HT90001 有 1,320 根，12月24日到。", evidence), [])
        self.assertEqual(unverified("HT90009 有 999 根，另有 1320.5 米", evidence), ["HT90009", "1320.5", "999"])
        self.assertEqual(unverified("80 根 × 8 = 640 支，800 − 640 = 160 支，80 × 9 = 700", [{"a": 80, "b": 800}]), ["700"])
