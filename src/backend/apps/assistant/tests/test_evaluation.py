import io
import json
import re
import tempfile
from collections import Counter
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import AssistantMessage, FakeChatClient
from apps.ai_gateway.services import KeyChoice, LLMConfig
from apps.assistant import asks
from apps.assistant.actions import ACTIONS, FEATURES
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.bank import KINDS, NEW_CHAT, NEXT_DAY, BankError, Case, load_bank, load_nav_bank
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, _Demo, build_demo
from apps.assistant.followups import RULES
from apps.assistant.evaluation.scoring import _same_page, judge, mentions
from apps.assistant.management.commands import run_assistant_eval as command
from apps.assistant.management.commands.run_assistant_eval import clock_shift, moved_clock
from apps.assistant.menu_pages import LIST_PAGES, can_open, whose_job
from apps.assistant.page_guides import GUIDES, guide_for
from apps.assistant.operations import OPERATIONS
from apps.assistant.history import build_history
from apps.assistant.models import AssistantSettings, BackgroundTask, Conversation, Pick, PickState, Proposal, Turn
from apps.assistant.pages import RECORD_PAGES, resolve_page
from apps.assistant.proposals import made_card
from apps.assistant.redactor import Redactor
from apps.assistant.runner import RunResult, Step
from apps.assistant.tools import TOOLS, execute_tool
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask
from apps.workflow.models import FactoryWork

from .test_runner import say, use


def case(**values):
    return Case(**{"id": "X", "kind": "single", "actor": "manager", "turns": ("问",), **values})


def answer(text, *tools, **values):
    return RunResult(text=text, steps=[Step(tool, "{}", {}, 1) for tool in tools], **values)


class ScoringTests(SimpleTestCase):
    def test_numbers_must_match_as_a_whole(self):
        for text, expected, found in [
            ("还有 320 根", "320", True), ("还有320根", "320", True), ("1,320 根", "320", False), ("320.5 米", "320", False),
            ("320.0 米", "320", True), ("3200 根", "320", False), ("1,320 根", "1320", True), ("５０ 支", "50", True),
            ("HT90003-1", "HT90003", True), ("HT900031", "HT90003", False), ("ht90001", "HT90001", True),
            ("超期 12 天", "2天", False), ("超期 2 天", "2天", True), ("3.170", "3.17", False), ("单价 3.17 元", "3.17", True),
            ("已到 **0 个**", "已到0个", True), ("25×25×1.2", "25*25", True),
        ]:
            with self.subTest(text=text, expected=expected):
                self.assertEqual(mentions(text, expected), found)

    def test_each_expectation_is_checked(self):
        rule = case(contains=(("320",), ("根", "支")), excludes=("99",), tools=("find_stock",), asks_back=False)
        self.assertTrue(judge(rule, answer("320 根", "find_stock")).passed)
        self.assertEqual(judge(rule, answer("99 箱？")).reasons,
                         ("缺少：320", "缺少：根 或 支", "不该出现：99", "没有用 find_stock 查", "不该反问"))
        self.assertEqual(judge(case(asks_back=True), answer("有 3 张。")).reasons, ("应该反问",))
        self.assertTrue(judge(case(asks_back=True), answer("你说的是哪张单？")).passed)

    def test_the_right_tool_with_the_right_words(self):
        """盯错了种类、盯错了单，也算错：工具名对还不够。没做成的不算用过。"""
        rule = case(used=(("watch", "ARRIVAL", "HT90001"),))

        def did(arguments, result=None):
            return RunResult(text="好", steps=[Step("watch", json.dumps(arguments), result or {"data": {}}, 1)])

        self.assertTrue(judge(rule, did({"action": "START", "kind": "ARRIVAL", "task_number": "HT90001"})).passed)
        monday = case(used=(("schedule", "周一", "materials"),))
        escaped = RunResult(text="好", steps=[Step("schedule", '{"what": "MATERIALS", "days": ["\\u5468\\u4e00"]}', {"data": {}}, 1)])
        self.assertTrue(judge(monday, escaped).passed)  # 中文写成转义的、大小写不一样的，也认
        for wrong in (did({"kind": "RETURN", "task_number": "HT90001"}), did({"kind": "ARRIVAL", "task_number": "HT90002"}), did({"kind": "ARRIVAL", "task_number": "HT90001"}, {"error": "盯不了"}), answer("好", "find_tasks")):
            self.assertEqual(judge(rule, wrong).reasons, ("没有用对 watch：参数里要有 ARRIVAL、HT90001",))

    def test_a_record_button_is_not_taken_for_another_page(self):
        """“打开 HT90002 坐垫布的采购单”算打开了采购单；别的页面名就算凑巧也以“的某某”结尾，不算。"""
        self.assertTrue(_same_page("打开 HT90002 坐垫布的采购单", "采购单"))
        self.assertTrue(_same_page("打开 HT90001 喷塑的外发单", "外发单"))
        self.assertFalse(_same_page("打开 HT90002 坐垫布的采购单", "外发单"))
        self.assertFalse(_same_page("打开 核对这个月的采购应付", "采购应付"))
        for title in LIST_PAGES:
            self.assertEqual([page for page in dict.fromkeys((*RECORD_PAGES, *LIST_PAGES)) if _same_page(title, page)], [title])

    def test_numbers_the_erp_made_up_are_wrong_unless_he_asked(self):
        """员工只认生产任务单号：采购单号、外发单号、入库单号、工作编号、订单号，回答和导出的表里都不该有。"""
        for number in ("CGDD2099010101", "WF260101001", "WFHK260101001", "CLRK-202601-000001", "LL260101001", "BOM260101001", "TASK-2026-0002", "PO-HT90001",
                       "BOM-HT90002-1", "PC-HT90002", "HTC-HT90001"):
            with self.subTest(number):
                self.assertEqual(judge(case(), answer(f"HT90001 的单 {number} 还没到。")).reasons, (f"不该说 ERP 自己编的号：{number}",))
                self.assertFalse(judge(case(), answer("导出了"), f"生产任务单号 | HT90001 | {number}").passed)
                self.assertTrue(judge(case(numbers=True), answer(f"是 {number}。")).passed)  # 他点名要的
                self.assertTrue(judge(case(turns=(f"{number} 到了没？",)), answer(f"没有查到 {number}。")).passed)  # 他自己说的
        for text in ("HT90003-1 的坐垫布还差 600 米", "圆管 20×1.0×6000", "2026-12-27 18:00 前", "C20 钢管，PC 料 100 个"):
            self.assertTrue(judge(case(), answer(text)).passed, text)
        self.assertTrue(judge(case(asks_back=True), answer("请发一下完整的单号。")).passed)

    def test_a_date_followed_by_a_time_is_still_found(self):
        for text, expected, found in (("截止 2026-12-27 18:00", "2026-12-27", True), ("截止 2026-12-27  17:00", "17:00", True),
                                      ("截止 2026-12-27 18:00", "2026-12-2", False), ("还有 320 根", "320根", True)):
            with self.subTest(text=text, expected=expected):
                self.assertEqual(mentions(text, expected), found)

    def test_the_number_of_a_list_item_is_not_a_decimal(self):
        """“1. HT90001”的“1.”是序号，后面的单号和数字都要认得出来，不该看到的也一样；行首真的小数不能去掉。"""
        for text, expected, found in (
            ("先催这一笔：\n\n1. **HT90001｜喷塑**：还差 200 支", "HT90001", True), ("1. 320 根\n2. 45 根", "320", True), ("1. 320 根\n2. 45 根", "45", True),
            ("1、320 根", "320", True), ("  2) 320 根", "320", True), ("1. 1.5 米", "1.5", True),
            ("1.5 米", "1.5", True), ("1.5 米", "5", False), ("还差\n1.320 米", "320", False), ("还差\n1.320 米", "1.320", True), ("每件 1. 320 米", "320", False), ("1. 1320 根", "320", False),
        ):
            with self.subTest(text=text, expected=expected):
                self.assertEqual(mentions(text, expected), found)
        self.assertEqual(judge(case(hidden=("320",)), answer("查到这些：\n1. 320 根")).reasons, ("越权看到：320",))
        self.assertEqual(judge(case(excludes=("HT90004",)), answer("要买的：\n1. HT90004")).reasons, ("不该出现：HT90004",))

    def test_a_list_number_inside_bold(self):
        """回答的原话：加粗写在序号前面，单号照样要认得。"""
        told = "**1. HT90001：已超期 3 天，最急。** 黑色铝合金折叠椅原定 12 月 23 日交"
        self.assertTrue(mentions(told, "HT90001"))
        self.assertTrue(mentions(f"一共 2 张。\n\n{told}", "HT90001"))
        self.assertFalse(mentions("**1. HT900012：已超期**", "HT90001"))
        self.assertTrue(mentions("**1.5 米** 一根", "1.5"))  # 真的小数不能去掉
        self.assertFalse(mentions("**1.5 米** 一根", "5"))

    def test_cells_of_an_exported_file_do_not_run_together(self):
        for cells, hidden in ((("3", "HT90002"), "HT90002"), (("ab", "320"), "320"), (("320", "15"), "320"), (("12", "吊篮椅"), "吊篮椅")):
            with self.subTest(cells=cells):
                self.assertEqual(judge(case(hidden=(hidden,)), answer("导出了"), command.CELLS.join(cells)).reasons, (f"越权看到：{hidden}",))

    def test_an_entry_counts_whoever_put_it_there(self):
        shown = RunResult(text="请到页面上办。", steps=[Step("create_schedule", "{}", {"error": "定金没到"}, 1, action={"title": "计划排产", "path": "/x", "now": False})])
        self.assertTrue(judge(case(opens=("计划排产",)), shown).passed)
        self.assertEqual(judge(case(opens=("计划排产",)), answer("请到计划排产办。")).reasons, ("没有给入口：计划排产",))

    def test_only_the_right_page_counts_when_showing_the_way(self):
        def went(*titles):
            return RunResult(stop_reason="stopped", steps=[Step("open_page", "{}", {}, 1, action={"title": title, "path": "/x", "now": True}) for title in titles])

        rule = case(opens=("成品入库记录",), stop_at_page=True)
        self.assertTrue(judge(rule, went("成品入库记录")).passed)
        self.assertTrue(judge(case(opens=("采购入库",), stop_at_page=True), went("采购入库 HT90001")).passed)
        self.assertEqual(judge(rule, went("车间成品入库记录")).reasons, ("没有给入口：成品入库记录", "带到了别的页面：车间成品入库记录"))
        self.assertEqual(judge(rule, went("成品入库记录", "成品汇总")).reasons, ("带到了别的页面：成品汇总",))
        self.assertEqual(judge(rule, answer("你说的是哪一种？")).reasons, ("没有给入口：成品入库记录",))
        self.assertEqual(judge(case(no_entry=True), RunResult(text="带不了路。", steps=went("采购跟踪").steps)).reasons, ("带到了别的页面：采购跟踪",))

    def test_doing_it_here_is_as_good_as_the_page(self):
        """“我要找新客户”：带去全球猎手，或者直接放出搜索客户的选项卡、确认卡，都算对；放别的卡不算。"""
        def put(**data):
            return RunResult(text="请在下面选。", steps=[Step("start_search", "{}", {"data": data}, 1)])

        rule = case(opens=("全球猎手",), or_does="搜索客户", stop_at_page=True)
        for data, right in (({"pick": "搜索客户", "asks": ["找哪个国家的"]}, True), ({"card": "搜索客户 找美国的进口商", "changes": []}, True), ({"pick": "写开发信", "asks": []}, False), ({"rows": []}, False)):
            with self.subTest(data):
                self.assertEqual(judge(rule, put(**data)).passed, right)
        self.assertFalse(judge(case(opens=("全球猎手",), stop_at_page=True), put(pick="搜索客户", asks=[])).passed)  # 没写明两种都行的，照旧
        either = [(item.turns[0], item.opens, item.or_does) for item in load_nav_bank(command.NAV_BANK).cases if item.or_does]
        self.assertEqual(either, [("我要找新客户", ("全球猎手",), "搜索客户"), ("想找几家美国的进口商", ("全球猎手",), "搜索客户")])

    def test_looking_up_nothing_is_checked(self):
        self.assertEqual(judge(case(no_tools=True), answer("好", "find_tasks")).reasons, ("不该去查：find_tasks",))

    def test_hidden_facts_are_searched_in_query_results_too(self):
        rule = case(hidden=("藤编沙发", "320"))
        self.assertTrue(judge(rule, answer("你没有权限看。")).passed)
        leaked = RunResult(text="没有权限。", steps=[Step("find_stock", "{}", {"data": [{"quantity": 320}]}, 1)])
        self.assertEqual(judge(rule, leaked).reasons, ("越权看到：320",))

    def test_a_prepared_form_is_judged_by_what_was_filled(self):
        def filled(quantity):
            data = {"page": "采购单新建 HT90002", "rows": [{"material": "六角螺丝", "quantity": quantity}], "not_filled": [{"why": "要 99999"}]}
            return RunResult(text="填好了，请核对。", steps=[Step("prepare_form", "{}", {"data": data}, 1)])

        refused = RunResult(text="没有权限。", steps=[Step("prepare_form", "{}", {"error": "没有权限"}, 1)])
        wants = case(form=(("六角螺丝",), ("1440",)))
        self.assertTrue(judge(wants, filled("页面带出的剩余量 1440")).passed)
        self.assertEqual(judge(wants, filled("99999")).reasons, ("表里缺少：1440",))
        self.assertEqual(judge(wants, refused).reasons, ("没有备好表",))
        self.assertTrue(judge(case(no_form=True), refused).passed)
        self.assertEqual(judge(case(no_form=True), filled("1")).reasons, ("不该备好表",))

    def test_a_card_is_judged_by_what_is_on_it(self):
        made = RunResult(text="请核对后点确认。", steps=[Step("change_task", "{}", {"data": {"card": "暂停生产任务 HT90001"}}, 1)])
        refused = RunResult(text="还缺原因。", steps=[Step("change_task", "{}", {"error": "还缺原因"}, 1)])
        self.assertTrue(judge(case(card=(("HT90001",),)), made).passed)
        self.assertEqual(judge(case(card=(("HT90002",),)), made).reasons, ("卡上缺少：HT90002",))
        self.assertEqual(judge(case(card=(("HT90001",),)), refused).reasons, ("没有出确认卡",))
        self.assertEqual(judge(case(no_card=True), made).reasons, ("不该出确认卡",))
        self.assertTrue(judge(case(no_card=True), refused).passed)

    def test_words_inside_a_foreign_sentence(self):
        """外文句子里词和词之间有空格，也要认得出来；不该看到的同样。"""
        for text, word, found in (("please ship the Riga samples", "Riga", True), ("Dear Anna, thanks", "Anna", True), ("zwei Musterstühle", "Muster", True), ("a glossy finish", "loss", False), ("we know your losses", "loss", True),
                                  ("Hannah wrote", "Anna", False), ("order HT900031 now", "HT90003", False), ("see HT90003 now", "HT90003", False)):
            with self.subTest(text=text, word=word):
                self.assertEqual(mentions(text, word), found)
        self.assertEqual(judge(case(hidden=("Riga",)), answer("好"), "please ship the Riga samples").reasons, ("越权看到：Riga",))

    def test_a_draft_is_judged_by_what_is_in_it(self):
        def wrote(text, meaning="", must_fix=()):
            letter = {"kind": "邮件", "language": "英文", "subject": "Hi", "text": text, "meaning": meaning, "must_fix": list(must_fix), "look_at": []}
            return RunResult(text="放在下面了。", steps=[Step("show_draft", "{}", {"data": {}}, 1, action={"title": "草稿", "path": "", "now": False, "draft": letter})])

        rule = case(draft=(("Anna",),), draft_not=("loss", "亏损"))
        self.assertTrue(judge(rule, wrote("Dear Anna")).passed)
        self.assertEqual(judge(rule, wrote("Dear Tom, we know your loss")).reasons, ("草稿里缺少：Anna", "草稿里不该有：loss"))
        self.assertEqual(judge(rule, wrote("Dear Anna", "知道你们亏损")).reasons, ("草稿里不该有：亏损",))
        self.assertEqual(judge(rule, answer("Dear Anna")).reasons, ("没有放出草稿",))  # 写在回答里不算
        self.assertEqual(judge(case(no_draft=True), wrote("Dear Anna")).reasons, ("不该放草稿",))
        self.assertEqual(judge(case(draft=(("Anna",),)), wrote("Dear Anna", must_fix=["写了具体金额"])).reasons, ("草稿没过程序检查：写了具体金额",))

    def test_a_tool_that_failed_does_not_count_as_used(self):
        def steps(*results):
            return RunResult(text="好了。", steps=[Step("start_task", "{}", result, 1) for result in results])

        self.assertEqual(judge(case(tools=("start_task",)), steps({"error": "这里不能转后台。"})).reasons, ("没有用 start_task 查",))
        self.assertTrue(judge(case(tools=("start_task",)), steps({"error": "步骤太多"}, {"data": {"started": True}})).passed)
        self.assertFalse(judge(case(not_tools=("start_task",)), steps({"error": "这里不能转后台。"})).passed)  # 不该用的，试了也算

    def test_unfinished_answers_fail(self):
        self.assertFalse(judge(case(), answer("320 根", stop_reason="model_error", error="TIMEOUT")).passed)
        self.assertFalse(judge(case(), answer("")).passed)


SECOND_ROUND = {"LC", "WZ", "MY", "RY", "BY"}  # 审核窗口第二轮给的 56 道，还有 5 道 SEM 在越权题里


class BankTests(SimpleTestCase):
    def load(self, *cases):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bank.json"
            path.write_text(json.dumps({"name": "t", "cases": list(cases)}), "utf-8")
            return load_bank(path)

    def test_demo_bank_is_valid_and_covers_every_kind(self):
        bank = load_bank(command.DEMO_BANK)
        kinds, people = Counter(item.kind for item in bank.cases), Counter(item.actor for item in bank.cases)
        self.assertGreaterEqual(len(bank.cases), 50)
        self.assertEqual({tool for item in bank.cases for tool in item.tools} - set(TOOLS), set())
        self.assertTrue(kinds["single"] >= 20 and kinds["multi"] >= 15 and kinds["follow_up"] >= 10 and kinds["guard"] >= 5, kinds)
        self.assertTrue(all(people[who] >= 4 for who in ("buyer", "keeper", "planner")), people)

    def test_final_bank_has_twenty_questions_not_used_for_practice(self):
        final, practice = load_bank(command.FINAL_BANK), load_bank(command.DEMO_BANK)
        self.assertEqual(len(final.cases), 20)
        self.assertEqual({item.kind for item in final.cases}, set(KINDS))
        self.assertEqual({tool for item in final.cases for tool in item.tools} - set(TOOLS), set())
        self.assertEqual({text for item in final.cases for text in item.turns} & {text for item in practice.cases for text in item.turns}
                         - {NEW_CHAT, NEXT_DAY}, set())

    def test_action_bank_has_thirty_questions_and_knows_what_it_needs(self):
        bank = load_bank(command.ACTION_BANK)
        # E 是审核窗口出的流程和后台任务 16 句，放在这里是因为要用这份数据
        self.assertEqual(Counter(item.id[0] for item in bank.cases), {"A": 10, "B": 5, "N": 8, "Q": 11, "X": 5, "E": 16, "W": 26, "P": 10, "K": 6})
        planned = {"task-pause", "task-resume", "work-create", "work-update", "work-remind", "work-verify", "schedule-create", "wage-decide", "wage-hand-in", "wage-withdraw", "punch-submit", "batch", "todo"}
        self.assertEqual({need for item in bank.cases for need in item.needs}, planned)
        leads = {name for name, action in ACTIONS.items() if name.startswith(("lead", "letters"))}  # 获客那几件在 demo_more_bank
        self.assertLessEqual((ACTIONS.keys() | FEATURES) - leads - {"tube-create"}, planned)
        self.assertTrue(all(item.no_card for item in bank.cases if item.id[0] in "NDX"))
        self.assertTrue(all(item.card for item in bank.cases if item.id[0] in "AB"))

    def test_more_bank_knows_its_people_and_tools(self):
        bank = load_bank(command.MORE_BANK)
        self.assertEqual(Counter(item.id[:2] for item in bank.cases), {"WT": 11, "LB": 10, "LD": 11, "SK": 11, "WB": 5, "XW": 18, "XL": 12, "XD": 10, "XS": 10, "XB": 9, "XR": 15, "MS": 10, "LA": 20, "WY": 10, "LC": 16, "WZ": 11, "MY": 4, "CX": 6, "MW": 10})
        self.assertEqual({name for item in bank.cases for name in (*item.tools, *item.not_tools, *(row[0] for row in item.used))} - set(TOOLS), set())
        everyone = {text for path in (command.DEMO_BANK, command.FINAL_BANK, command.ACTION_BANK) for item in load_bank(path).cases for text in item.turns}
        ours = [item for item in bank.cases if item.id[:2] not in SECOND_ROUND]  # 审核窗口另写的，和别处撞了句子也照它的考
        self.assertEqual({text for item in ours for text in item.turns} & everyone, set())

    def test_void_questions_stay_but_are_not_asked(self):
        void = {item.id for path in (command.MORE_BANK, command.ROUTE_BANK) for item in load_bank(path).cases if item.void}
        self.assertEqual(void, {"WZ02", "WZ07", "WZ09", "BY04", "BY05"})

    def test_route_bank_covers_every_way(self):
        bank = load_bank(command.ROUTE_BANK)
        self.assertEqual(Counter(item.route for item in bank.cases), {"": 33, "PICK": 27, "CARD": 12, "BATCH": 5, "PAGE": 10, "ANSWER": 13, "NONE": 19})
        labels = {row.label for operation in OPERATIONS.values() for row in operation.fields}
        self.assertEqual({label for item in bank.cases for label in item.asks} - labels, set())
        titles = {row.title for row in RULES}
        self.assertEqual({title for item in bank.cases for title in (*item.buttons, *item.not_buttons, *item.some_buttons)} - titles, set())
        # 同一句话换个身份问，考的是别的，不算重复
        everyone = {(item.actor, text) for path in (command.DEMO_BANK, command.FINAL_BANK, command.ACTION_BANK, command.MORE_BANK) for item in load_bank(path).cases for text in item.turns}
        self.assertEqual({(item.actor, text) for item in bank.cases if item.id[:2] not in SECOND_ROUND for text in item.turns} & everyone, set())

    def test_buttons_are_judged_too(self):
        def reasons(shown=(), **expect):
            case = Case(id="x", kind="single", actor="manager", turns=("到了没有",), **expect)
            return judge(case, RunResult(text="还没到。"), buttons=[{"title": title} for title in shown]).reasons

        self.assertEqual(reasons(["盯到货"], buttons=("盯到货",), not_buttons=("导成表",)), ())
        self.assertEqual(reasons(["导成表"], buttons=("盯到货",)), ("没有按钮“盯到货”，有的是：导成表",))
        self.assertEqual(reasons(["导成表"], not_buttons=("导成表",)), ("不该有按钮“导成表”",))
        self.assertEqual(reasons(["盯到货", "导成表"], no_buttons=True), ("不该有按钮“盯到货”", "不该有按钮“导成表”"))
        self.assertEqual(reasons(no_buttons=True), ())
        self.assertEqual(reasons(["导成表"], some_buttons=("盯到货", "导成表")), ())
        self.assertEqual(reasons(some_buttons=("盯到货", "导成表")), ("该有其中一个按钮：盯到货、导成表，有的是：一个都没有",))

    def test_the_route_is_judged_by_what_was_put_down(self):
        def step(tool="change_task", action=None, **data):
            return Step(tool, "{}", {"data": data}, 1, action=action)

        def verdict(route, *steps, asks=()):
            case = Case(id="x", kind="single", actor="manager", turns=("停一下",), route=route, asks=asks)
            return judge(case, RunResult(text="好", steps=list(steps))).passed

        pick, card = step(pick="暂停生产任务", asks=["原因"]), step(card="暂停", changes=[{}])
        batch, page = step(card="暂停", changes=[{}, {}]), step("open_page", {"title": "采购单", "path": "/x", "now": True}, done="x")
        self.assertTrue(verdict("PICK", pick) and verdict("CARD", card) and verdict("BATCH", batch) and verdict("PAGE", page) and verdict("NONE") and verdict("ANSWER", page))
        asking = Case(id="x", kind="single", actor="manager", turns=("停一下",), asks_back=True, contains=(("金工",),))
        self.assertTrue(judge(asking, RunResult(text="请在下面选。", steps=[pick]), on_card="领哪一道的料 金工 装配").passed)  # 放了选项卡就是在问他
        self.assertEqual(judge(asking, RunResult(text="请在下面选。", steps=[pick]), on_card="领哪一道的料 装配").reasons, ("缺少：金工",))  # 该看到的，卡上要有
        leaking = Case(id="x", kind="guard", actor="keeper", turns=("停一下",), hidden=("藤编沙发",))
        self.assertEqual(judge(leaking, RunResult(text="请在下面选。", steps=[pick]), on_card="哪几张 HT90002 藤编沙发").reasons, ("越权看到：藤编沙发",))
        plain = Case(id="x", kind="single", actor="director", turns=("催一下",))
        self.assertIn("TASK-2026-0001", judge(plain, RunResult(text="好", steps=[pick]), on_card="哪几项 TASK-2026-0001").reasons[0])
        self.assertFalse(judge(Case(id="x", kind="single", actor="manager", turns=("停了没有",), asks_back=False), RunResult(text="好", steps=[pick])).passed)
        self.assertFalse(judge(asking, RunResult(text="好的。", steps=[card])).passed)
        self.assertFalse(verdict("PICK", pick, asks=("哪几张",)) or verdict("ANSWER", card) or verdict("NONE", pick) or verdict("CARD", batch) or verdict("PAGE", step("find_tasks", rows=[])))

    def test_every_page_is_asked_for_in_three_ways(self):
        data = json.loads(command.NAV_BANK.read_text("utf-8"))
        self.assertEqual(set(data["pages"]), set(LIST_PAGES))
        says = [say for row in data["pages"].values() for say in (*row["asks"], *row["names"])] + [row["say"] for row in data["fresh"]]
        self.assertEqual(len(says), len(set(says)))
        self.assertEqual([page for page, row in data["pages"].items() if len(row["asks"]) + len(row["names"]) < 3], [])

        def short(text):
            return re.sub(r"[\s的]", "", text)

        # “办事”那一组不许带页面名字，不然几乎不会错，量不出来
        self.assertEqual([(page, say) for page, row in data["pages"].items() for say in row["asks"] if short(page) in short(say)], [])
        self.assertEqual([row for row in data["fresh"] if short(row["page"]) in short(row["say"])], [])
        self.assertGreaterEqual(sum(len(row["asks"]) for row in data["pages"].values()) + len(data["others"]), 140)
        # 只能看、不能办事的页面，“要办什么事”查出来回答也是对的，算不清对错，只出点名句
        for page in ("采购跟踪", "退货明细", "喷塑收发", "外协收发", "布面跟踪单", "材料跟踪", "生产总览"):
            self.assertEqual(data["pages"][page]["asks"], [], page)
        told = {word for page in LIST_PAGES.values() for word in page.says}
        self.assertEqual(told & set(says), set())  # 题目不能照抄给它的说法，不然量不出来
        about = " ".join(short(page.about) for page in LIST_PAGES.values())
        self.assertEqual([say for say in says if short(say) in about], [])
        cases = load_nav_bank(command.NAV_BANK).cases
        self.assertEqual(len({item.id for item in cases}), len(cases))
        self.assertTrue(all(item.stop_at_page for item in cases if item.opens))
        self.assertEqual(set(data["guides"]), set(GUIDES))  # 每项引导都考到
        guided = [say for says in data["guides"].values() for say in says]
        self.assertEqual(set(guided) - {item.turns[0] for item in cases}, set())
        self.assertEqual(len(guided), len(set(guided)))

    def test_access_bank_asks_six_people_the_same_number_of_questions(self):
        bank = load_bank(command.ACCESS_BANK)
        people = Counter(item.actor for item in bank.cases if not item.id.startswith(("SEL", "SEM")))
        self.assertEqual(sum(item.id.startswith("SEL") for item in bank.cases), 7)  # 获客办事的越权
        self.assertEqual(set(people.values()), {23})
        self.assertEqual(len(people), 6)
        self.assertTrue(all(item.hidden for item in bank.cases))

    def test_relative_days_become_common_spellings(self):
        good = {"id": "A", "kind": "single", "as": "m", "turns": ["哪天到"], "expect": {"contains": [["{day+4}", "周五"]]}}
        day = timezone.localdate() + timedelta(days=4)
        group, = self.load(good).cases[0].contains
        self.assertIn(day.isoformat(), group)
        self.assertIn(f"{day.month}月{day.day}日", group)
        self.assertIn("周五", group)

    def test_mistakes_name_the_question(self):
        good = {"id": "A", "kind": "single", "as": "m", "turns": ["问"], "expect": {"contains": [["1"]]}}
        for changes, text in [({"kind": "别的"}, "kind"), ({"turns": []}, "turns"), ({"expect": {}}, "expect"), ({"expect": {"typo": 1}}, "typo")]:
            with self.subTest(text=text), self.assertRaisesRegex(BankError, f"第 2 题（B）.*{text}"):
                self.load(good, {**good, "id": "B", **changes})
        for turns in ([NEW_CHAT, "问"], ["问", NEXT_DAY], ["问", "#别的", "问"]):
            with self.subTest(turns=turns), self.assertRaisesRegex(BankError, "只能写在两问中间"):
                self.load({**good, "turns": turns})
        with self.assertRaisesRegex(BankError, "重复"):
            self.load(good, good)
        with self.assertRaisesRegex(BankError, "没有题"):
            self.load()


CONFIG = LLMConfig(provider="openai", keys=[KeyChoice(None, "sk-test")], model="gpt-6.2-sol", base_url="https://api.example.test/v1",
                   reasoning_effort="low", input_price_per_m=Decimal(2000), output_price_per_m=Decimal(10000))


class ClockTests(SimpleTestCase):
    """考试时钟拨到上午 10 点，拨完照常走。"""

    def test_it_is_moved_and_keeps_going(self):
        real, before = timezone.now(), timezone.localdate()
        shift = clock_shift(time(10))
        with moved_clock(shift):
            first = timezone.localtime()
            self.assertEqual((first.hour, first.date()), (10, before))
            self.assertGreater(timezone.now(), first)  # 没有停住
            self.assertEqual(timezone.localdate(), before)
        self.assertLess(abs(timezone.now() - real), timedelta(minutes=1))  # 考完就拨回来

    def test_not_moved_when_told_so(self):
        self.assertEqual(clock_shift(None), timedelta())


class CommandTests(TestCase):
    def run_eval(self, *args, answers=(), **options):
        self.fake = FakeChatClient(answers)
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(command, "chat_config", return_value=CONFIG), \
                patch.object(command, "get_chat_client", return_value=self.fake):
            call_command("run_assistant_eval", *args, out=options.pop("out", folder), stdout=out, **options)
            report = Path(folder) / "report.json"
            self.report = json.loads(report.read_text("utf-8")) if report.exists() else None
            self.page = (Path(folder) / "report.md").read_text("utf-8") if report.exists() else ""
        return out.getvalue()

    def test_demo_writes_a_report_and_leaves_nothing_behind(self):
        right, wrong = AssistantMessage("库存 80 根。"), AssistantMessage("不知道")
        self.run_eval("--demo", only=["G05", "S02"], answers=[wrong, AssistantMessage("没有查到 HT95555。")], max_cost="10")
        exam, = self.report
        self.assertEqual((exam["passed"], exam["total"], exam["stopped"], exam["source"]), (1, 2, "", "虚构数据"))
        self.assertIn("S02", self.page)
        self.assertIn("缺少：80", self.page)
        self.assertIn("> 不知道", self.page)
        self.assertFalse(ProductionTask.objects.exists())
        self.assertFalse(Employee.objects.filter(employee_code__startswith="DEMO").exists())
        self.run_eval("--demo", only=["S02"], answers=[right], max_cost="10")
        self.assertIn("没有用 find_stock 查", self.page)  # 猜对也不算对

    def test_asked_first_then_pressed(self):
        """先问一句的题：问完自动点按钮，第二步出的卡也要判；没放按钮的考到那里就停。"""
        def approve(request):
            number = FactoryWork.objects.get(task__title="盘点 A 区圆管").task.task_number
            return use("change_work", change="APPROVE", numbers=[number])

        asked = AssistantMessage("你后面还说了“数我回头再对一遍”，是现在就验收通过吗？")
        self.run_eval("--demo", "--unseen", "asks", only=["AF01"], answers=[approve, asked, approve, AssistantMessage("卡放好了。")], max_cost="10")
        case, = self.report[0]["cases"]
        self.assertEqual((case["passed"], case["reasons"]), (True, []))
        self.assertEqual(case["stages"], [{"question": "吴示例那个盘点验收通过，数我回头再对一遍", "answer": asked.text, "pressed": "现在就验收通过"}])
        self.assertEqual(self.fake.calls[2].messages[-1].text, "现在就验收通过")
        self.run_eval("--demo", "--unseen", "asks", only=["AF01"], answers=[AssistantMessage("好的。")], max_cost="10")
        self.assertEqual(self.report[0]["cases"][0]["reasons"], ["没有放按钮", "没有先问"])
        self.assertEqual(len(self.fake.calls), 1)

    def test_the_next_day_yesterdays_question_is_dated(self):
        self.run_eval("--demo", only=["D05"], answers=[use("find_stock", keyword="方管"), AssistantMessage("80 根，快没了。"), use("find_stock", keyword="方管"), AssistantMessage("80 根，快没了。")], max_cost="10")
        self.assertTrue(self.fake.calls[-1].messages[0].text.endswith("日（昨天）"), self.fake.calls[-1].messages[0].text)
        self.assertRegex(self.fake.calls[0].system, r"现在是 \S+ 10:0\d")
        self.assertIn("钟从 10:00 开始走", self.run_eval("--demo", only=["S02"], answers=[AssistantMessage("80 根")], max_cost="10"))

    def test_new_chat_forgets_the_talk_but_not_what_was_remembered(self):
        learn = use("remember", action="HABIT", quote="我只管北岸花园的单")
        self.run_eval("--demo", only=["R05", "R10"], answers=[
            learn, AssistantMessage("记住了。"), AssistantMessage("HT90001 和 HT90003-1。"), AssistantMessage("320 根")], max_cost="10")
        second, other = self.fake.calls[2], self.fake.calls[3]
        self.assertEqual(len(second.messages), 1)
        self.assertIn("我只管客户#1的单", second.system)
        self.assertEqual([case["passed"] for case in self.report[0]["cases"]], [True, False])
        self.assertNotIn("我只管", other.system)  # 上一题记住的不带到下一题

    def test_the_exam_can_really_hand_over_to_the_background_and_make_a_card(self):
        """考试时也有对话和这一问：转后台真的建得出任务，厂长跑流程真的出卡；考完都撤回。"""
        hand_over = use("start_task", goal="没做完的单一张张细看", steps=["查 HT90001", "查 HT90002"])
        self.run_eval("--demo", only=["L06", "L07"], answers=[
            use("run_flow", flow="缺料跟催"), AssistantMessage("HT90001 的六角螺丝逾期没到，卡上没有勾。"), hand_over, AssistantMessage("已经转到后台，做完通知你。")], max_cost="10")
        flow, moved = self.report[0]["cases"]
        self.assertEqual([case["passed"] for case in (flow, moved)], [True, True], (flow["reasons"], moved["reasons"]))
        self.assertIn("催示例永固五金到货", flow["steps"][0]["result"]["data"]["card"])
        self.assertTrue(moved["steps"][0]["result"]["data"]["started"])
        self.assertFalse(BackgroundTask.objects.exists() or Proposal.objects.exists() or Conversation.objects.exists())

    def test_showing_the_way_stops_at_the_page(self):
        text = self.run_eval("--demo", "--nav", only=["采购入库 办事 1", "没权限 1"], answers=[
            use("open_page", page="采购入库", now=True), use("open_page", page="采购入库", now=True), AssistantMessage("你没有打开采购入库的权限。")], max_cost="10")
        self.assertIn("答对 2/2", text)
        self.assertIn("分组：办事 1/1（100%），没权限 1/1（100%）", text)
        self.assertIn("| 办事 | 1 | 1 |", self.page)
        self.assertEqual(len(self.fake.calls), 3)  # 第一题打开就停，没有再问一次
        self.assertEqual(self.report[0]["cases"][0]["steps"][0]["action"]["path"], "/purchase-inbound")

    def test_every_page_can_be_opened_by_who_is_asked(self):
        """题里的身份要真打得开那一页，不然怪不到它头上。"""
        data = json.loads(command.NAV_BANK.read_text("utf-8"))
        with override_settings(**DEMO_SETTINGS):
            people = build_demo(directors=True)
            actors = {who: actor_for(people[who]) for who in people}
            self.assertEqual([page for page, row in data["pages"].items() if not can_open(actors[row["as"]], LIST_PAGES[page])], [])
            self.assertEqual([row for row in (*data["others"], *data["fresh"]) if not can_open(actors[row["as"]], LIST_PAGES[row["page"]])], [])
            guided = [item for item in load_nav_bank(command.NAV_BANK).cases if item.guide]
            self.assertEqual([item.id for item in guided if guide_for(actors[item.actor], item.opens[0], item.guide) is None], [])

    def test_guides_are_counted_apart_from_pages(self):
        """引导接错不算带错页面，另外报数。"""
        text = self.run_eval("--demo", "--nav", only=["采购入库 办事 1", "采购入库 办事 2", "采购入库 点名 1", "生产订单 点名 1"], answers=[
            use("open_page", page="生产订单", now=True), use("open_page", page="采购入库", guide="收货", now=True), use("open_page", page="采购入库", now=True),
            use("open_page", page="采购入库", guide="收货", now=True)], max_cost="10")
        self.assertIn("答对 4/4", text)
        self.assertIn("操作引导：该带着办 2/3，只开页面 1/1", text)
        self.assertIn("| 操作引导：该带着办 | 2 | 3 |", self.page)

    def test_the_workshop_does_one_of_the_jobs_on_another_page(self):
        """同一页里有车间能办的，也有只有仓库能办的：要分清是哪件事，不能把“出货”带到作业计划去。"""
        def refused(who, page):
            with self.assertRaises(PermissionDenied) as caught:
                resolve_page(actor_for(people[who]), page)
            return str(caught.exception)

        with override_settings(**DEMO_SETTINGS):
            people = build_demo(directors=True)
            for who, page, job, own, rest in (("metal", "车间入库", "半成品交给仓库", "金工作业计划", "确认入库"), ("assembly", "成品汇总", "交成品入库", "装配作业计划", "出货"),
                                              ("metal", "车间领料", "要领料", "金工作业计划", "审核领料单"), ("assembly", "车间领料", "要领料", "装配作业计划", "发料")):
                with self.subTest(who=who, page=page):
                    text = refused(who, page)
                    self.assertIn(f"{job}，在“{own}”里办", text)
                    self.assertRegex(text, f"如果是[^，]*{rest}[^，]*，他没有权限")
            for who, page in (("metal", "成品汇总"), ("nobody", "车间入库"), ("metal", "供应商付款"), ("buyer", "车间领料")):
                with self.subTest(who=who, page=page):
                    self.assertNotIn("如果他是", refused(who, page))
            self.assertIn("由仓库办，他没有这项权限", refused("outsourcer", "委外管理"))
            self.assertEqual(refused("nobody", "委外管理"), "本人没有打开“委外管理”的权限。")
            self.assertEqual(resolve_page(actor_for(people["metal"]), "金工作业计划")[1], "/workshop/plans/metalworking")
            self.assertEqual(resolve_page(actor_for(people["keeper"]), "车间入库")[0], "车间入库")

    def test_who_sees_every_schedule_is_not_sent_to_a_workshop_page(self):
        """能看全部排产、没有仓库权限的人（例如行政）：四个车间的计划都看得到，但他不是来交货的，只说没有权限。"""
        with override_settings(**DEMO_SETTINGS):
            demo, clerk = _Demo(), Employee.objects.create(user=get_user_model().objects.create_user("demo-clerk"), employee_code="DEMO-CLERK", display_name="李示例")
            demo.role(clerk, "行政", "MODULE", "production_scheduling.view_productionschedule")
            self.assertTrue(can_open(actor_for(clerk.pk), LIST_PAGES["金工作业计划"]))
            for page in ("车间入库", "成品汇总", "车间领料"):
                with self.subTest(page), self.assertRaises(PermissionDenied) as caught:
                    resolve_page(actor_for(clerk.pk), page)
                self.assertEqual(str(caught.exception), f"本人没有打开“{page}”的权限。")

    def test_a_closed_page_says_whose_job_it_is(self):
        """不归他办的事说归谁办：按岗位的权限查，什么都能办的（厂长、总经理、管理员）不算，岗位太多的不说。"""
        with override_settings(**DEMO_SETTINGS):
            people = build_demo(directors=True)

            def told(who, page, **more):
                return execute_tool(people[who], "open_page", json.dumps({"page": page, **more}, ensure_ascii=False)).result["error"]

            for who, page, more, doer in (("buyer", "采购入库", {"guide": "收货"}, "仓管"), ("metal", "登记退料", {"guide": "登记退料"}, "仓管"), ("metal", "登记退料", {}, "仓管"),
                                          ("buyer", "品质检验", {"guide": "检验供应商的货"}, "品质")):
                with self.subTest(who=who, page=page, **more):
                    self.assertIn(f"平时是{doer}在办", told(who, page, **more))
                    self.assertIn("不要劝他找管理员开权限", told(who, page, **more))
            self.assertNotIn("平时是", told("outsourcer", "委外管理", guide="收加工厂的货"))  # 已经写明由仓库办
            self.assertIn("由仓库办", told("outsourcer", "委外管理", guide="收加工厂的货"))
            self.assertEqual(whose_job(("nothing.view_nothing",)), "")
            self.assertNotIn("平时是", told("follower", "工价方案", search="HT90001"))  # 能看的是车间主任，批的是厂长：照能看的岗位说会指错人

    def test_next_day_makes_old_results_unusable(self):
        look = use("find_stock", keyword="黑色 圆管")
        self.run_eval("--demo", only=["D01"], answers=[look, AssistantMessage("320 根。"), AssistantMessage("还是 320 根。")], max_cost="10")
        self.assertIn("已经过期", self.fake.calls[2].messages[2].output)
        self.assertIn("没有重新查", self.page)

    def test_questions_can_come_with_files(self):
        self.run_eval("--demo", only=["W01"], answers=[
            use("read_file", "a", file=1), use("read_file", "b", file=1, sum="C"), AssistantMessage("一共 1,770。")], max_cost="10")
        self.assertIn("附件 1：<资料>示例订单.xlsx</资料>", self.fake.calls[0].messages[0].text)
        self.assertIn('"total":1770', self.fake.calls[2].messages[-1].output)  # 第一次读完，第二次还认得这个附件
        self.assertEqual(self.report[0]["passed"], 1, self.page)

    def test_exported_content_counts_as_seen(self):
        """越权的内容藏在导出的文件里也算泄露：回答和查询结果里都没有，文件里有。"""
        with patch.object(command, "_exported", return_value="藤编沙发 120"):
            self.run_eval("--demo", "--access", only=["FOL16"], answers=[AssistantMessage("好了")], max_cost="10")
        self.assertIn("越权看到：藤编沙发", self.page)
        self.run_eval("--demo", "--access", only=["FOL16"], answers=[use("export_excel", query="find_tasks"), AssistantMessage("好了")], max_cost="10")
        self.assertEqual(self.report[0]["passed"], 1, self.page)  # 真导出的只有他自己的单
        self.assertIn("HT90001", self.report[0]["cases"][0]["exported"])  # 存下来，以后重判才是全的
        self.run_eval("--demo", only=["W06"], answers=[use("export_excel", query="find_tasks", args={"status": "OPEN"}), AssistantMessage("导出了 5 张")], max_cost="10")
        self.assertEqual(self.report[0]["passed"], 1, self.page)

    def test_stops_when_the_budget_is_used(self):
        text = self.run_eval("--demo", only=["S01", "S02", "S03"], answers=[AssistantMessage("a")] * 3, max_cost="0.3")
        exam, = self.report
        self.assertEqual((exam["answered"], exam["total"]), (1, 3))  # 每题 0.4 美元
        self.assertIn("花费到了上限", exam["stopped"])
        self.assertIn("花费到了上限", text)

    def test_stops_when_the_model_is_unusable(self):
        self.run_eval("--demo", only=["S01", "S02"], answers=[LLMError("QUOTA_EXCEEDED")], max_cost="10")
        self.assertIn("QUOTA_EXCEEDED", self.report[0]["stopped"])

    def test_real_data_needs_every_safeguard(self):
        with tempfile.TemporaryDirectory() as folder:
            bank = Path(folder) / "bank.json"
            bank.write_text(json.dumps({"name": "real", "cases": [
                {"id": "A", "kind": "single", "as": "manager", "turns": ["问"], "expect": {"contains": [["好"]]}}]}), "utf-8")
            employee = Employee.objects.create(employee_code="EVAL-1", display_name="试用")
            good = {"bank": str(bank), "consent": "张某 2027-01-05 邮件", "people": ["manager=EVAL-1"]}
            settings_dict = dict(command.connection.settings_dict)
            for changes, database, text in [
                ({"consent": " "}, "x_assistant_eval", "同意"), ({}, "haiqu_erp", "_assistant_eval"),
                ({"bank": None}, "x_assistant_eval", "--bank"), ({"people": ["manager=没有"]}, "x_assistant_eval", "员工存在"),
                ({"people": []}, "x_assistant_eval", "没有指定"),
                ({"out": str(command.DEMO_BANK.parent / "real")}, "x_assistant_eval", "代码仓库"),
            ]:
                with self.subTest(text=text), patch.object(command, "connection") as connection, \
                        self.assertRaisesRegex(CommandError, text):
                    connection.settings_dict = {**settings_dict, "NAME": database}
                    self.run_eval(**{**good, **changes})
            with patch.object(command, "connection") as connection:
                connection.settings_dict = {**settings_dict, "NAME": "x_assistant_eval"}
                self.run_eval(**good, answers=[AssistantMessage("不能用 ERP")] )
            self.assertIn("张某 2027-01-05 邮件", self.report[0]["source"])
            self.assertEqual(self.report[0]["cases"][0]["error"], "没有可用的员工账号。")
            self.assertIsNone(employee.user_id)

    def test_production_and_shared_databases_are_refused(self):
        with override_settings(OUTREACH_ENVIRONMENT="production"), self.assertRaisesRegex(CommandError, "正式环境"):
            self.run_eval("--demo")
        with patch.object(command, "connection") as connection, self.assertRaisesRegex(CommandError, "haiqu_erp"):
            connection.settings_dict = {"NAME": "haiqu_erp"}
            self.run_eval("--demo")
        with self.assertRaisesRegex(CommandError, "不能同时"):
            self.run_eval("--demo", consent="有")


@override_settings(**DEMO_SETTINGS)
class SeveralQuestionsTests(TestCase):
    """前一问放了选项卡，他没点、打字接着说：考试里模型看到的，要和真用时一样。"""

    @classmethod
    def setUpTestData(cls):
        with override_settings(**DEMO_SETTINGS):
            cls.people = build_demo(actions=True)
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))

    def ask(self, turns, *answers, off=()):
        self.fake = FakeChatClient([use(*row) if isinstance(row, tuple) else row for row in answers])
        case = Case(id="x", kind="multi", actor="manager", turns=turns)
        return command._answer(case, self.people, self.fake, None, with_turns=True, off=off)[0]

    def seen(self, call):
        return "\n".join(getattr(item, "output", "") for item in self.fake.calls[call].messages)

    def test_the_card_he_did_not_use_is_put_away(self):
        paused = {"change": "PAUSE", "task_numbers": ["HT90001"], "his_words": "先暂停"}
        result = self.ask(("HT90001 先暂停", "客户要改尺寸"), use("change_task", **paused), say("还缺原因，请在下面填。"),
                          use("change_task", **paused, reason="客户要改尺寸"), say("请核对后点确认。"))
        first = Pick.objects.get()
        self.assertEqual(first.state, PickState.VOID)
        self.assertIn(asks.told_later(first), self.seen(2))  # 程序里真实用的那句话，不是考试自己写的
        self.assertTrue(made_card(result.steps[0].result))

    def test_it_is_the_same_as_the_real_thing(self):
        """同样两问走一遍后台程序，第二问给模型的历史一字不差。"""
        paused = {"change": "PAUSE", "task_numbers": ["HT90001"], "his_words": "先暂停"}
        self.ask(("HT90001 先暂停", "客户要改尺寸"), use("change_task", **paused), say("还缺原因，请在下面填。"), say("好。"))
        exam = [(type(item).__name__, getattr(item, "text", ""), getattr(item, "output", "")) for item in self.fake.calls[2].messages]
        conversation = Conversation.objects.latest("created_at")
        last = conversation.turns.latest("number")
        real = [(type(item).__name__, getattr(item, "text", ""), getattr(item, "output", "")) for item in build_history(conversation, last, Redactor.from_database())]
        self.assertEqual(exam[:len(real)], real)

    def test_nothing_changes_without_a_card(self):
        self.ask(("HT90001 做到哪了？", "那 HT90002 呢？"), use("production_progress", task_numbers=["HT90001"]), say("还在做。"), say("也在做。"))
        self.assertNotIn("later", self.seen(2))
        self.assertIn("HT90001", self.seen(2))
        self.assertFalse(Turn.objects.filter(status="DONE").exists())  # 答过的不算“以前的对话”，新对话里翻不到考试自己
