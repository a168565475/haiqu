"""考试用的虚构客户、资料库和假搜索：题目要的答案真的查得到，不该看到的真的查不到。"""
import json
import tempfile
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.ai_gateway.llm.chat import AssistantMessage, FakeChatClient
from apps.assistant.evaluation.bank import load_bank
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.evaluation.demo_sales import DemoWeb, build_sales, write_library
from apps.assistant.management.commands import run_assistant_eval as command
from apps.assistant.models import AssistantSettings, default_disabled_tools
from apps.assistant.tools import execute_tool


class DemoSalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(**DEMO_SETTINGS):
            cls.people = build_sales(build_demo())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(**DEMO_SETTINGS, **write_library(folder.name))
        settings.enable()
        self.addCleanup(settings.disable)

    def look(self, who, name, earlier=(), **args):
        return json.dumps(execute_tool(self.people[who], name, json.dumps(args, ensure_ascii=False), earlier=earlier).result, ensure_ascii=False)

    def test_new_tools_are_open_in_the_exam_even_when_the_site_has_them_off(self):
        AssistantSettings.objects.update_or_create(defaults={"disabled_tools": default_disabled_tools()})
        cases = {case.id: case for case in load_bank(command.MORE_BANK).cases}
        for number, tools in (("WT01", {"watch", "schedule"}), ("LB01", {"search_library", "find_leads", "lead_detail", "lead_mails", "use_skill", "read_method", "show_draft", "search_web"})):
            asked = FakeChatClient([AssistantMessage("好")])
            command._answer(cases[number], self.people, asked, lambda *args: 0, with_turns=True)
            self.assertLessEqual(tools, {tool.name for tool in asked.calls[0].tools})

    def test_the_library_answers(self):
        for words, answer in ((["MOQ", "起订量"], "300 件"), (["交期", "大货"], "45 天"), (["订金", "付款"], "30%"), (["样品费"], "没有审核"), (["GS", "认证"], "没有做过"), (["请假"], "厂长批"), (["来厂", "接待"], "登记")):
            with self.subTest(words):
                self.assertIn(answer, self.look("sales", "search_library", words=words))
        everything = "".join(self.look("sales", "search_library", words=[word]) for word in ("目标", "付款", "价", "折叠椅"))
        for hidden in ("8,800", "50% 订金", "11.80"):
            self.assertNotIn(hidden, everything)
        self.assertIn("没有查看", self.look("planner", "search_library", words=["MOQ"]))

    def test_leads_and_mails_by_owner(self):
        self.assertIn("Nordic Patio AB", self.look("sales", "find_leads", keyword="Anna"))  # 只记得联系人的名字也找得到
        mine = self.look("sales", "lead_mails", company="Nordic Patio AB")
        self.assertIn("500 grey", mine)
        for hidden in ("Riga", "555 0101", "anna@"):
            self.assertNotIn(hidden, mine)
        self.assertIn("没有查到", self.look("sales", "lead_detail", company="Baltic Garden"))
        theirs = self.look("sales2", "lead_mails", company="Baltic Garden")
        self.assertIn("800 folding beds", theirs)
        self.assertNotIn("21.50", theirs)
        self.assertEqual(self.look("sales", "lead_mails", company="Casa Verde").count("我们发的开发信"), 3)
        self.assertIn("曹示例", self.look("manager", "find_leads", keyword="Baltic"))

    def test_the_web_is_fixed(self):
        with patch("apps.assistant.web_search.get_llm_client", DemoWeb), patch("apps.assistant.web_search.estimate_cost", return_value=0), \
                patch("apps.outreach.search._ai_ready", return_value=(True, "")):
            def web(question, skill="intelligence"):
                return self.look("sales", "search_web", earlier=[("use_skill", {"skill": skill})], question=question)

            self.assertIn("Lato Import", web("Polish importers of folding beds in Poland"))
            self.assertIn("马尔默", web("Nordic Patio AB news", "research"))
            self.assertIn("没有查到采购负责人", web("Gartenhaus Krüger GmbH buyer name", "contacts"))
            self.assertIn("没有查到", web("something else entirely"))
