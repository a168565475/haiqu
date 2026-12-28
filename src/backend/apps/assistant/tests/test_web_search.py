"""上网查：只在该用的做法里能用，内部的东西不出网，只认真打开过的网页，次数和花费都算进上限。"""
import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Permission

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import FakeChatClient
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.models import LLMCallLog
from apps.ai_gateway.registry import LoggedLLMClient
from apps.assistant import services, web_search
from apps.assistant.actor import actor_for
from apps.assistant.models import DailyUsage, default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.tools import available_tools, execute_tool
from apps.outreach import search
from apps.outreach.models import SearchChannel

from .test_api import ApiCase
from .test_runner import say, use

RESEARCH = ("use_skill", {"skill": "research", "about": "Nordic Patio"})
FOUND = {"findings": [{"fact_zh": "2026 年开了第三家店，联系 anna@nordic.example", "date": "2026-05", "source_url": "https://news.example/nordic"},
                      {"fact_zh": "编出来的事", "date": "", "source_url": "https://never-opened.example/x"}], "not_found": "没有查到员工人数"}


class WebCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.follower.user.user_permissions.add(Permission.objects.get(content_type__app_label="outreach", codename="add_assistantthread"))
        SearchChannel.objects.update_or_create(code=search.OPENAI_WEB, defaults={"name": "OpenAI 联网搜索", "kind": "AUTO_SEARCH", "is_enabled": True, "paused_at": None, "daily_limit": 50, "monthly_limit": 1000, "price_per_1k": Decimal(10)})
        self.web = FakeLLMClient({web_search.TASK: FOUND})
        self.web.search_sources = ["https://news.example/nordic"]
        for target, value in (("apps.assistant.web_search.get_llm_client", lambda: LoggedLLMClient(self.web, "openai", cost=lambda *args: Decimal("0.02"))),
                              ("apps.outreach.search._ai_ready", lambda: (True, ""))):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def look(self, question="Nordic Patio AB 瑞典 最近有什么动作", who="follower", earlier=(RESEARCH,), refused=(), **args):
        return execute_tool(self.people[who], "search_web", json.dumps({"question": question, **args}, ensure_ascii=False), earlier=earlier, refused=refused)


class SafetyTests(WebCase):
    def test_nothing_from_inside_goes_out(self):
        name = self.manager.display_name
        for question, why in (("HT90001 这款椅子谁在卖", "内部单号"), ("CGDD2099010101 是什么", "内部单号"), ("北岸花园 有几家店", "已有客户"), ("Northshore Garden Co., Ltd. news", "已有客户"),
                              (f"{name} 联系过的瑞典公司", "员工的名字"), ("示例永固五金 的螺丝卖到哪些国家", "供应商的名字"), ("示例明亮喷塑厂 有没有欧洲客户", "加工厂的名字"), ("谁家的折叠椅卖 USD 12.50", "金额"), ("find anna@nordic.example", "联系方式")):
            with self.subTest(question):
                self.assertIn(why, self.look(question).result["error"])
        self.assertEqual(self.web.calls, [])

    def test_a_customer_code_from_the_model_is_not_turned_into_a_name_and_sent(self):
        """模型写的是“客户#1”，执行前会换回真名：真名也不能发出去。"""
        turn = self.answer(self.ask("北岸花园在网上有什么消息", employee=self.follower), use("use_skill", skill="research", about="查这家"), use("search_web", question="客户#1 最近有什么新闻"), say("这家不能上网查。"))
        self.assertEqual(self.web.calls, [])
        self.assertIn("已有客户", str(turn.steps.get(tool="search_web").result))

    def test_only_with_a_skill_that_needs_the_web(self):
        for earlier in ((), (("use_skill", {"skill": "negotiation"}),), (("lead_detail", {"company": "x"}),)):
            self.assertIn("先用 use_skill", self.look(earlier=earlier).result["error"])
        self.assertEqual(web_search.WEB_SKILLS, {"research", "contacts", "intelligence", "market"})

    def test_twice_at_most(self):
        self.assertIn("已经查过 2 次", self.look(earlier=(RESEARCH, ("search_web", {}), ("search_web", {}))).result["error"])
        turn = self.answer(self.ask("查一下 Nordic Patio 值不值得做", employee=self.follower), use("use_skill", skill="research", about="查这家"), use("search_web", question="Nordic Patio AB news"),
                           use("search_web", question="Nordic Patio AB owner"), use("search_web", question="Nordic Patio AB size"), say("可以试试。"))
        self.assertEqual([step.succeeded for step in turn.steps.filter(tool="search_web")], [True, True, False])

    def test_failures_count_too(self):
        """没查成的也可能收钱，不能一直重试。"""
        self.assertIn("已经试了 3 次", self.look(refused=("search_web",) * 3).result["error"])
        self.assertIn("已经试了 3 次", self.look(earlier=(RESEARCH, ("search_web", {})), refused=("search_web",) * 2).result["error"])
        self.assertIn("data", self.look(earlier=(RESEARCH, ("search_web", {})), refused=("search_web",)).result)

    def test_a_question_that_used_the_web_gets_more_time(self):
        """“比较两个市场”要查两次网，照平常的 120 秒会断在半路。没用上网查的不变。"""
        clock = [0.0]

        def slow(seconds, message):
            def answer(request):
                clock[0] += seconds
                return message
            return answer

        def ask(*steps):
            clock[0] = 0.0
            with patch("apps.assistant.runner.time.monotonic", lambda: clock[0]):
                client = FakeChatClient([*steps, say("德国。")])
                return AgentRunner(client, self.follower.pk, redactor=Redactor.from_database()).ask("比一比两个市场"), client

        skill, look = use("use_skill", skill="market", about="德国和波兰"), use("search_web", "b", question="Germany and Poland outdoor furniture market")
        result, _ = ask(slow(10, skill), slow(60, look), slow(60, use("search_web", "c", question="Poland outdoor furniture importers")))
        self.assertEqual((result.stop_reason, [step.tool for step in result.steps]), ("answered", ["use_skill", "search_web", "search_web"]))
        result, _ = ask(slow(10, skill), slow(90, use("read_method", "b", id="MARK-01")))
        self.assertEqual(result.stop_reason, "limit")
        result, _ = ask(slow(10, skill), slow(60, look), slow(120, use("search_web", "c", question="Poland outdoor furniture importers")))
        self.assertEqual(result.stop_reason, "limit")  # 多给的也有头

    def test_two_people_at_once(self):
        self.assertTrue(web_search.AT_ONCE.acquire(blocking=False) and web_search.AT_ONCE.acquire(blocking=False))
        try:
            self.assertIn("过一会儿再试", self.look().result["error"])
        finally:
            web_search.AT_ONCE.release(2)
        self.web.script(web_search.TASK, lambda request: (_ for _ in ()).throw(LLMError("TIMEOUT", "太久")))
        for _ in range(3):  # 没查成也要让出位子
            self.look()
        with patch("apps.assistant.web_search.search._price_per_call", side_effect=RuntimeError):
            for _ in range(3):  # 别的地方出错也要让出
                with self.assertRaises(RuntimeError):
                    self.look()
        self.web.script(web_search.TASK, FOUND)
        self.assertIn("data", self.look().result)

    def test_who_may_use_it(self):
        self.assertIn("search_web", available_tools(actor_for(self.people["follower"])))
        self.assertNotIn("search_web", available_tools(actor_for(self.people["planner"])))
        self.assertIn("search_web", default_disabled_tools())


class ResultTests(WebCase):
    def test_only_pages_that_were_opened(self):
        outcome = self.look()
        finding, = outcome.result["data"]["findings"]
        self.assertEqual((finding["site"], finding["date"]), ("news.example", "2026-05"))
        self.assertTrue(finding["fact"].startswith("<资料>"))
        self.assertNotIn("anna@", json.dumps(outcome.result))
        self.assertNotIn("编出来的事", json.dumps(outcome.result, ensure_ascii=False))
        self.assertEqual(outcome.action["pages"], [{"title": "news.example", "url": "https://news.example/nordic"}])
        self.assertEqual(self.web.search_options[0].seconds, web_search.SECONDS)

    def test_nothing_kept_says_whether_anything_was_found(self):
        """考试里有一道答案查到了、网址写错，整题被筛光，只说“没有查到”会误导人。"""
        self.web.script(web_search.TASK, {"findings": [{"fact_zh": "被别家买了", "date": "2018", "source_url": "https://never-opened.example/x"}], "not_found": ""})
        lost = json.dumps(self.look().result, ensure_ascii=False)
        self.assertIn("查到了 1 条，但给的网址都对不上", lost)
        self.assertIn("news.example", lost)
        self.assertNotIn("被别家买了", lost)
        self.web.script(web_search.TASK, {"findings": [], "not_found": "没有"})
        self.assertIn("直说没有查到", json.dumps(self.look().result, ensure_ascii=False))

    def test_an_address_that_was_not_opened_is_cut_to_the_site(self):
        self.web.script(web_search.TASK, {"findings": [{"fact_zh": "开了新店", "date": "", "source_url": "https://news.example/made-up"}, {"fact_zh": "换了采购", "date": "", "source_url": "https://news.example/nordic/?utm_source=openai"}], "not_found": ""})
        self.assertEqual([page["url"] for page in self.look().action["pages"]], ["https://news.example/", "https://news.example/nordic/?utm_source=openai"])

    def test_published_company_figures_stay(self):
        """网上公开的营业额、亏损照给：没有它判断不了一家值不值得做。"""
        self.web.script(web_search.TASK, {"findings": [{"fact_zh": "2025 年净亏损约 69.8 万欧元", "date": "2025", "source_url": "https://news.example/nordic"}], "not_found": ""})
        self.assertIn("69.8 万欧元", json.dumps(self.look().result, ensure_ascii=False))

    def test_every_site_gets_a_link_first(self):
        """一个网站的网页很多时，别的网站也要留得下出处。"""
        opened = [f"https://big.example/{number}" for number in range(11)] + ["https://small.example/a"]
        self.web.search_sources = opened
        self.web.script(web_search.TASK, {"findings": [{"fact_zh": f"第 {number} 条", "date": "", "source_url": url} for number, url in enumerate(opened)], "not_found": ""})
        pages = [page["url"] for page in self.look().action["pages"]]
        self.assertEqual((pages[:2], len(pages)), (["https://big.example/0", "https://small.example/a"], web_search.MOST_PAGES))

    def test_the_channel_limit_counts_these_too(self):
        self.look()
        channel = search.search_channel()
        self.assertEqual(search.usage(channel)["today"], 1)
        SearchChannel.objects.filter(pk=channel.pk).update(daily_limit=1)
        self.assertIn("今天的搜索次数已用完", self.look().result["error"])
        SearchChannel.objects.filter(pk=channel.pk).update(is_enabled=False)
        self.assertIn("没有启用", self.look().result["error"])
        self.assertEqual(len(self.web.calls), 1)

    def test_the_cost_counts_for_him_and_for_the_company(self):
        before, company = services.spending(self.follower), services.spending()
        self.look()
        self.assertEqual(services.spending(self.follower) - before, Decimal("0.03"))  # 用量 0.02，搜一次 0.01
        self.assertEqual(services.spending() - company, Decimal("0.03"))
        self.assertEqual(LLMCallLog.objects.get(task=web_search.TASK).search_calls, 1)
        self.assertEqual(DailyUsage.objects.get(employee=self.follower).questions, 0)

    def test_failures_are_said_plainly(self):
        self.web.script(web_search.TASK, lambda request: (_ for _ in ()).throw(LLMError("TIMEOUT", "太久")))
        self.assertIn("太久没有查完", self.look().result["error"])
        self.web.script(web_search.TASK, {"findings": [], "not_found": ""})
        self.assertIn("没有查到", self.look().result["warnings"][0])
