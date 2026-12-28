"""指令搜索（M8-T2）：现成指令、方向、分次搜索、出处核对；普通搜索不受影响。"""
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase


from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.organizations.models import Employee
from apps.outreach import guided, guided_options, guided_sentence, search, search_options
from apps.outreach.models import (
    CandidateResult, Evidence, LeadCompany, LocalSearchTerm, SearchCandidate, SearchChannel, SearchRun, SearchSettings,
)

from .test_api import grant
from .test_imports import Base
from .test_search import BASE, company, logged

FACTS = """### 客户已确认可以对外的事实

| 事项 | 对外说法 |
| --- | --- |
| MOQ | 每款 500 个；桌子、套装等大件 200–300 个（客户 2026-12-16，确认记录，取代 2026-12-10 的 100–500 个） |
| 交期 | 约 45 天 |
| 付款 | T/T |
"""


def facts_page(text=FACTS):
    return text, [], []


def found(name, website, **proof):
    row = company(name, website)
    row.update({field: "" for pair in guided.PROOF_FIELDS.values() for field in pair})
    row.update(proof)
    return row


class OptionTests(SimpleTestCase):
    def test_presets_only_use_known_options(self):
        products = {value for value, *_ in search_options.PRODUCTS}
        buyers = {value for value, *_ in search_options.BUYER_TYPES}
        presets = guided_options.default_presets()
        self.assertEqual([item["name"] for item in presets], ["进口批发商", "连锁零售", "电商卖家", "户外品牌"])
        for preset in presets:
            self.assertLessEqual(set(preset["products"]), products, preset["name"])
            self.assertLessEqual(set(preset["buyer_types"]), buyers, preset["name"])
            self.assertLessEqual(set(preset["pains"]), set(guided_options.PAINS))
            self.assertTrue(set(preset["directions"]) <= set(guided_options.DIRECTION_BY_CODE) and preset["directions"])
            self.assertIn(preset["size"], guided_options.SIZES)

    def test_split(self):
        self.assertEqual(guided.split(50, ["A", "B"], 30), [("A", 25), ("B", 25)])
        self.assertEqual(guided.split(50, ["A"], 30), [("A", 25), ("A", 25)])
        self.assertEqual(guided.split(10, ["A", "B", "C"], 30), [("A", 4), ("B", 3), ("C", 3)])
        self.assertEqual(guided.split(2, ["A", "B", "C"], 30), [("A", 1), ("B", 1)])  # 方向比家数多
        self.assertEqual(guided.split(100, ["A", "B"], 30), [("A", 25), ("B", 25), ("A", 25), ("B", 25)])


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class GuidedFlowTests(Base, TestCase):
    def setUp(self):
        cache.delete(guided.FACTS_CACHE)
        self.addCleanup(cache.delete, guided.FACTS_CACHE)
        self.make_people()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        config = SearchSettings.load()
        config.companies_per_search = 30
        config.save()
        self.config = config

    def queue(self, **kwargs):
        values = {"markets": ["Germany"], "products": ["folding chair"], "buyer_types": ["importer"], "count": 4,
                  "directions": ["WAREHOUSE", "IMPORT"], "employee": self.employee} | kwargs
        return guided.queue_guided(**values)

    def execute(self, companies, sources=None):
        fake = FakeLLMClient({"outreach.search": {"companies": companies, "notes_zh": ""},
                              "outreach.search_terms": {"terms": []}})
        fake.search_sources = sources
        run = search.claim_next(timezone.now())
        self.assertIsNotNone(run)
        return search.execute(run, llm=logged(fake)), fake

    def test_runs_one_after_another_and_stops_when_enough(self):
        first, second = self.queue(count=4)
        self.assertEqual([(r.direction, r.target_count, r.step) for r in (first, second)], [("WAREHOUSE", 2, 1), ("IMPORT", 2, 2)])
        claimed = search.claim_next(timezone.now())
        self.assertEqual(claimed.pk, first.pk)
        self.assertIsNone(search.claim_next(timezone.now()))  # 前一次没跑完，后一次先不跑
        fake = FakeLLMClient({"outreach.search": {"companies": [found(f"C{i}", f"https://c{i}.de") for i in range(4)], "notes_zh": ""},
                              "outreach.search_terms": {"terms": []}})
        search.execute(claimed, llm=logged(fake))
        done = search.execute(search.claim_next(timezone.now()), llm=logged(fake))
        self.assertEqual((done.pk, done.status, done.error), (second.pk, "SKIPPED", "已经找够"))
        self.assertEqual(sum(call.task == "outreach.search" for call in fake.calls), 1)  # 找够了不再花钱

    def test_later_run_makes_up_for_failed_and_short_runs(self):
        self.queue(count=9, directions=["WAREHOUSE", "IMPORT", "CHAIN"])
        run = search.claim_next(timezone.now())
        failing = FakeLLMClient({"outreach.search_terms": {"terms": []}})  # 没预设搜索 → 出错
        self.assertEqual(search.execute(run, llm=logged(failing)).status, "FAILED")
        second, _ = self.execute([found("Only One", "https://one.de")])
        self.assertEqual((second.direction, second.target_count), ("IMPORT", 5))  # 9 家 ÷ 剩 2 次
        third, fake = self.execute([])
        self.assertEqual((third.direction, third.target_count), ("CHAIN", 8))
        prompt = next(call.user for call in fake.calls if call.task == "outreach.search")
        self.assertIn("Find up to 8 companies in country DE", prompt)
        self.assertIn("one.de", prompt)  # 知道前面找到了谁

    def test_countries_run_side_by_side(self):
        self.queue(markets=["DE", "FR"], count=2, directions=["IMPORT", "CHAIN"])
        claimed = [search.claim_next(timezone.now()) for _ in range(3)]
        self.assertEqual([(r.market, r.step) if r else None for r in claimed], [("DE", 1), ("FR", 1), None])

    @patch("apps.outreach.guided.kb_pages", return_value=facts_page())
    def test_prompt_has_brief_direction_and_local_words(self, _kb):
        run, = self.queue(directions=["IMPORT"], size="SMALL", pains=["SEASON_SHORT"], note="最好有自己的展厅")
        run.search_terms = guided.terms_for_run(run, None)
        prompt = search._prompt(run, self.config)
        for text in ("CUSTOMER BRIEF", "about 10-50 employees", "supply runs short in the spring/summer season", "最好有自己的展厅",
                     "起订量 每款 500 个；桌子、套装等大件 200–300 个；交期 约 45 天", "SEARCH DIRECTION: importers",
                     "Company forms in this country: GmbH", "Großhandel"):
            self.assertIn(text, prompt)
        self.assertNotIn("取代", prompt)  # 知识库里的出处说明不带
        self.assertEqual(run.brief["text"], "帮我找 4 家德国的进口商，主推折叠椅，规模 10～50 人，客户痛点：旺季交付不足，"
                                            "从进口批发商里找，补充：最好有自己的展厅。")

    @patch("apps.outreach.guided.kb_pages", side_effect=lambda titles: ("", [], ["知识库读不了"]))
    def test_works_without_knowledge_base(self, _kb):
        run, = self.queue(directions=["CHAIN"])
        self.assertEqual(guided.conditions(), [])
        self.assertNotIn("Our terms", search._prompt(run, self.config))

    def test_local_words_order(self):
        LocalSearchTerm.objects.create(language="fr", english="importer", english_key="importer", terms=["mon importateur"], source="MANUAL")
        run, = self.queue(markets=["FR"], buyer_types=["importer", "wholesale distributor"], directions=["IMPORT"])
        terms = guided.terms_for_run(run, None)["fr"]
        self.assertEqual(terms["importer"], ["mon importateur"])  # 人工改过的优先
        self.assertEqual(terms["wholesale distributor"], ["Grossiste"])  # 词表没有的用资料包
        self.assertEqual(LocalSearchTerm.objects.filter(language="fr").count(), 1)  # 不写进公用词表

    def test_directory_sites_readable_but_never_stored(self):
        self.queue(directions=["DIRECTORY"], count=3)
        run, fake = self.execute([found("Europages", "https://www.europages.com"), found("Demo Garten", "https://demo-garten.example")],
                                 ["https://www.europages.com/x", "https://demo-garten.example"])
        blocked = fake.search_options[0].blocked_domains
        self.assertNotIn("europages.com", blocked)
        self.assertIn("argos.co.uk", blocked)
        self.assertEqual((run.counts["EXCLUDED"], run.counts["CREATED"]), (1, 1))
        self.queue(directions=["IMPORT"], count=1)
        _, fake = self.execute([])
        self.assertIn("europages.com", fake.search_options[0].blocked_domains)

    def test_proof_needs_a_page_that_was_opened(self):
        self.queue(directions=["BRAND_LIST"], count=3)
        run, _ = self.execute([
            found("Demo Camping", "https://demo-camping.example", found_on_zh="2026 年榜单第 3 名", found_on_url="https://test.example/list?utm_source=openai",
                  size_zh="35 人", size_url="https://made-up.example/x", pain_zh="两款椅子售罄", pain_url="https://demo-camping.example/chairs"),
            found("Plain", "https://plain.de", size_zh="没有网址的规模"),
        ], ["https://test.example/list", "https://demo-camping.example/"])
        demo, plain = run.candidates.order_by("created_at")
        self.assertEqual(demo.proof, {"found": {"text": "2026 年榜单第 3 名", "url": "https://test.example/list"},
                                          "pain": {"text": "两款椅子售罄", "url": "https://demo-camping.example/chairs"}})
        self.assertEqual(plain.proof, {})
        evidence = Evidence.objects.get(company=demo.company)
        self.assertEqual((evidence.source_type, evidence.excerpt), ("SEARCH_SNIPPET", "[搜索时看到] 两款椅子售罄"))
        self.assertIn("指令搜索：品牌榜单 / folding chair", demo.company.notes)
        sheet = load_workbook(BytesIO(search.export_run(run))).active
        rows = list(sheet.iter_rows(values_only=True))
        self.assertEqual(rows[0][-3:], ("从哪找到", "规模", "线索"))
        self.assertEqual(rows[1][-3:], ("2026 年榜单第 3 名 https://test.example/list", None, "两款椅子售罄 https://demo-camping.example/chairs"))

    def test_limits(self):
        cases = [({"count": 101}, "每个国家最多找 100 家"), ({"markets": ["DE", "FR", "IT"], "count": 70}, "一次最多找 200 家"),
                 ({"directions": []}, "请选搜索方向"), ({"products": []}, "请选主推品类"), ({"markets": []}, "请选国家")]
        for kwargs, message in cases:
            with self.subTest(message), self.assertRaises(ValidationError) as ctx:
                self.queue(**kwargs)
            self.assertIn(message, str(ctx.exception.detail))
        self.assertFalse(SearchRun.objects.exists())

    def test_last_request_drops_removed_options(self):
        run, = self.queue(directions=["CHAIN"], pains=["RETURNS"])
        run.brief["request"].update(directions=["OLD", "CHAIN"], pains=["GONE", "RETURNS"], size="HUGE")
        run.save()
        last = guided.last_request(self.employee)
        self.assertEqual((last["directions"], last["pains"], last["size"], last["markets"]), (["CHAIN"], ["RETURNS"], "ANY", ["DE"]))
        self.assertIsNone(guided.last_request(None))

    def test_cost_rates(self):
        self.assertEqual(guided.cost_rates(), guided.DEFAULT_RATES)
        for found, cost in [(2, "0.30"), (10, "0.50"), (10, "0.50"), (20, "0.75"), (30, "1.00")]:
            SearchRun.objects.create(channel=search.search_channel(), market="DE", product="x", status="DONE", cost_usd=Decimal(cost),
                                     counts={"found": found})
        self.assertEqual(guided.cost_rates(), {"per_run": 0.25, "per_company": 0.025})
        self.assertEqual(guided.page_options(None)["cost_rates_cny"], {"per_run": 1.6775, "per_company": 0.1678})
        SearchRun.objects.update(cost_usd=Decimal("0.40"))  # 每次一样贵：算不出每家多少，用默认值
        self.assertEqual(guided.cost_rates(), guided.DEFAULT_RATES)


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class NormalSearchUnchangedTests(Base, TestCase):
    """普通搜索发给 AI 的内容逐字不变。"""

    def test_prompt_word_for_word(self):
        self.make_people()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        config = SearchSettings.load()
        config.exclude_domains, config.companies_per_search = ["decathlon", "europages.com"], 10
        config.save()
        LeadCompany.objects.create(name="B", website_url="https://b.de", country_code="DE")
        LeadCompany.objects.create(name="A", website_url="https://a.de", country_code="DE")
        run = search.queue_search(market="DE", product="camping chair", buyer_type="importer", employee=self.employee)
        fake = FakeLLMClient({"outreach.search": {"companies": [], "notes_zh": ""}, "outreach.search_terms": {"terms": []}})
        search.execute(run, llm=logged(fake))
        request = next(call for call in fake.calls if call.task == "outreach.search")
        self.assertEqual(request.user, "\n".join([
            "Find up to 10 companies in country DE that are importer selling camping chair or closely related outdoor / camping / garden products.",
            "Search in the local language of that country as well as English.",
            "Search with these local terms as well as the English ones (words people in this country actually use):",
            "- camping chair (German): Campingstuhl",
            "- importer (German): Importeur",
            "Do not return these brands or chains: decathlon",
            "We already know these websites, do not return them: a.de, b.de",
        ]))
        self.assertEqual((request.schema, request.max_tokens), (search.SEARCH_SCHEMA, 8000))
        self.assertEqual(fake.search_options[0].blocked_domains, ("europages.com",))


EMPTY = {"countries": [], "all_products": False, "products": [], "buyer_types": [], "count": 0, "size": "", "pains": [], "directions": [], "note": ""}


class SentenceTests(TestCase):
    """「自己写一句」（M8-T3）：AI 认，程序核对；国家和品类认不出就空着。"""

    def read(self, **answer):
        self.fake = FakeLLMClient({guided_sentence.TASK: EMPTY | answer})
        return guided_sentence.parse("帮我找客户", llm=self.fake)

    def test_fills_what_was_said(self):
        found = self.read(countries=["RU"], products=["Folding Chair"], buyer_types=["outdoor brand", "camping brand"], count=50,
                          directions=["BRAND_LIST"], note=" 有自己的  展厅 ")
        self.assertEqual(found, {"markets": ["RU"], "products": ["folding chair"], "buyer_types": ["outdoor brand", "camping brand"], "count": 50,
                                 "directions": ["BRAND_LIST"], "note": "有自己的 展厅", "preset": "brand"})  # 户外品牌那套最对得上
        prompt = self.fake.calls[0].user
        for text in ("folding chair=折叠椅", "outdoor brand=户外品牌", "BRAND_LIST=品牌榜单", "帮我找客户"):
            self.assertIn(text, prompt)

    def test_kind_of_customer_brings_the_closest_preset(self):
        self.assertEqual(self.read(buyer_types=["wholesaler"])["preset"], "importer")  # 四套里没有这个词，按同一类客户算
        self.assertNotIn("preset", self.read(buyer_types=["event rental company"]))
        self.assertIn("in EACH country", self.fake.calls[0].system)

    def test_missing_country_and_product_stay_empty(self):
        self.assertEqual(self.read(count=20), {"markets": [], "products": [], "count": 20})

    def test_whole_range_uses_the_categories_in_settings(self):
        config = SearchSettings.load()
        config.products = ["tent", "gazebo"]
        config.save()
        self.assertEqual(self.read(all_products=True)["products"], ["tent", "gazebo"])

    def test_wrong_answers_are_dropped(self):
        found = self.read(countries=["EU", "Germany", "de", "XX"], products=["hammock, tent", "帐篷", "camping pillow"], buyer_types=["随便"], count=500,
                          size="HUGE", pains=["NOPE", "RETURNS"], directions=["RFQ"])
        self.assertEqual(found, {"markets": ["DE"], "products": ["camping pillow"], "count": guided.MAX_PER_COUNTRY, "pains": ["RETURNS"]})

    def test_ai_failure_is_reported(self):
        with self.assertRaisesMessage(ValidationError, "AI"):
            guided_sentence.parse("找客户", llm=FakeLLMClient())


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class GuidedApiTests(APITestCase):
    def setUp(self):
        cache.delete(guided.FACTS_CACHE)
        self.addCleanup(cache.delete, guided.FACTS_CACHE)
        self.user = get_user_model().objects.create_user(username=f"guided_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=self.user, employee_code=f"G{uuid4().hex[:5].upper()}", display_name="业务")
        grant(self.user, "outreach.view_searchsettings", "outreach.add_searchrun")
        self.client.force_login(self.user)
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)

    def payload(self, **kwargs):
        return {"preset": "importer", "markets": ["RU"], "products": ["folding chair"], "buyer_types": ["outdoor brand"],
                "directions": ["BRAND_LIST", "DIRECTORY"], "count": 10} | kwargs

    def test_create_and_remember(self):
        page = self.client.get(f"{BASE}/search/").data["data"]
        self.assertEqual([item["name"] for item in page["settings"]["guided_presets"]], ["进口批发商", "连锁零售", "电商卖家", "户外品牌"])
        self.assertEqual([item["label"] for item in page["guided"]["directions"]],
                         ["仓库型批发商", "进口批发商", "名录和展商", "连锁门店", "品牌榜单"])
        self.assertIsNone(page["guided"]["last"])
        created = self.client.post(f"{BASE}/search/guided/", self.payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        rows = created.data["data"]
        self.assertEqual([(r["kind"], r["market"], r["direction_label"], r["target_count"]) for r in rows],
                         [("GUIDED", "RU", "品牌榜单", 5), ("GUIDED", "RU", "名录和展商", 5)])
        self.assertEqual(rows[0]["instruction"], "帮我找 10 家俄罗斯的户外品牌，主推折叠椅，从品牌榜单、名录和展商里找。")
        last = self.client.get(f"{BASE}/search/").data["data"]["guided"]["last"]
        self.assertEqual((last["preset"], last["markets"], last["count"]), ("importer", ["RU"], 10))

    def test_sentence_only_fills_the_form(self):
        url, fake = f"{BASE}/search/guided/sentence/", FakeLLMClient({guided_sentence.TASK: EMPTY | {"countries": ["RU"]}})
        with patch("apps.outreach.guided_sentence.get_llm_client", return_value=fake):
            response = self.client.post(url, {"text": "找俄罗斯的客户"}, format="json")
        self.assertEqual((response.status_code, response.data["data"]), (200, {"markets": ["RU"], "products": []}))
        self.assertFalse(SearchRun.objects.exists())  # 只填表，不开始搜
        for text in ("", "  ", "长" * 501):
            self.assertEqual(self.client.post(url, {"text": text}, format="json").status_code, 400)
        self.user.user_permissions.clear()
        self.client.force_login(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.post(url, {"text": "找客户"}, format="json").status_code, 403)

    def test_bad_input(self):
        for change in ({"markets": []}, {"products": []}, {"directions": []}, {"directions": ["RFQ"]}, {"count": 0}, {"count": 101},
                       {"size": "HUGE"}, {"pains": ["X"]}, {"note": "长" * 301}):
            with self.subTest(change):
                self.assertEqual(self.client.post(f"{BASE}/search/guided/", self.payload(**change), format="json").status_code, 400)
        self.assertFalse(SearchRun.objects.exists())

    def test_queue_limit_rolls_back(self):
        SearchSettings.objects.filter(pk=SearchSettings.load().pk).update(companies_per_search=2, max_markets_per_search=5)
        response = self.client.post(f"{BASE}/search/guided/", self.payload(markets=["RU", "DE"], count=60), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("这条指令要搜 60 次", str(response.data))
        self.assertFalse(SearchRun.objects.exists())

    def test_presets_edit_needs_permission_and_valid_content(self):
        page = self.client.get(f"{BASE}/search/")
        presets = page.data["data"]["settings"]["guided_presets"]

        def save(value):
            etag = self.client.get(f"{BASE}/search/")["ETag"]
            return self.client.patch(f"{BASE}/search/settings/", {"guided_presets": value}, format="json", HTTP_IF_MATCH=etag)

        self.assertEqual(save(presets[:1]).status_code, 403)
        grant(self.user, "outreach.view_searchsettings", "outreach.add_searchrun", "outreach.change_searchsettings")
        self.client.force_login(get_user_model().objects.get(pk=self.user.pk))
        broken = [[], [dict(presets[0], directions=[])], [dict(presets[0], directions=["RFQ"])], [dict(presets[0], products=[])],
                  [presets[0], dict(presets[1], id="importer")], [presets[0], dict(presets[1], name="进口批发商")]]
        for value in broken:
            self.assertEqual(save(value).status_code, 400, value)
        ok = save([dict(presets[0], name="德国批发商", size="SMALL")])
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual([(p["name"], p["size"]) for p in ok.data["data"]["settings"]["guided_presets"]], [("德国批发商", "SMALL")])

    def test_needs_permission(self):
        grant(self.user, "outreach.view_searchsettings")
        client_user = get_user_model().objects.create_user(username=f"look_{uuid4().hex[:6]}")
        Employee.objects.create(user=client_user, employee_code=f"L{uuid4().hex[:5].upper()}", display_name="只看")
        grant(client_user, "outreach.view_searchsettings")
        self.client.force_login(client_user)
        self.assertEqual(self.client.post(f"{BASE}/search/guided/", self.payload(), format="json").status_code, 403)

    def test_other_owner_company_hides_proof(self):
        other = Employee.objects.create(employee_code=f"O{uuid4().hex[:5].upper()}", display_name="别人")
        theirs = LeadCompany.objects.create(name="Theirs", website_url="https://theirs.de", country_code="DE", owner_employee=other)
        run = SearchRun.objects.create(channel=search.search_channel(), kind="GUIDED", market="DE", product="x", direction="CHAIN",
                                       status="DONE", requested_by_employee=self.employee)
        SearchCandidate.objects.create(run=run, name="Theirs", result=CandidateResult.DUPLICATE, company=theirs)
        row = self.client.get(f"{BASE}/search/runs/{run.pk}/").data["data"]["candidates"][0]
        self.assertEqual((row["company_id"], row["result_label"]), (None, "已有，归其他人负责"))


class CompanySearchMethodTests(APITestCase):
    """客户列表：分得出是哪种搜索找来的。"""

    def setUp(self):
        user = get_user_model().objects.create_user(username=f"method_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=user, employee_code=f"W{uuid4().hex[:5].upper()}", display_name="业务")
        grant(user, "outreach.view_leadcompany")
        self.client.force_login(user)
        runs = [("普通", {}), ("指令", {"kind": "GUIDED", "direction": "BRAND_LIST"}), ("同类", {"kind": "LOOKALIKE"}), ("自动", {"trigger": "AUTO"})]
        for name, values in runs:
            run = SearchRun.objects.create(channel=search.search_channel(), market="DE", product="x", status="DONE", **values)
            company_row = LeadCompany.objects.create(name=name, country_code="DE", owner_employee=self.employee)
            SearchCandidate.objects.create(run=run, name=name, result=CandidateResult.CREATED, company=company_row)
        # 后来又被指令搜索搜到一次：仍算第一次加进来的那种
        later = SearchRun.objects.get(kind="GUIDED")
        SearchCandidate.objects.create(run=later, name="普通", result=CandidateResult.DUPLICATE, company=LeadCompany.objects.get(name="普通"))
        LeadCompany.objects.create(name="手工", country_code="DE", owner_employee=self.employee)

    def rows(self, **query):
        response = self.client.get(f"{BASE}/companies/", query)
        self.assertEqual(response.status_code, 200, response.data)
        return {row["name"]: (row["search_method_label"], row["search_direction_label"]) for row in response.data["data"]}

    def test_method_shown_and_filtered(self):
        self.assertEqual(self.rows(), {"普通": ("普通搜索", ""), "指令": ("指令搜索", "品牌榜单"), "同类": ("找同类", ""),
                                       "自动": ("自动搜索", ""), "手工": ("", "")})
        self.assertEqual(list(self.rows(search_method="GUIDED")), ["指令"])
        self.assertEqual(list(self.rows(search_method="NORMAL")), ["普通"])
        self.assertEqual(len(self.rows(search_method="WRONG")), 5)  # 不认识的条件不筛
        options = self.client.get(f"{BASE}/companies/options/").data["data"]["search_methods"]
        self.assertEqual([item["label"] for item in options], ["普通搜索", "指令搜索", "找同类", "自动搜索"])
        company_id = LeadCompany.objects.get(name="指令").pk
        self.assertEqual(self.client.get(f"{BASE}/companies/{company_id}/").data["data"]["search_method"], "GUIDED")
