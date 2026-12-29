import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.base import LLMError, LLMRequest
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.llm.openai import parse_search_response
from apps.ai_gateway.models import AISettings, LLMCallLog
from apps.ai_gateway.registry import LoggedLLMClient
from apps.mailer.models import Suppression
from apps.organizations.models import Employee
from apps.outreach import generation_queue, imports, search, verification
from apps.outreach.models import (
    SITE_CHECK,
    LeadCompany, LeadContact, SearchChannel, SearchRun, SearchSettings, SearchTrigger, VerifyStatus,
)

from apps.outreach.providers.fake import FakePageFetcher

from .test_api import grant
from .test_imports import Base

BASE = "/api/v1/outreach"


def company(name, website, email="", country="DE", kind="IMPORTER"):
    return {"name": name, "website": website, "country_code": country, "company_type": kind,
            "products": ["camping chairs", "folding tables"], "public_email": email, "reason_zh": f"{name} 卖露营椅。"}


def logged(fake):
    return LoggedLLMClient(fake, "fake")


class RuleTests(SimpleTestCase):
    def test_exclusion_rules(self):
        rules = ["decathlon", "argos.co.uk", "amazon"]
        self.assertTrue(search.excluded("decathlon.de", rules))
        self.assertTrue(search.excluded("shop.decathlon.co.uk", rules))
        self.assertTrue(search.excluded("argos.co.uk", rules))
        self.assertTrue(search.excluded("m.argos.co.uk", rules))
        self.assertFalse(search.excluded("myargos.co.uk", rules))
        self.assertFalse(search.excluded("campingshop.de", rules))
        self.assertFalse(search.excluded("amazonas-camping.de", rules))  # 按整段名字比，不按包含

    def test_reason_citations_removed(self):
        text = "卖露营椅。 ([reimo.com](https://www.reimo.com/x?utm_source=openai)) 另见 [a](https://a.de/)。"
        self.assertEqual(search.clean_reason(text), "卖露营椅。 另见。")

    def test_parse_openai_response(self):
        request = LLMRequest(task="outreach.search", system="", user="", schema=search.SEARCH_SCHEMA, prompt_version="x")
        data = {"companies": [company("Gartenwelt", "https://gartenwelt.de/shop")], "notes_zh": ""}
        body = {
            "id": "resp_1", "status": "completed", "model": "gpt-x", "usage": {"input_tokens": 1200, "output_tokens": 300},
            "output": [
                {"type": "web_search_call", "action": {"type": "search", "query": "q", "sources": [{"type": "url", "url": "https://gartenwelt.de/"}]}},
                {"type": "web_search_call", "action": {"type": "open_page", "url": "https://gartenwelt.de/about"}},
                {"type": "web_search_call", "action": {"type": "search", "query": "q2"}},
                {"type": "message", "content": [{"type": "output_text", "text": "```json\n" + json.dumps(data) + "\n```",
                                                  "annotations": [{"type": "url_citation", "url": "https://other.example/x"}]}]},
            ],
        }
        response = parse_search_response(body, request, model="gpt-x")
        self.assertEqual(response.data, data)
        self.assertEqual(response.raw["search_calls"], 2)
        self.assertEqual(response.raw["sources"], ["https://gartenwelt.de/", "https://other.example/x"])
        self.assertEqual((response.input_tokens, response.output_tokens), (1200, 300))
        with self.assertRaises(LLMError) as ctx:
            parse_search_response({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}, request, model="m")
        self.assertEqual(ctx.exception.code, "TRUNCATED")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class SearchFlowTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        self.channel = SearchChannel.objects.get(code="openai_web")
        self.channel.is_enabled = True
        self.channel.save()
        self.existing = LeadCompany.objects.create(name="Campingwelt GmbH", website_url="https://campingwelt.de", country_code="DE")

    def run_search(self, companies, sources=None, **run):
        fake = FakeLLMClient({"outreach.search": {"companies": companies, "notes_zh": "德国进口商不多"}})
        fake.search_sources = sources
        queued = search.queue_search(market=run.get("market", "Germany"), product="camping chair", buyer_type="importer",
                                     employee=self.employee)
        claimed = search.claim_next(timezone.now())
        self.assertEqual(claimed.pk, queued.pk)
        return search.execute(claimed, llm=logged(fake)), fake

    def test_salesperson_searches_go_before_automatic_ones(self):
        auto = SearchRun.objects.create(channel=self.channel, market="DE", product="camping chair", buyer_type="importer",
                                        trigger="AUTO")
        SearchRun.objects.filter(pk=auto.pk).update(created_at=timezone.now() - timedelta(hours=1))
        mine = search.queue_search(market="Germany", product="camping chair", buyer_type="importer", employee=self.employee)
        self.assertEqual(search.claim_next(timezone.now()).pk, mine.pk)
        self.assertEqual(search.claim_next(timezone.now()).pk, auto.pk)

    def test_candidates_checked_and_stored(self):
        Suppression.objects.create(email="info@blocked-shop.de", reason="UNSUBSCRIBE")
        companies = [
            company("Gartenwelt Müller", "https://www.gartenwelt.de/products/chair-1", email="Einkauf@gartenwelt.de"),
            company("Outdoor Profi", "outdoorprofi.de", email="sales@gmail.com"),
            company("Blocked Shop", "blocked-shop.de", email="info@blocked-shop.de"),
            company("Decathlon", "https://www.decathlon.de"),
            company("Made Up GmbH", "https://made-up.de"),
            company("Campingwelt", "https://campingwelt.de"),
            company("No Site", ""),
        ]
        sources = ["https://gartenwelt.de/", "https://www.outdoorprofi.de/kontakt", "https://blocked-shop.de/",
                   "https://decathlon.de/", "https://campingwelt.de/"]
        run, fake = self.run_search(companies, sources)
        self.assertEqual(run.status, "DONE")
        self.assertEqual(run.counts, {"found": 7, "CREATED": 3, "DUPLICATE": 1, "EXCLUDED": 1, "UNSOURCED": 1, "INVALID": 1,
                                      "contacts": 0})
        self.assertEqual((run.search_calls, run.notes), (1, "德国进口商不多"))
        self.assertEqual(run.cost_usd, Decimal("0.01"))  # 假模型没有 token 单价，只有搜索费 $10 / 1000 次
        self.assertEqual(LLMCallLog.objects.get(task="outreach.search").search_calls, 1)
        garten = LeadCompany.objects.get(website_domain="gartenwelt.de")
        self.assertEqual((garten.website_url, garten.country_code, garten.company_type, garten.source_channel, garten.source_system),
                         ("https://gartenwelt.de/", "DE", "IMPORTER", self.channel, "search"))
        self.assertEqual(garten.verify_status, VerifyStatus.PENDING)  # 入库后排队核验
        self.assertEqual(garten.owner_employee, self.employee)  # 手动搜索：新公司归发起人
        self.assertFalse(LeadContact.objects.exists())  # AI 给的邮箱先不建联系人，读官网时原样找到了才建
        self.assertEqual(run.candidates.get(company=garten).proof["pages"], ["https://gartenwelt.de/"])
        self.assertFalse(LeadContact.objects.filter(email__icontains="gmail").exists())  # 不是对方域名的邮箱不要
        self.assertFalse(LeadContact.objects.filter(company__website_domain="blocked-shop.de").exists())
        dup = run.candidates.get(result="DUPLICATE")
        self.assertEqual(dup.company, self.existing)
        # 提示词：排除的名字、已有的网站；搜索参数：屏蔽的域名、国家
        prompt = fake.calls[0].user
        self.assertIn("decathlon", prompt)
        self.assertIn("campingwelt.de", prompt)
        self.assertIn("argos.co.uk", fake.search_options[0].blocked_domains)
        self.assertEqual(fake.search_options[0].country, "DE")

    def test_an_email_counts_only_when_the_website_has_it(self):
        """考试查出来的：它按“info@域名”猜，官网上写的却是别的邮箱。"""
        page = "<html><body><p>Camping chairs since 1990.</p>{}</body></html>".format
        cases = (("gartenwelt.de", "einkauf@gartenwelt.de", {"https://gartenwelt.de/": page("einkauf@gartenwelt.de")}, "einkauf@gartenwelt.de", True),  # 首页就有
                 ("zelthaus.de", "info@zelthaus.de", {"https://zelthaus.de/": page("kontakt@zelthaus.de")}, "kontakt@zelthaus.de", False),  # 猜错了，用官网上的
                 ("campshop.de", "info@campshop.de", {"https://campshop.de/": page(""), "https://campshop.de/de/service/kontakt": page("info [at] campshop.de")}, "info@campshop.de", True),  # 在它搜的时候看过的那页
                 ("leer.de", "info@leer.de", {"https://leer.de/": page("")}, "", False),  # 官网上没有
                 ("zu.de", "info@zu.de", {}, "", False))  # 官网打不开，核不了
        run, _ = self.run_search([company(domain, domain, email=email) for domain, email, *_ in cases], [url for row in cases for url in (f"https://{row[0]}/", f"https://{row[0]}/de/service/kontakt")])
        for domain, email, pages, kept, confirmed in cases:
            with self.subTest(domain):
                lead = LeadCompany.objects.get(website_domain=domain)
                verification.verify_company(lead, fetcher=FakePageFetcher(pages), llm=FakeLLMClient(), pause=0, email_lookup=lambda domain: "MX")
                self.assertEqual("".join(lead.contacts.values_list("email", flat=True)), kept)
                self.assertEqual(run.candidates.get(company=lead).public_email, email if confirmed else "")  # 没核到的，搜索结果里也不留
        run.refresh_from_db()
        self.assertEqual(run.counts["contacts"], 3)

    def test_emails_taken_before_the_check_are_gone_over(self):
        rows = (("gut.de", "info@gut.de", "Schreiben Sie an info@gut.de"), ("anders.de", "info@anders.de", "verkauf@anders.de"), ("leer.de", "info@leer.de", ""))
        run, _ = self.run_search([company(domain, domain, email=email) for domain, email, _ in rows], [f"https://{domain}/" for domain, *_ in rows])
        for domain, email, _ in rows:
            LeadContact.objects.create(company=LeadCompany.objects.get(website_domain=domain), email=email, email_status="VALID")
        pages = FakePageFetcher({f"https://{domain}/": f"<p>{text}</p>" for domain, _, text in rows})
        since, said = (run.created_at - timedelta(minutes=1)).isoformat(), StringIO()
        with patch("apps.outreach.management.commands.recheck_search_emails.get_page_fetcher", return_value=pages), patch("apps.outreach.verification.time.sleep"):
            call_command("recheck_search_emails", since=since, stdout=said)
            self.assertEqual(set(LeadContact.objects.values_list("email_status", flat=True)), {"VALID"})  # 默认只看
            self.assertIn("只看没改", said.getvalue())
            call_command("recheck_search_emails", "--apply", since=since, stdout=said)
        found = {item.email: (item.email_status, item.email_check_detail) for item in LeadContact.objects.all()}
        self.assertEqual(found["info@gut.de"][0], "VALID")
        self.assertEqual(found["info@anders.de"], ("RISKY", "AI 搜到的邮箱，官网上没核到，发之前核实；官网上写的是 verkauf@anders.de"))
        self.assertEqual(found["info@leer.de"], ("RISKY", "AI 搜到的邮箱，官网上没核到，发之前核实"))

    def test_an_unconfirmed_email_goes_last(self):
        """官网上没核到的：写信挑人排最后；也不算“已经有邮箱”，官网上真的那个照样加进来。"""
        lead = LeadCompany.objects.create(name="Anders", website_url="https://anders.de", country_code="DE")
        guessed = LeadContact.objects.create(company=lead, email="info@anders.de", email_status="RISKY", email_verified_by=SITE_CHECK, is_decision_maker=True)
        self.assertEqual(generation_queue.best_contact_per_company([guessed]), [guessed])  # 只有它时还是它
        self.assertTrue(verification._add_site_email(lead, ["verkauf@anders.de"], "https://anders.de/kontakt"))
        real = LeadContact.objects.get(email="verkauf@anders.de")
        self.assertEqual(generation_queue.best_contact_per_company([guessed, real]), [real])
        self.assertFalse(verification._add_site_email(lead, ["zwei@anders.de"], "https://anders.de/"))  # 已经有真的了

    def test_going_over_leaves_other_verdicts_alone(self):
        """找联系人时验证过能收信的、已经判了收不到的，官网上没有也不改。"""
        rows = (("a.de", "VALID", "xfindly_mcp"), ("b.de", "INVALID", ""), ("c.de", "RISKY", ""))
        run, _ = self.run_search([company(domain, domain, email=f"info@{domain}") for domain, *_ in rows], [f"https://{domain}/" for domain, *_ in rows])
        for domain, status, by in rows:
            LeadContact.objects.create(company=LeadCompany.objects.get(website_domain=domain), email=f"info@{domain}", email_status=status, email_verified_by=by, email_check_detail="原来的结论")
        with patch("apps.outreach.management.commands.recheck_search_emails.get_page_fetcher", return_value=FakePageFetcher({})), patch("apps.outreach.verification.time.sleep"):
            call_command("recheck_search_emails", "--apply", since=(run.created_at - timedelta(minutes=1)).isoformat(), stdout=StringIO())
        self.assertEqual({(item.email_status, item.email_check_detail) for item in LeadContact.objects.filter(company__website_domain__in=["a.de", "b.de", "c.de"])},
                         {(status, "原来的结论") for _, status, _ in rows})

    def test_lookalike_search(self):
        self.existing.product_categories = ["camping chairs"]
        self.existing.grade_reason = "德国露营用品进口商，有线上店。"
        self.existing.save()
        other = LeadCompany.objects.create(name="Outdoor AT", website_url="https://outdoor-at.at", country_code="AT")
        with self.assertRaises(Exception):
            search.queue_lookalike(seed_ids=[self.existing.pk, other.pk], employee=self.employee)  # 两国参考：要选国家
        run = search.queue_lookalike(seed_ids=[self.existing.pk], dimensions=["products", "bogus"], employee=self.employee)
        self.assertEqual((run.kind, run.market, run.dimensions), ("LOOKALIKE", "DE", ["products"]))
        self.assertEqual(run.seeds[0]["domain"], "campingwelt.de")
        fake = FakeLLMClient({"outreach.search": {"companies": [company("Campingwelt", "campingwelt.de"),
                                                                company("Zeltland", "zeltland.de")], "notes_zh": ""}})
        fake.search_sources = ["https://campingwelt.de/", "https://zeltland.de/"]
        run = search.execute(search.claim_next(timezone.now()), llm=logged(fake))
        prompt = fake.calls[0].user
        self.assertIn("similar to these reference customers", prompt)
        self.assertIn("Campingwelt GmbH", prompt)
        self.assertIn("德国露营用品进口商", prompt)
        self.assertIn("similar product range", prompt)
        self.assertNotIn("same kind of business", prompt)
        self.assertEqual(run.counts["CREATED"], 1)
        self.assertEqual(run.candidates.get(domain="campingwelt.de").result, "DUPLICATE")
        new = LeadCompany.objects.get(website_domain="zeltland.de")
        self.assertIn("找同类：参考 Campingwelt GmbH", new.notes)
        # 找同类不占「品类 × 市场」的轮换
        self.assertEqual(search._recent_combos(SearchSettings.load(), timezone.now()), set())

    def test_export_run(self):
        from io import BytesIO

        from openpyxl import load_workbook

        run, _ = self.run_search([company("Gartenwelt", "gartenwelt.de", email="info@gartenwelt.de"),
                                  company("Campingwelt", "campingwelt.de")],
                                 ["https://gartenwelt.de/", "https://campingwelt.de/"])
        garten = LeadCompany.objects.get(website_domain="gartenwelt.de")
        LeadContact.objects.create(company=LeadCompany.objects.get(website_domain="gartenwelt.de"), email="info@gartenwelt.de")
        LeadContact.objects.create(company=garten, email="anna@gartenwelt.de", full_name="Anna", title="Einkauf",
                                   is_decision_maker=True, linkedin_url="https://linkedin.com/in/anna")
        rows = list(load_workbook(BytesIO(search.export_run(run))).active.iter_rows(values_only=True))
        self.assertEqual(rows[0], tuple(search.EXPORT_HEADERS))
        self.assertEqual(rows[1][:3], ("Gartenwelt", "https://gartenwelt.de/", "DE"))
        self.assertEqual(rows[1][9:12], ("Anna", "Einkauf", "anna@gartenwelt.de"))
        self.assertEqual(rows[2][0], None)  # 第二个联系人：公司信息不重复
        self.assertEqual(rows[2][11], "info@gartenwelt.de")
        self.assertEqual((rows[3][0], rows[3][5]), ("Campingwelt", "已有"))

    def test_an_empty_answer_from_deepseek_is_tried_once_more(self):
        """上线后第一次搜索：它看到几个名字没核实就交了白卷，同样的条件再搜能找到二十多家。"""
        AISettings.load()
        AISettings.objects.update(search_provider="deepseek")
        found = {"companies": [company("Gartenwelt", "https://gartenwelt.de")], "notes_zh": ""}
        for answers, stored, times in (([{"companies": [], "notes_zh": "没有核实到"}, found], 1, 2), ([{"companies": [], "notes_zh": "真没有"}] * 2, 0, 2), ([found], 0, 1)):
            with self.subTest(times=times, stored=stored), patch("apps.outreach.search._ai_ready", return_value=(True, "")):
                left = iter(answers)
                fake = FakeLLMClient({"outreach.search": lambda request: next(left)})
                run = SearchRun.objects.create(channel=self.channel, market="DE", product="camping chair", started_at=timezone.now())
                run = search.execute(run, llm=LoggedLLMClient(fake, "deepseek", cost=lambda *args: Decimal("0.05")))
                asked = [call.user for call in fake.calls if call.task == "outreach.search"]
                self.assertEqual((run.status, run.counts["CREATED"], len(asked), run.search_calls, run.cost_usd), ("DONE", stored, times, times, Decimal("0.05") * times))
                self.assertEqual("An earlier attempt" in asked[-1], times == 2)
        AISettings.objects.update(search_provider="openai")
        fake = FakeLLMClient({"outreach.search": {"companies": [], "notes_zh": ""}})
        with patch("apps.outreach.search._ai_ready", return_value=(True, "")):
            search.execute(SearchRun.objects.create(channel=self.channel, market="DE", product="camping chair"), llm=logged(fake))
        self.assertEqual(sum(call.task == "outreach.search" for call in fake.calls), 1)  # OpenAI 照旧，按次收钱的不多搜

    def test_quota_error_pauses_channel(self):
        def broke(_):
            raise LLMError("QUOTA_EXCEEDED", "OpenAI 额度已用完")
        search.queue_search(market="DE", product="camping chair", employee=self.employee)
        run = search.execute(search.claim_next(timezone.now()), llm=logged(FakeLLMClient({"outreach.search": broke})))
        self.assertEqual(run.status, "FAILED")
        self.channel.refresh_from_db()
        self.assertIsNotNone(self.channel.paused_at)
        self.assertEqual(search.channel_state(self.channel)[0], "PAUSED")
        with self.assertRaises(Exception):
            search.queue_search(market="DE", product="camping chair", employee=self.employee)

    def test_daily_limit_skips(self):
        self.channel.daily_limit = 2
        self.channel.save()
        LLMCallLog.objects.create(provider="fake", task="outreach.search", succeeded=True, search_calls=2)
        self.assertEqual(search.channel_state(self.channel), ("LIMIT", "今天的搜索次数已用完"))
        run = SearchRun.objects.create(channel=self.channel, market="DE", product="camping chair")
        self.assertEqual(search.execute(run, llm=logged(FakeLLMClient())).status, "SKIPPED")

    def test_auto_schedule_rotates_and_respects_limits(self):
        config = SearchSettings.load()
        config.markets, config.products, config.buyer_types = ["DE", "GB"], ["camping chair"], ["importer"]
        config.auto_enabled, config.auto_searches_per_day = True, 2
        config.save()
        first = search.schedule_auto()
        self.assertEqual((first.market, first.product, first.trigger), ("DE", "camping chair", SearchTrigger.AUTO))
        self.assertIsNone(search.schedule_auto())  # 前一次还没搜完
        first.status = "DONE"
        first.save()
        second = search.schedule_auto()
        self.assertEqual(second.market, "GB")
        second.status = "DONE"
        second.save()
        self.assertIsNone(search.schedule_auto())  # 今天的 2 次用完，组合也都搜过
        SearchRun.objects.update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(search.next_combo(config), ("DE", "camping chair", "importer"))  # 过了 30 天可以再搜

    def test_import_source_channel(self):
        xfindly = SearchChannel.objects.get(code="xfindly")
        batch = self.batch([["Patio Pro", "patiopro.example", "US", "", "", "", "", ""]])
        batch = imports.update_batch(batch=batch, source_channel=xfindly)
        imports.confirm_batch(batch=batch)
        self.assertEqual(LeadCompany.objects.get(name="Patio Pro").source_channel, xfindly)
        with self.assertRaises(Exception):
            imports.update_batch(batch=self.batch([["X", "", "US", "", "", "", "", ""]]), source_channel=self.channel)


@override_settings(OUTREACH_ENVIRONMENT="development")
class SearchApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username=f"search_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=self.user, employee_code=f"S{uuid4().hex[:5].upper()}", display_name="搜索员")
        grant(self.user, "outreach.view_searchsettings", "outreach.change_searchsettings", "outreach.add_searchrun",
              "outreach.view_leadcompany")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}

    def call(self, method, path, data=None, etag=None):
        headers = dict(self.headers, **({"HTTP_IF_MATCH": etag} if etag else {}))
        return getattr(self.client, method)(path, data or {}, format="json", **headers)

    def test_page_settings_channels_and_runs(self):
        page = self.client.get(f"{BASE}/search/")
        self.assertEqual(page.status_code, 200, page.data)
        data = page.data["data"]
        channels = {c["code"]: c for c in data["channels"]}
        self.assertEqual(channels["openai_web"]["state"], "DISABLED")
        self.assertTrue(channels["openai_web"]["automated"])
        self.assertEqual(channels["xfindly"]["state"], "LINK")
        self.assertIn("US", data["settings"]["markets"])
        self.assertEqual(data["next_auto"]["product"], "camping chair")

        bad = self.call("patch", f"{BASE}/search/settings/", {"markets": ["Atlantis"]}, page["ETag"])
        self.assertEqual(bad.status_code, 400)
        ok = self.call("patch", f"{BASE}/search/settings/",
                       {"markets": ["Deutschland", "de", "Japan"], "exclude_domains": ["https://www.Costco.com/", "ikea"],
                        "auto_enabled": True}, page["ETag"])
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.data["data"]["settings"]["markets"], ["DE", "JP"])
        self.assertEqual(ok.data["data"]["settings"]["exclude_domains"], ["costco.com", "ikea"])
        stale = self.call("patch", f"{BASE}/search/settings/", {"auto_enabled": False}, page["ETag"])
        self.assertEqual(stale.status_code, 412)

        openai = {c["code"]: c for c in ok.data["data"]["channels"]}["openai_web"]
        no_run = self.call("post", f"{BASE}/search/runs/", {"markets": ["DE"], "products": ["camping chair"]})
        self.assertEqual(no_run.status_code, 400)  # 渠道没启用
        enabled = self.call("patch", f"{BASE}/search/channels/{openai['id']}/", {"is_enabled": True, "daily_limit": 20},
                            openai["version"])
        self.assertEqual(enabled.status_code, 200, enabled.data)
        openai = {c["code"]: c for c in enabled.data["data"]["channels"]}["openai_web"]
        self.assertEqual((openai["state"], openai["daily_limit"]), ("READY", 20))
        renamed = self.call("patch", f"{BASE}/search/channels/{openai['id']}/", {"name": "x"}, openai["version"])
        self.assertEqual(renamed.status_code, 400)

        run = self.call("post", f"{BASE}/search/runs/", {"markets": ["Germany"], "products": ["beach chair"], "buyer_types": ["importer"]})
        self.assertEqual(run.status_code, 201, run.data)
        self.assertEqual((run.data["data"][0]["market"], run.data["data"][0]["status"]), ("DE", "QUEUED"))
        detail = self.client.get(f"{BASE}/search/runs/{run.data['data'][0]['id']}/")
        self.assertEqual((detail.status_code, detail.data["data"]["candidates"]), (200, []))

        created = self.call("post", f"{BASE}/search/channels/", {"name": "广交会名单", "kind": "IMPORT"})
        self.assertEqual(created.status_code, 201, created.data)
        custom = {c["name"]: c for c in created.data["data"]["channels"]}["广交会名单"]
        self.assertEqual((custom["is_enabled"], custom["is_builtin"]), (True, False))
        builtin = {c["code"]: c for c in created.data["data"]["channels"]}["xfindly"]
        self.assertEqual(self.call("delete", f"{BASE}/search/channels/{builtin['id']}/").status_code, 400)
        deleted = self.call("delete", f"{BASE}/search/channels/{custom['id']}/")
        self.assertEqual(deleted.status_code, 200)
        self.assertNotIn("广交会名单", [c["name"] for c in deleted.data["data"]["channels"]])

    def test_company_source_filter(self):
        xfindly = SearchChannel.objects.get(code="xfindly")
        LeadCompany.objects.create(name="From XFindly", country_code="US", source_channel=xfindly, owner_employee=self.employee)
        LeadCompany.objects.create(name="Other", country_code="US", owner_employee=self.employee)
        listed = self.client.get(f"{BASE}/companies/", {"source_channel": str(xfindly.pk)})
        self.assertEqual(listed.status_code, 200, listed.data)
        rows = listed.data["data"] if isinstance(listed.data.get("data"), list) else listed.data["results"]
        self.assertEqual([(r["name"], r["source_channel_name"]) for r in rows], [("From XFindly", "XFindly")])

    def test_lookalike_and_download_api(self):
        channel = SearchChannel.objects.get(code="openai_web")
        channel.is_enabled = True
        channel.save()
        seed = LeadCompany.objects.create(name="Seed GmbH", website_url="https://seed.de", country_code="DE",
                                          owner_employee=self.employee)
        page = self.client.get(f"{BASE}/search/").data["data"]
        self.assertEqual(page["options"]["lookalike_default"], ["products", "company_type", "channel"])
        bad = self.call("post", f"{BASE}/search/lookalike/", {"seed_ids": []})
        self.assertEqual(bad.status_code, 400)
        created = self.call("post", f"{BASE}/search/lookalike/", {"seed_ids": [str(seed.pk)], "market": "Austria"})
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual((created.data["data"]["kind"], created.data["data"]["market"]), ("LOOKALIKE", "AT"))
        download = self.client.get(f"{BASE}/search/runs/{created.data['data']['id']}/download/")
        self.assertEqual(download.status_code, 200)
        self.assertIn("filename*=UTF-8''", download["Content-Disposition"])
        self.assertTrue(download.content.startswith(b"PK"))

    def test_permissions(self):
        other = get_user_model().objects.create_user(username=f"nosearch_{uuid4().hex[:6]}")
        Employee.objects.create(user=other, employee_code=f"N{uuid4().hex[:5].upper()}", display_name="无权")
        client = APIClient()
        client.force_login(other)
        self.assertEqual(client.get(f"{BASE}/search/").status_code, 403)


@override_settings(OUTREACH_ENVIRONMENT="development")
class MultiSelectSearchTests(APITestCase):
    """搜索可以多选国家、品类、买家类型，填找几家；每个国家搜一次；下拉选项中英文。"""

    def setUp(self):
        user = get_user_model().objects.create_user(username=f"multi_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=user, employee_code=f"M{uuid4().hex[:5].upper()}", display_name="业务")
        grant(user, "outreach.view_searchsettings", "outreach.add_searchrun")
        self.client.force_login(user)
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        config = SearchSettings.load()
        config.companies_per_search, config.max_markets_per_search = 15, 3
        config.save()

    def post(self, payload):
        return self.client.post(f"{BASE}/search/runs/", payload, format="json")

    def test_one_run_per_country_with_count(self):
        response = self.post({"markets": ["Germany", "JP", "德国"], "products": ["camping chair", "Beach chair", "camping chair"],
                              "buyer_types": ["importer", "outdoor brand"], "count": 12})
        self.assertEqual(response.status_code, 201, response.data)
        rows = response.data["data"]
        self.assertEqual([row["market"] for row in rows], ["DE", "JP"])
        self.assertEqual({(row["product"], row["buyer_type"], row["target_count"]) for row in rows},
                         {("camping chair, Beach chair", "importer, outdoor brand", 12)})
        run = SearchRun.objects.get(pk=rows[0]["id"])
        prompt = search._prompt(run, SearchSettings.load())
        self.assertIn("Find up to 12 companies in country DE", prompt)
        self.assertIn("any of these kinds of buyer (importer, outdoor brand) selling camping chair, Beach chair", prompt)

    def test_limits(self):
        too_many = self.post({"markets": ["DE", "FR", "IT", "ES"], "products": ["tent"]})
        self.assertEqual(too_many.status_code, 400)
        self.assertIn("最多选 3 个国家", str(too_many.data))
        over = self.post({"markets": ["DE"], "products": ["tent"], "count": 16})
        self.assertEqual(over.status_code, 400)
        self.assertIn("最多找 15 家", str(over.data))
        default = self.post({"markets": ["DE"], "products": ["tent"]})
        run = SearchRun.objects.get(pk=default.data["data"][0]["id"])
        self.assertIn("Find up to 15 companies", search._prompt(run, SearchSettings.load()))
        self.assertEqual(self.post({"markets": ["Narnia"], "products": ["tent"]}).status_code, 400)

    def test_options_are_bilingual(self):
        options = self.client.get(f"{BASE}/search/").data["data"]["options"]
        countries = {item["value"]: item for item in options["countries"]}
        self.assertEqual((countries["DE"]["en"], countries["DE"]["zh"]), ("Germany", "德国"))
        self.assertGreater(len(countries), 100)
        products = {item["value"]: item["zh"] for item in options["products"]}
        for word in ("camping chair", "beach chair", "folding chair", "camping bed", "folding bed", "folding table", "tent",
                     "gazebo", "garden umbrella", "folding wagon"):
            self.assertIn(word, products)
        self.assertEqual(products["camping cot"], "行军床")
        self.assertIn("importer", {item["value"] for item in options["buyer_types"]})
