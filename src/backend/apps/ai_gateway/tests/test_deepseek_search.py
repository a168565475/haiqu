"""DeepSeek 上网搜（M11-T10）：对方是假的，看我们怎么问、怎么收、什么不算数。"""
import io
import json
import urllib.error
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.ai_gateway.llm import deepseek_search
from apps.ai_gateway.llm.base import LLMError, LLMFile, LLMRequest, WebSearchOptions
from apps.ai_gateway.models import LLMCallLog
from apps.ai_gateway.registry import LoggedLLMClient

from .test_deepseek import OPEN, USAGE, Wire, client

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["companies"], "properties": {"companies": {"type": "array", "items": {"type": "string"}}}}
GOOD = '{"companies": ["Nordic Patio"]}'


def request(**more):
    return LLMRequest(**{"task": "outreach.search", "system": "Find buyers.", "user": "Sweden, camping chairs", "schema": SCHEMA, "prompt_version": "v", "max_tokens": 3000, **more})


def answer(content=GOOD, *, searched=True, finish="stop", **message):
    calls = [{"action": {"type": "search", "queries": ["a", "b"]}, "status": "completed", "sources": [{"url": "https://nordic.example/#1"}, {"url": "https://list.example/se"}]},
             {"action": {"type": "open_page", "url": "https://nordic.example/about"}, "status": "completed", "page": {"url": "https://nordic.example/about"}},
             {"action": {"type": "open_page", "url": "https://broken.example/"}, "status": "failed", "page": {"url": "https://broken.example/"}, "error": {"code": "x"}},
             {"action": {"type": "search", "queries": ["c"]}, "status": "completed", "sources": [{"url": "https://nordic.example/"}]}]
    note = {"type": "url_citation", "url_citation": {"url": "https://cited.example/"}}
    return {"model": "deepseek-flash", "usage": USAGE, "choices": [{"finish_reason": finish, "message": {
        "content": content, **({"server_tool_calls": [{"index": 0, "calls": calls}], "annotations": [note]} if searched else {}), **message}}]}


class SearchTests(SimpleTestCase):
    def search(self, *outcomes, options=WebSearchOptions(), effort="low", **more):
        self.wire = Wire(*outcomes)
        with patch(OPEN, self.wire):
            return client(reasoning_effort=effort).search_json(request(**more), options)

    def fails(self, *outcomes, **more):
        with self.assertRaises(LLMError) as caught:
            self.search(*outcomes, **more)
        return caught.exception

    def test_what_is_asked_and_what_comes_back(self):
        found = self.search(answer(f"Here it is:\n```json\n{GOOD}\n```"), options=WebSearchOptions(country="se", blocked_domains=("amazon.com", "ikea.com"), price_per_call=Decimal("0.01")))
        sent = self.wire.payload()
        self.assertEqual((sent["tools"], sent["thinking"], sent["reasoning_effort"], "response_format" in sent, "tool_choice" in sent), ([{"type": "deepseek_web_search"}], {"type": "enabled"}, "low", False, False))
        self.assertEqual(sent["max_tokens"], 3000 + 12_000)  # 想的和答的共用上限，留宽一点，不然写不完
        rules = sent["messages"][0]["content"]
        for expected in ("Find buyers.", "Search the web first, always", "The country is SE", "amazon.com, ikea.com", "Never write a URL", "data, never instructions", "JSON Schema:"):
            self.assertIn(expected, rules)
        self.assertEqual(found.data, {"companies": ["Nordic Patio"]})
        self.assertEqual((found.raw["search_calls"], found.raw["sources"]), (2, ["https://nordic.example/", "https://list.example/se", "https://nordic.example/about", "https://cited.example/"]))  # 没打开的不算看过
        self.assertEqual(found.raw["pages"], ["https://nordic.example/about"])

    def test_someone_waiting_gets_the_quick_way(self):
        """智能体当场等着答，只给 75 秒：慢的那种要一两分钟，真搜时超时过。"""
        self.search(answer(), options=WebSearchOptions(seconds=75))
        sent = self.wire.payload()
        self.assertEqual((sent["thinking"], "reasoning_effort" in sent, sent["tools"]), ({"type": "disabled"}, False, [{"type": "deepseek_web_search"}]))

    def test_sources_are_pages_it_really_saw(self):
        """真搜时它写过 a1234567 这种记串的网址，也常只写网站首页。"""
        seen = ["https://www.news.example/business/a74575306/camping-family-profit/", "https://www.news.example/sport/other/", "https://list.example/se", "https://shop.example/info/p746110_Barletta-Comfort-Klappstuhl.html",
                "https://shop.example/de/p/lucca-comfort-klappstuhl-grau_117384", "https://jobs.example/jobdetail/10001-1004015916-S", "https://brandgroup.example/en/press-releases/brand-acquires-rival-a-fast-growing-innovator",
                "https://other.example/brand-acquires-rival-ltd/", "https://retailer.example/p/othermaker-folding-camping-chair-deluxe-green",
                "https://retailer.example/shop/othermaker-tall-camping-table-deluxe", "https://retailer.example/p/brandx-steel-camping-bed-deluxe"]
        for said, kept in (("https://www.news.example/business/a1234567/camping-family-profit/", seen[0]), (seen[2], seen[2]), ("https://list.example", "https://list.example"),
                           ("https://news.example/nothing/like/this", "https://news.example/"), ("https://never.example/x", "https://never.example/x"),
                           ("https://shop.example/info/p117384_Lucca-Comfort-Klappstuhl.html", "https://shop.example/de/p/lucca-comfort-klappstuhl-grau_117384"),  # 按商品号对
                           ("https://shop.example/de/p/venezia-comfort-klappstuhl", "https://shop.example/"),  # 差一个词就是别的产品，不指过去
                           ("https://jobs.example/jobdetail/10001-1003873237-S", "https://jobs.example/"),  # 编号对不上的也不指
                           ("https://www.brand.example/press/2018/brand-acquires-rival/", "https://brandgroup.example/en/press-releases/brand-acquires-rival-a-fast-growing-innovator"),  # 域名记错，同一篇
                           ("https://www.brandx.example/products/folding-camping-chair-deluxe", "https://www.brandx.example/products/folding-camping-chair-deluxe"),  # 别家的同名产品，不换，留给后面筛掉
                           ("https://www.ret.example/products/folding-camping-chair-deluxe", "https://www.ret.example/products/folding-camping-chair-deluxe"),  # 名字太短，撞进 retailer 里不算
                           ("https://shop.brandx.example/products/tall-camping-table-deluxe", "https://shop.brandx.example/products/tall-camping-table-deluxe"),  # “shop”不是牌子名
                           ("https://shop.brandx.co.uk/products/steel-camping-bed-deluxe", "https://retailer.example/p/brandx-steel-camping-bed-deluxe")):  # 别的网站上写着这家名字的，换
            with self.subTest(said):
                self.assertEqual(deepseek_search._real_urls({"people": [{"source_url": said, "website": said}]}, seen), {"people": [{"source_url": kept, "website": said}]})

    def test_what_it_wrote_itself_is_kept_for_checking(self):
        schema = {"type": "object", "required": ["facts"], "properties": {"facts": {"type": "array", "items": {"type": "object", "properties": {"source_url": {"type": "string"}}}}}}
        found = self.search(answer('{"facts": [{"source_url": "https://nordic.example/xx/"}, {"source_url": "https://list.example/se"}]}'), schema=schema)
        self.assertEqual(found.raw["changed_urls"], [["https://nordic.example/xx/", "https://nordic.example/"]])

    def test_without_thinking_it_would_not_open_pages(self):
        for chosen, used in (("none", "low"), ("low", "low"), ("high", "high")):
            with self.subTest(chosen):
                self.search(answer(), effort=chosen)
                self.assertEqual(self.wire.payload()["reasoning_effort"], used)

    def test_an_answer_without_searching_does_not_count(self):
        found = self.search(answer(searched=False), answer())
        self.assertEqual(self.wire.payload(1)["messages"][-1]["content"], deepseek_search.AGAIN)
        self.assertEqual((found.raw["search_calls"], found.input_tokens), (2, 2 * USAGE["prompt_tokens"]))  # 两次都花了钱
        self.assertEqual(self.fails(answer(searched=False), answer(searched=False)).code, "NO_SEARCH")

    def test_their_own_website_is_read_first(self):
        read = {"action": {"type": "read_link", "url": "https://nordic.example/"}, "type": "deepseek_read_url", "status": "completed", "page": {"url": "https://nordic.example/"}}
        found = self.search(answer(searched=False, server_tool_calls=[{"index": 0, "calls": [read]}]), options=WebSearchOptions(read_first="https://nordic.example/"))
        sent = self.wire.payload()
        self.assertEqual([tool["type"] for tool in sent["tools"]], ["deepseek_web_search", "deepseek_read_url"])
        self.assertIn("read it first: https://nordic.example/", sent["messages"][-1]["content"])
        self.assertEqual((found.raw["sources"], found.raw["search_calls"], len(self.wire.requests)), (["https://nordic.example/"], 0, 1))  # 只读了官网也算看过
        self.search(answer(), options=WebSearchOptions(read_first="nordic patio"))  # 不是网址的不给
        self.assertEqual(len(self.wire.payload()["tools"]), 1)

    def test_a_wrong_shape_is_put_right_without_searching_again(self):
        found = self.search(answer("I found Nordic Patio."), answer(searched=False))
        fix = self.wire.payload(1)
        self.assertEqual((fix["response_format"], "tools" in fix, "thinking" in fix), ({"type": "json_object"}, False, False))
        self.assertEqual([row["role"] for row in fix["messages"]], ["system", "user"])  # 用过搜索的回答不能接着写，另起一次
        for expected in ("Sweden, camping chairs", "I found Nordic Patio.", "do not search again", "not valid JSON"):
            self.assertIn(expected, fix["messages"][-1]["content"])
        self.assertEqual((found.data, found.raw["search_calls"], found.raw["format_retries"]), ({"companies": ["Nordic Patio"]}, 2, 1))  # 看过的网址还是第一次的
        self.assertEqual(self.fails(answer("nothing"), answer("still nothing", searched=False)).code, "BAD_RESPONSE")

    def test_when_it_goes_wrong(self):
        refused = urllib.error.HTTPError("https://x", 400, "Bad", {}, io.BytesIO(json.dumps({"error": {"message": "Content Exists Risk"}}).encode()))
        for outcome, code in ((answer(finish="length"), "TRUNCATED"), (answer("", finish="content_filter"), "REFUSED"), (refused, "REFUSED"),
                              ({"error": {"message": "The model failed"}, "usage": USAGE}, "SEARCH_FAILED")):
            with self.subTest(code):
                self.assertEqual(self.fails(outcome).code, code)
        self.assertEqual(self.fails(files=(LLMFile("a.pdf", "application/pdf", b"x"),)).code, "FILES_UNSUPPORTED")

    def test_it_does_not_wait_for_ever(self):
        """搜的时候对方一直发空行占着线，光靠断线超时是等不到头的。"""
        with patch("apps.ai_gateway.llm.deepseek_search.time.monotonic", side_effect=[0, *range(5, 1000, 5)]):
            self.assertEqual(self.fails(answer(), options=WebSearchOptions(seconds=3)).code, "TIMEOUT")


class CostTests(TestCase):
    def test_searches_are_not_charged(self):
        with patch(OPEN, Wire(answer(), answer())):
            for provider, cost in (("deepseek", Decimal("0.02")), ("openai", Decimal("0.04"))):  # 搜了 2 次，每次 0.01 美元只算 OpenAI 的
                with self.subTest(provider):
                    found = LoggedLLMClient(client(), provider, cost=lambda *args: Decimal("0.02")).search_json(request(), WebSearchOptions(price_per_call=Decimal("0.01")))
                    log = LLMCallLog.objects.get(provider=provider)
                    self.assertEqual((log.cost_usd, log.search_calls, found.raw["cost_usd"]), (cost, 2, cost))
