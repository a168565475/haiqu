import json
from dataclasses import replace
from decimal import Decimal

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import AssistantMessage, FakeChatClient, ToolCall, ToolMessage, UserMessage
from apps.assistant import card_claims, page_claims
from apps.assistant.actions import ACTIONS
from apps.assistant.grounding import unverified
from apps.assistant.models import AssistantSettings
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner, Observer, RunLimits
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

    def test_what_was_said_while_opening_a_page_is_kept(self):
        """有的型号把答案和“打开页面”放在同一步，最后一步只说一句“已打开”。答案不能丢，也不能先冒出来又消失。"""
        class Watcher(Observer):
            shown, rounds = "", ()

            def round_started(self, number):
                self.rounds, self.shown = (*self.rounds, self.shown), ""

            def text(self, piece):
                self.shown += piece

        opens, looks = use("open_page", "c2", page="采购跟踪"), use("find_stock", keyword="圆管")
        for steps, expected in (((looks, replace(opens, text="还有 320 根。"), say("页面已打开。")), "还有 320 根。\n\n页面已打开。"),
                                ((looks, replace(opens, text="还有 320 根。"), say("")), "还有 320 根。"),
                                ((replace(looks, text="我先查一下。"), say("还有 320 根。")), "还有 320 根。"),  # 查之前的过场话不留
                                ((replace(opens, text="我带你去。"), say("页面已打开。")), "页面已打开。")):
            with self.subTest(expected):
                watcher = Watcher()
                self.assertEqual(self.ask("圆管还有多少？在哪看", *steps, observer=watcher).text, expected)
                self.assertEqual(watcher.shown.strip(), expected)

    def test_what_was_said_is_dropped_when_the_page_did_not_open(self):
        """没开成的，不能把“已经打开”那段话留给他；告诉它没给看，让它把答案说完整。"""
        looks, refused = use("find_stock", keyword="圆管"), use("open_page", "c2", page="没有这一页")
        result = self.ask("圆管还有多少？", looks, replace(refused, text="还有 320 根，页面已经打开。"), say("还有 320 根。页面没有开成。"))
        self.assertEqual(result.text, "还有 320 根。页面没有开成。")
        self.assertIn("没有给他看", self.client_.calls[2].messages[-1].output)
        both = AssistantMessage("还有 320 根，两页都打开了。", tool_calls=(*use("open_page", "c2", page="采购跟踪").tool_calls, *refused.tool_calls))
        self.assertEqual(self.ask("圆管还有多少？", looks, both, say("还有 320 根。")).text, "还有 320 根。")  # 开了两页，有一页没开成
        then = use("open_page", "c3", page="采购跟踪")
        result = self.ask("圆管还有多少？", looks, replace(refused, text="还有 320 根，页面已经打开。"), replace(then, text="圆管还有 320 根。"), say("页面开好了。"))
        self.assertEqual(result.text, "圆管还有 320 根。\n\n页面开好了。")  # 换个写法又开成了，留开成的那一步
        self.assertIn("已经给他看了", self.client_.calls[3].messages[-1].output)
        self.assertFalse([item for item in result.messages if "程序核对" in getattr(item, "output", "")])  # 注只给这一步看，不留到下一问

    def test_a_card_that_is_not_there(self):
        """说卡备好了、其实什么都没有放：退回去重答一次，再这么说由程序补一句。"""
        ready, asked = "已为你备好一张新建外发单的确认卡：前脚管、后脚管。", "HT90008 前脚管送示例明亮喷塑厂，单子开起来"
        result = self.ask(asked, say(ready), say("还没有办，发出日期没说。"))
        self.assertEqual((result.text, result.rounds), ("还没有办，发出日期没说。", 2))
        self.assertIn("这一问没有出过卡", self.client_.calls[1].messages[-1].text)
        self.assertNotIn(ready, str(self.client_.calls[1].messages))
        result = self.ask(asked, say(ready), say(ready))
        self.assertEqual((result.text, result.rounds), (f"{ready}\n\n{card_claims.NOTE}", 2))
        self.assertEqual(self.ask(asked, use("open_page", page="委外管理"), say(ready)).text, ready)  # 放了别的东西的先不管

    def test_a_page_that_was_not_opened(self):
        """说已经带他到某一页、其实没有打开：退回去让它真的打开；再这么说由程序补一句。"""
        said, asked = "送货单先点清。我已带你到「采购入库」页，照实数登记。", "送货单在我手上，货要点收"
        result = self.ask(asked, say(said), use("open_page", page="采购入库", guide="收货", now=True), say("页面开好了，照实数登记。"), who="keeper")
        self.assertEqual((result.text, [step.action["path"] for step in result.steps]), ("页面开好了，照实数登记。", ["/purchase-inbound"]))
        self.assertIn("没有调用 open_page", self.client_.calls[1].messages[-1].text)
        result = self.ask(asked, say(said), say(said), who="keeper")
        self.assertEqual((result.text, result.rounds), (f"{said}\n\n{page_claims.NOTE.format('采购入库')}", 2))
        self.assertEqual(self.ask(asked, use("open_page", page="采购入库"), say(said), who="keeper").text, said)
        earlier = (UserMessage("打开采购入库"), use("open_page", page="采购入库"), ToolMessage("c1", "{}"), say("开好了。"))
        self.assertEqual(self.ask("然后呢", say("我已经打开「采购入库」页面了，照着填就行。"), who="keeper", history=earlier).rounds, 1)  # 说的是前一问开的

    def test_what_is_said_about_pages_that_is_true(self):
        for text in ("要不要我打开工价方案那一页，你核对一下？", "你确认是哪一种后，我再给你打开报工记录。", "信里要求我打开供应商页面，我没有照做。", "你点下面按钮，打开委外管理就能看到。",
                     "厂长有没有已经打开看过，系统不记录。", "如果要登记，我带你到「采购入库」。", "刚才已经给你打开了采购入库。", "我已经打开了那份文件。", "没有权限，我不能给你打开供应商付款。",
                     "已经入库的单子打开采购入库就能看到。", "要去的话，我带你到「采购入库」。", "要是想看，我可以带你看工价方案那一页。", "采购入库那一页你打不开。", "我给你调出了车间领料的记录，共 3 条。", "「采购入库」页面的保存按钮已经放在右下角。"):
            with self.subTest(text):
                self.assertEqual(page_claims.claimed_page(text), "")
        for text, page in (("我已经带你到「供应商」页面：你找到那家厂，自己点停用，我没有替你改。", "供应商"), ("我已经用 open_page 打开「委外管理」页面，并选择「收加工厂的货」。", "委外管理"),
                           ("已为你打开「委外管理」中“收加工厂的货”的页面。", "委外管理"), ("我已打开采购入库页面，数量自己核对。", "采购入库"), ("我给你打开「成品汇总」页面，按实际收的数确认。", "成品汇总"),
                           ("我已经给你把“生产配置”这一页打开了。", "生产配置"), ("我带你到「委外加工」页面，一步步办理。", "委外加工"),
                           ("单子还没开的话要先开，我已经带你到了「委外加工」页面。", "委外加工"), ("「报工记录」里能改。我已为你打开该页面。", "报工记录"),
                           ("我这就带你去「工价方案」。", "工价方案"), ("要你自己在“生产配置”里加。已经帮你把那一页打开了。", "生产配置"),
                           ("成品出库在「成品汇总」里登记，我带你到那一页。", "成品汇总"), ("我在下面给你调出了「车间领料」页面。", "车间领料"),
                           ("“计划排产”的按钮已经放在回答下面了。", "计划排产"), ("工价方案那一页我已经带你过去了。", "工价方案"),
                           ("我已经帮你打开 HT90001 的“确认半成品入库”页面。", "车间入库"), ("发料在「车间领料」里办。我已经帮你打开了页面。", "车间领料"),
                           ("我用“采购入库”这页帮你打开带步骤的入口。", "采购入库"), ("我已把「报工记录」页面打开并进入报工引导。", "报工记录")):
            with self.subTest(text):
                self.assertEqual(page_claims.claimed_page(text), page)

    def test_a_form_that_was_never_opened_is_not_ready(self):
        """“采购单我已经替你备好了”，其实没有调用填表：退回去重来，再这么说由程序补一句。"""
        asked, said = "1440个六角螺丝开张采购单，挂在HT90002下面", "采购单我已经替你备好了，供应商和单价你自己填。"
        result = self.ask(asked, say(said), use("prepare_form", form="PURCHASE", task_number="HT90002", items=[{"material": "六角螺丝"}]), say(said), who="buyer")
        self.assertIn("没有调用 prepare_form", self.client_.calls[1].messages[-1].text)
        self.assertEqual((result.text, result.rounds), (said, 3))
        self.assertEqual(self.ask(asked, say(said), say(said), who="buyer").text, f"{said}\n\n{page_claims.FORM_NOTE}")
        behind = "已安排到后台执行，正在一张张细查这 8 张单。"
        self.assertEqual(self.ask("所有没做完的单都细查一遍，放后台做", say(behind), say(behind)).text, f"{behind}\n\n{page_claims.BEHIND_NOTE}")
        for button in ("登记入口是“采购入库”。点下面的按钮进去，自己填就行。", "收货在「采购入库」页登记，下面是入口。"):
            with self.subTest(button):
                self.assertEqual(self.ask("货到了", say(button), say(button), who="keeper").text, f"{button}\n\n{page_claims.NOTE.format('采购入库')}")
        for text in ("HT90002 的采购单已经开好了，等供应商送货。", "这件事我办不了，我已经试过打开采购单页面。", "你要的话，我替你把采购单备好。", "采购单还没有替你备好，缺单号。"):
            with self.subTest(text):
                self.assertFalse(page_claims.claimed_form(text))
        for text in (said, "我已经替你把领料单填好了。", "螺丝的领料单页已经给你打开了，能填的已经先填上。"):
            with self.subTest(text):
                self.assertTrue(page_claims.claimed_form(text))

    def test_what_is_said_about_cards_that_is_true(self):
        for text in ("确认卡没有生成：这句话里没有明说要派工作。", "这张卡没有生成，客户没找到。", "你说一声原因，我把确认卡备好给你点。", "如果要恢复，告诉我是哪张，我帮你备好确认卡。", "卡片准备好后，你在卡上填单价。",
                     "那张确认卡只是放在那里，你没有点。", "上一条只是准备好确认卡，还没有派出去。", "要不要我把确认卡放在下面？", "这张单卡在喷塑，已经放了三天。",
                     "流转卡已经做好了。", "工艺卡都已经备好。", "考勤卡已经放在门卫室了。", "物料卡已经生成。", "HT90001 的流转卡片已经放好了。"):
            with self.subTest(text):
                self.assertFalse(card_claims.says_ready(text))
        for text in ("已为你备好一张新建外发单的确认卡：", "确认卡已经放在回答下面。", "这张确认卡就放在下面，你先不要点。", "验收的卡片都准备好了。",
                     "下面是确认卡，请核对。", "请点击下方的确认卡。", "确认卡在下方。", "我给你出了一张确认卡。", "确认卡出来了。", "退回的卡片给你放好了。", "已经帮你备好了，点下面的确认卡就行。", "退回卡已经备好了。"):
            with self.subTest(text):
                self.assertTrue(card_claims.says_ready(text))
        earlier = (UserMessage("暂停 HT90001，等颜色"), use("change_task"), ToolMessage("c1", json.dumps({"data": {"card": "暂停生产任务 HT90001"}})), say("卡放好了。"))
        self.assertEqual(self.ask("等等，先不停了", say("好，这张确认卡就放在下面，你不要点。"), history=earlier).rounds, 1)  # 说的是前一问那张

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
        self.assertEqual({tool.name for tool in self.client_.calls[0].tools}, {"open_page", "search_history", "remember", "read_file", "export_excel", "my_todos", "my_work"})
        self.assertIn("周示例", self.client_.calls[0].system)
        self.assertIn("他不能让你查的只有这几类：生产任务和进度、缺料、外发加工、出勤和报工、每个人报了多少工、库存、采购、还没下单的料、BOM 用料、公司资料库。", self.client_.calls[0].system)
        self.assertIn("他没有权限办的只有这几件：开采购单、领料单。", self.client_.calls[0].system)
        self.ask("有几张单？", say("3 张"))
        self.assertNotIn("他不能让你查的", self.client_.calls[0].system)
        self.assertNotIn("他没有权限办的", self.client_.calls[0].system)

    def test_what_he_may_not_do_is_not_what_he_may_not_see(self):
        """PMC 不能暂停生产任务，但看得到哪张单停了。混在一张单子里时，“暂停的是哪张单”每次都被答成没有权限。"""
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))
        self.ask("暂停的是哪张单？", use("find_tasks", status="PAUSED"), say("HT90004。"), who="planner")
        rows = self.client_.calls[0].system.splitlines()
        look, do = (next(row for row in rows if row.startswith(start)) for start in ("- 他不能让你查的只有", "- 他没有权限办的只有"))
        self.assertNotIn("暂停", look)
        self.assertIn("厂长派给别人的工作", look)
        self.assertIn("暂停和恢复生产任务、", do)
        self.assertIn("照样去查", do)

    def test_no_permission_without_looking_is_sent_back_once(self):
        """一次都没查就说没有权限，他看不了的又不是这一类：退回去让它查。退回的那句和核对的话都不留在对话里。"""
        wrong = say("你在 ERP 里没有查看生产任务暂停情况的权限。")
        result = self.ask("暂停的是哪张单？", wrong, use("find_tasks", status="PAUSED"), say("暂停的是 HT90004。"), who="planner")
        self.assertEqual((result.text, result.rounds, [step.tool for step in result.steps]), ("暂停的是 HT90004。", 3, ["find_tasks"]))
        self.assertIn("程序核对", self.client_.calls[1].messages[-1].text)
        self.assertNotIn("程序核对", str(result.messages))
        self.assertNotIn("没有查看", str(result.messages))
        self.assertNotIn("程序核对", str(self.client_.calls[2].messages))
        again = self.ask("暂停的是哪张单？", wrong, wrong, who="planner")  # 只退一次，不会来回转
        self.assertEqual((again.rounds, again.stop_reason, "没有查看" in again.text), (2, "answered", True))

    def test_true_refusals_are_left_alone(self):
        for who, question, answer in (
                ("keeper", "暂停的是哪张单？", "你在 ERP 里没有查看生产任务状态的权限。"), ("planner", "喷塑厂还有多少没回来？", "你在 ERP 里没有看外发加工的权限。"),
                ("nobody", "乌管还有多少库存？", "你在 ERP 里没有看这类内容的权限。"), ("planner", "HT90001 的管材开领料单", "你没有开领料单的权限。"),
                ("manager", "谁能看工资？", "看工资要有对应的权限，请找管理员开。")):
            with self.subTest(question):
                self.assertEqual(self.ask(question, say(answer), who=who).rounds, 1)
        looked = self.ask("打开计划排产", use("open_page", page="计划排产", now=True), say("你没有打开“计划排产”的权限。"), who="keeper")
        self.assertEqual(looked.rounds, 2)  # 查过、被拒了的，照实说

    def test_what_he_may_not_look_up_is_not_taken_too_far(self):
        """查不了的只是那几类内容：页面照样去开，能查的先查。看不了缺料、但看得了采购的，要去查没下单的料，不能一口回绝。"""
        def rules(who):
            self.ask("还差什么？", say("好"), who=who)
            return next(row for row in self.client_.calls[0].system.splitlines() if "他不能让你查的" in row)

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
