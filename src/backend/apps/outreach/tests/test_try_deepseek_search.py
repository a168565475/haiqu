"""上网搜的试做命令（M11-T10）：四类都走正式的函数，留下的和被筛掉的都存，数据库什么都不留，不把已有线索发出去。模型是假的。"""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.outreach import online_research, search
from apps.outreach.management.commands.try_deepseek_search import Command
from apps.outreach.models import LeadCompany, SearchRun

SEEN = "https://nordic.example/about"
COMPANY = {"name": "Nordic Patio", "website": "https://nordic.example", "country_code": "SE", "company_type": "IMPORTER", "products": ["chairs"], "public_email": "", "reason_zh": "进口露营椅"}
QUESTIONS = {"searches": [{"key": "s1", "market": "SE", "product": "camping chairs", "buyer_type": "importer"}], "people": [{"key": "p1", "name": "Nordic Patio", "website": "https://nordic.example", "country": "SE"}],
             "research": [{"key": "r1", "name": "Nordic Patio", "website": "https://nordic.example", "country": "SE", "products": ["chairs"]}], "web": [{"key": "w1", "question": "Nordic Patio news", "country": "SE"}]}


def person(name, source):
    return {"full_name": name, "title": "Purchasing Manager", "public_email": "", "linkedin_url": "", "source_url": source, "still_there": True}


@override_settings(OUTREACH_ENVIRONMENT="development")
class SearchTrialTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.ours = LeadCompany.objects.create(name="Secret Customer AB", website_url="https://secret-customer.example", country_code="SE")
        fact = {"fact": "Opened a third shop", "fact_zh": "开了第三家店", "product": "", "topic": next(iter(online_research.TOPICS))}
        self.llm = FakeLLMClient({
            search.SEARCH_TASK: {"companies": [COMPANY, {**COMPANY, "name": "Made Up", "website": "https://made-up.example"}], "notes_zh": "两家"},
            search.PEOPLE_TASK: {"people": [person("Anna Lind", SEEN), person("Invented Person", "https://never.example/x")], "notes_zh": "", "company_linkedin_url": "", "company_facebook_url": ""},
            online_research.TASK: {"findings": [{**fact, "source_url": SEEN}, {**fact, "fact": "Invented", "source_url": "https://never.example/x"}], "amazon_store_url": "", "company_linkedin_url": "", "notes_zh": ""},
            search.ASSISTANT_TASK: {"findings": [{"fact_zh": "开了第三家店", "date": "2026-05", "source_url": SEEN}], "not_found": "没有查到人数"}})
        self.llm.search_sources = [SEEN]

    def run_trial(self, **options):
        (self.folder / "q.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
        text = StringIO()
        with patch.object(Command, "client", lambda command, config: self.llm):
            call_command("try_deepseek_search", str(self.folder / "q.json"), out=str(self.folder / "out"), stdout=text, **options)
        return text.getvalue()

    def answer(self, key):
        return json.loads((self.folder / "out" / f"{key}.json").read_text(encoding="utf-8"))

    def test_all_four_kinds_keep_what_was_dropped_too(self):
        self.run_trial()
        found = self.answer("s1")
        self.assertEqual([(row["名字"], row["网站"]) for row in found["公司"]], [("Nordic Patio", "https://nordic.example/"), ("Made Up", "https://made-up.example/")])
        self.assertEqual((found["数一数"]["CREATED"], found["数一数"]["UNSOURCED"], found["看过的网址"]), (1, 1, [SEEN]))
        self.assertEqual([row["名字"] for row in self.answer("p1")["留下的人"]], ["Anna Lind"])
        self.assertEqual(len(self.answer("p1")["它的原始回答"]["people"]), 2)
        self.assertEqual([(row["full_name"], row["为什么"]) for row in self.answer("p1")["筛掉的"]], [("Invented Person", "出处对不上它看过的网站")])
        self.assertEqual((self.answer("p1")["有没有打开官网"], "有没有打开官网" in found), (False, False))  # 假模型没报打开过哪页；找客户的题没有官网
        self.assertEqual([row["事"] for row in self.answer("r1")["留下的事"]], ["开了第三家店"])
        self.assertEqual([row["fact"] for row in self.answer("r1")["筛掉的"]], ["Invented"])
        self.assertEqual((self.answer("w1")["没查到的"], len(self.answer("w1")["网页"])), ("<资料>没有查到人数</资料>", 1))  # 正式流程就是这样标的
        call = next(row for row in found["调用"] if row["task"] == search.SEARCH_TASK)
        self.assertEqual((call["ok"], call["search_calls"], "cost_cny" in call), (True, 1, True))

    def test_nothing_stays_and_our_leads_are_not_sent(self):
        self.run_trial()
        self.assertEqual((LeadCompany.objects.get().name, SearchRun.objects.count()), ("Secret Customer AB", 0))
        self.assertFalse([call.task for call in self.llm.calls if "secret" in call.user.lower()])

    def test_one_that_fails_is_written_down_and_the_rest_goes_on(self):
        def broken(request):
            raise LLMError("NO_SEARCH", "没有上网搜就回答了")

        self.llm.script(search.PEOPLE_TASK, broken)
        self.llm.script(search.SEARCH_TASK, broken)
        said = self.run_trial()
        self.assertIn("没有上网搜就回答了", self.answer("p1")["failed"])
        self.assertIn("没有上网搜就回答了", self.answer("s1")["failed"])
        self.assertEqual(len(self.answer("r1")["留下的事"]), 1)
        self.assertIn("p1 找联系人：没做成", said)

    def test_only_some_and_where_it_refuses(self):
        self.run_trial(only=["w1"])
        self.assertEqual([path.name for path in (self.folder / "out").iterdir()], ["w1.json"])
        with override_settings(OUTREACH_ENVIRONMENT="production"), self.assertRaisesMessage(CommandError, "只能在 hq_letters_trial"):
            self.run_trial()
