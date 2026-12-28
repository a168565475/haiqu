import csv
import io
import struct
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer.models import Suppression
from apps.organizations.models import Employee
from apps.outreach import emailcheck, generation_queue, imports, scoring, verification
from apps.outreach.countries import country_code
from apps.outreach.models import Evidence, LeadCompany, LeadContact, ResearchCard, Sequence, TemplateSet
from apps.outreach.providers.base import ProviderError
from apps.outreach.providers.fake import FakePageFetcher
from apps.outreach.providers.web import check_url_allowed, html_to_text

from .test_api import grant
from .test_sequences import BASE, fake_llm

HEADERS = ["Company Name", "Website", "Country", "First Name", "Last Name", "Job Title", "Email", "Notes"]


def xlsx(rows, headers=HEADERS) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(["Exported from XFindly 2026-12-01"])  # 表头前的说明行
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def csv_bytes(rows, headers=("公司名", "官网", "国家", "联系人", "邮箱"), delimiter=";") -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter)
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode("gb18030")


class ParseTests(SimpleTestCase):
    def test_country_and_names(self):
        self.assertEqual([country_code(v) for v in ["Germany", "德国", "de", "UK", "U.S.A.", "Atlantis", "", "欧洲"]],
                         ["DE", "DE", "DE", "GB", "US", "", "", ""])
        self.assertEqual(imports.loose_name("Gartenwelt Müller GmbH & Co. KG"), imports.loose_name("gartenwelt müller"))
        self.assertEqual(imports.loose_name("Casa Giardino S.r.l."), "casagiardino")
        self.assertNotEqual(imports.loose_name("Nordic Patio"), imports.loose_name("Nordic Garden"))

    def test_xlsx_and_csv_headers(self):
        headers, rows = imports.parse_file("list.xlsx", xlsx([["A GmbH", "a.de", "Germany", "Anna", "Lind", "Buyer", "anna@a.de", ""]]))
        self.assertEqual(headers[:3], ["Company Name", "Website", "Country"])
        mapping = imports.guess_mapping(headers)
        self.assertEqual({k: mapping.get(k) for k in ("company_name", "website", "country", "first_name", "last_name", "title", "email")},
                         {"company_name": 0, "website": 1, "country": 2, "first_name": 3, "last_name": 4, "title": 5, "email": 6})
        headers, rows = imports.parse_file("名单.csv", csv_bytes([["卡萨花园", "casa.it", "意大利", "Marco", "m@casa.it"]]))
        self.assertEqual((imports.guess_mapping(headers)["email"], rows[0][2]), (4, "意大利"))
        with self.assertRaises(ValidationError):
            imports.parse_file("old.xls", b"x")
        with self.assertRaises(ValidationError):
            imports.parse_file("big.csv", b"a,b\n" + b"x,y\n" * (imports.MAX_ROWS + 1))

    def test_html_text(self):
        title, description, text, links = html_to_text(
            "<html><head><title>T</title><meta name='description' content='D'><script>bad()</script></head>"
            "<body><p>Hello <b>world</b></p><a href='/about'>About</a></body></html>")
        self.assertEqual((title, description), ("T", "D"))
        self.assertIn("Hello world", text)
        self.assertNotIn("bad()", text)
        self.assertEqual(links, [("/about", "About")])


class WebGateTests(SimpleTestCase):
    @override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_WEB_HOSTS=["*.test"])
    def test_dev_only_test_sites(self):
        check_url_allowed("http://nordic-patio.test/")
        for url in ("https://www.google.com/", "ftp://a.test/", "http://test/"):
            with self.assertRaises(ProviderError):
                check_url_allowed(url)

    @override_settings(OUTREACH_ENVIRONMENT="production")
    def test_production_blocks_private_addresses(self):
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.5", 443))]):
            with self.assertRaises(ProviderError) as caught:
                check_url_allowed("https://intranet.example.com/")
        self.assertEqual(caught.exception.code, "PRIVATE_ADDRESS")
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
            check_url_allowed("https://example.com/")


class EmailCheckTests(SimpleTestCase):
    @override_settings(OUTREACH_ENVIRONMENT="production")
    def test_rules(self):
        lookup = {"good.com": "MX", "aonly.com": "A_ONLY", "gone.com": "NXDOMAIN", "nomail.com": "NONE", "slow.com": "UNKNOWN"}.get
        cases = {"anna@good.com": ("UNVERIFIED", False), "info@good.com": ("UNVERIFIED", True), "x@aonly.com": ("RISKY", False),
                 "x@gone.com": ("INVALID", False), "x@nomail.com": ("INVALID", False), "x@slow.com": ("UNVERIFIED", False),
                 "x@mailinator.com": ("INVALID", False), "not an email": ("INVALID", False)}
        for email, expected in cases.items():
            result = emailcheck.check_email(email, lookup=lookup)
            self.assertEqual((result.status, result.generic), expected, email)

    @override_settings(OUTREACH_ENVIRONMENT="development")
    def test_test_domains_skipped_in_dev(self):
        self.assertEqual(emailcheck.check_email("a@nordic-patio.test", lookup=None).detail, "测试域名，不查")

    def test_null_mx_parsing(self):
        question = b"\x07example\x03com\x00" + struct.pack(">HH", 15, 1)
        header = struct.pack(">HHHHHH", 1, 0x8180, 1, 1, 0, 0)
        answer = b"\xc0\x0c" + struct.pack(">HHIH", 15, 1, 300, 3) + b"\x00\x00\x00"
        self.assertTrue(emailcheck._null_mx(header + question + answer))
        real = b"\xc0\x0c" + struct.pack(">HHIH", 15, 1, 300, 9) + b"\x00\x0a\x02mx\xc0\x0c"
        self.assertFalse(emailcheck._null_mx(header + question + real))


class Base:
    def make_people(self):
        user = get_user_model().objects.create_user(username=f"imp_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=user, employee_code=f"IMP{uuid4().hex[:4].upper()}", display_name="导入员")
        self.user = user
        grant(user, "outreach.review_all_sequences")  # 导入员看得到全部公司（能并入已有公司）

    def batch(self, rows, decisions=None, **kwargs):
        batch = imports.create_batch(file_name="list.xlsx", data=xlsx(rows, **kwargs), actor_employee=self.employee,
                                     owner_employee=None)
        if decisions:
            batch = imports.update_batch(batch=batch, decisions=decisions)
        return batch


@override_settings(OUTREACH_ENVIRONMENT="development")
class ImportFlowTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        LeadCompany.objects.create(name="Nordic Patio AB", website_url="https://nordicpatio.example", country_code="SE")
        self.casa = LeadCompany.objects.create(name="Casa Giardino SRL", country_code="IT")

    @patch("apps.outreach.verification.request_verification")
    def test_preview_and_confirm(self, queued):
        rows = [
            ["Nordic Patio", "www.nordicpatio.example/shop", "Sweden", "Erik", "Berg", "CEO", "erik@nordicpatio.example", ""],
            ["Casa Giardino S.r.l.", "", "Italy", "Marco", "Rossi", "", "marco@casagiardino.example", ""],
            ["Gartenwelt Müller GmbH", "gartenwelt.example", "Deutschland", "Eva", "Klein", "Einkauf", "eva@gartenwelt.example", "Messe"],
            ["Gartenwelt Müller GmbH", "https://gartenwelt.example", "DE", "Jan", "Roth", "", "bad-email", ""],
            ["", "nameless.example", "DE", "", "", "", "x@nameless.example", ""],
            ["Patio Pro LLC", "patiopro.example", "Atlantis", "", "", "", "sarah@patiopro.example", ""],
        ]
        Suppression.objects.create(email="sarah@patiopro.example", reason="UNSUBSCRIBE")
        batch = self.batch(rows)
        counts = batch.analysis["counts"]
        self.assertEqual((counts["rows"], counts["problem_rows"], counts["existing"], counts["suspect"], counts["new"]),
                         (6, 1, 1, 1, 2))
        self.assertFalse(batch.analysis["ready"])
        groups = {g["company_name"]: g for g in batch.analysis["groups"]}
        self.assertEqual(groups["Nordic Patio"]["match_kind"], "DOMAIN")
        self.assertEqual((groups["Casa Giardino S.r.l."]["match_kind"], groups["Casa Giardino S.r.l."]["match_company_id"]),
                         ("SUSPECT", str(self.casa.pk)))
        self.assertEqual(len(groups["Gartenwelt Müller GmbH"]["row_indexes"]), 2)
        warnings = {row["index"]: row["warnings"] for row in batch.analysis["rows"]}
        self.assertIn("邮箱格式不对，不导入这个邮箱", warnings[3])
        self.assertIn("国家认不出：Atlantis", warnings[5])
        self.assertTrue(any("禁止发送" in w for w in warnings[5]))
        with self.assertRaises(ValidationError):  # 疑似重复没选
            imports.confirm_batch(batch=batch)

        batch = imports.update_batch(batch=batch, decisions={str(groups["Casa Giardino S.r.l."]["index"]): "MERGE"})
        batch = imports.confirm_batch(batch=batch)
        self.assertEqual(batch.status, "IMPORTED")
        self.assertEqual({k: batch.result[k] for k in ("companies_created", "companies_merged", "contacts_created")},
                         {"companies_created": 2, "companies_merged": 2, "contacts_created": 5})
        garten = LeadCompany.objects.get(name="Gartenwelt Müller GmbH")
        self.assertEqual((garten.country_code, garten.website_domain, garten.import_batch, garten.source_system),
                         ("DE", "gartenwelt.example", batch, "import"))
        self.assertIn("Messe", garten.notes)
        self.assertEqual(sorted(garten.contacts.values_list("full_name", flat=True)), ["Eva Klein", "Jan Roth"])
        self.assertEqual(self.casa.contacts.get().email, "marco@casagiardino.example")
        self.assertEqual(LeadCompany.objects.filter(name__icontains="Nordic").count(), 1)
        self.assertEqual(len(queued.call_args.kwargs["company_ids"]), 4)  # 新建的 + 加了联系人的
        with self.assertRaises(ValidationError):
            imports.confirm_batch(batch=batch)

        # 同一份再导一次：全部是已有，不会多出公司和联系人
        again = self.batch(rows, decisions={str(groups["Casa Giardino S.r.l."]["index"]): "MERGE"})
        self.assertEqual(again.analysis["counts"]["new"], 0)
        again = imports.confirm_batch(batch=again)
        self.assertEqual((again.result["companies_created"], again.result["contacts_created"]), (0, 0))
        self.assertEqual(LeadCompany.objects.count(), 4)

    @patch("apps.outreach.verification.request_verification")
    def test_chinese_headers_from_sales_lists(self, _):
        headers = ["公司名称", "公司类型", "品牌", "国家/地区", "主营产品", "官网", "采购/产品经理姓名", "推荐联系人姓名",
                   "公开邮箱/商务入口", "公开电话", "未命名列"]
        mapping = imports.guess_mapping(headers)
        self.assertEqual({field: headers[index] for field, index in mapping.items()}, {
            "company_name": "公司名称", "company_type": "公司类型", "brand": "品牌", "country": "国家/地区",
            "products": "主营产品", "website": "官网", "contact_name": "采购/产品经理姓名", "email": "公开邮箱/商务入口",
            "phone": "公开电话"})
        rows = [["Gartenwelt GmbH", "进口商/批发", "GardenJoy", "德国", "折叠椅、野餐桌；遮阳伞", "gartenwelt.example",
                 "Eva Klein", "", "eva@gartenwelt.example", "+49 30 1234", ""]]
        batch = imports.confirm_batch(batch=self.batch(rows, headers=headers))
        company = LeadCompany.objects.get(pk=batch.result["created_ids"][0])
        self.assertEqual((company.company_type, company.product_categories, company.country_code),
                         ("IMPORTER", ["折叠椅", "野餐桌", "遮阳伞"], "DE"))
        self.assertIn("品牌：GardenJoy", company.notes)
        self.assertEqual(company.contacts.get().full_name, "Eva Klein")
        self.assertEqual([imports.company_type_code(v) for v in ("Amazon 卖家", "连锁超市", "Brand", "外贸公司", "")],
                         ["ECOMMERCE", "RETAILER", "BRAND", "OTHER", ""])

    @patch("apps.outreach.verification.request_verification")
    def test_new_and_skip_decisions_and_cancel(self, _):
        rows = [["Casa Giardino", "", "IT", "", "", "", "", ""]]
        batch = self.batch(rows)
        index = str(batch.analysis["groups"][0]["index"])
        new = imports.confirm_batch(batch=imports.update_batch(batch=batch, decisions={index: "NEW"}))
        self.assertEqual(new.result["companies_created"], 1)
        skipped = self.batch(rows, decisions={index: "SKIP"})
        self.assertEqual(skipped.analysis["counts"]["skipped"], 1)
        cancelled = imports.cancel_batch(batch=self.batch(rows))
        self.assertEqual((cancelled.status, cancelled.rows), ("CANCELLED", []))

    @patch("apps.outreach.verification.request_verification")
    def test_two_hundred_rows(self, _):
        # 150 家公司：前 50 家每家 2 个联系人（100 行），后 100 家 1 行；其中 1 家和已有公司同域名
        rows = []
        for i in range(150):
            for j in range(2 if i < 50 else 1):
                rows.append([f"Shop {i}", f"shop{i}.example", "DE", f"P{j}", "X", "", f"p{j}@shop{i}.example", ""])
        rows[0][1] = rows[1][1] = "nordicpatio.example"
        self.assertEqual(len(rows), 200)
        batch = self.batch(rows)
        counts = batch.analysis["counts"]
        self.assertEqual((counts["rows"], counts["new"], counts["existing"], counts["contacts_new"]), (200, 149, 1, 200))
        imports.confirm_batch(batch=batch)
        self.assertEqual(LeadCompany.objects.count(), 2 + 149)
        self.assertEqual(LeadContact.objects.count(), 200)
        again = imports.confirm_batch(batch=self.batch(rows))
        self.assertEqual((again.result["companies_created"], again.result["contacts_created"]), (0, 0))
        self.assertEqual(LeadCompany.objects.count(), 151)

    def test_mapping_change(self):
        batch = self.batch([["A", "a.example", "DE", "", "", "", "", ""]])
        with self.assertRaises(ValidationError):
            imports.update_batch(batch=batch, mapping={"company_name": 0, "website": 0})
        other_site = self.batch([["Nordic Patio AB", "nordicpatio.se", "SE", "", "", "", "", ""]])
        self.assertEqual(other_site.analysis["groups"][0]["match_kind"], "SUSPECT")
        batch = imports.update_batch(batch=batch, mapping={"website": 1})
        self.assertEqual((batch.analysis["ready"], batch.analysis["missing"]), (False, ["company_name"]))


SITE = {
    "https://shop.test": "<title>Nordic Patio</title><p>Outdoor furniture and garden furniture. 42 stores in 6 countries.</p>"
                         "<a href='/about-us'>About us</a><a href='/outdoor-furniture'>Outdoor furniture</a>"
                         "<a href='https://other.test/x'>Partner</a>",
    "https://shop.test/about-us": "<p>Family company since 1998, own brand.</p>"
                                  "<a href='https://www.linkedin.com/company/nordic-patio/'>LinkedIn</a>",
    "https://shop.test/outdoor-furniture": "<p>Bistro sets, loungers, parasols.</p>",
    "https://soft.test": "<title>Softwarehaus</title><p>" + "ERP software for accounting and payroll. " * 20 + "</p>",
}
VERDICT = {"website_matches_company": "yes", "sells_outdoor_furniture": "yes", "company_type": "RETAILER",
           "product_categories": ["bistro sets", "loungers"], "scale_signals": ["42 stores"], "suggested_grade": "A",
           "reason_zh": "卖户外家具，42 家店 [E1]。", "evidence_ids": ["E1", "E9"],
           "scores": {key: {"points": 0, "evidence_ids": [], "reason_zh": "官网没有相关证据"} for key in scoring.AI_KEYS}
           | {"product_match": {"points": 18, "evidence_ids": ["E1"], "reason_zh": "卖休闲椅 [E1]"},
              "purchase_potential": {"points": 40, "evidence_ids": ["E2"], "reason_zh": "42 家店"},
              "margin": {"points": 7, "evidence_ids": ["E9"], "reason_zh": "引用了不存在的证据"}}}


@override_settings(OUTREACH_ENVIRONMENT="development")
class VerificationTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        self.company = LeadCompany.objects.create(name="Nordic Patio", website_url="shop.test", country_code="SE")
        LeadContact.objects.create(company=self.company, full_name="Anna", email="info@nordic-patio.test")

    def run_verify(self, llm=None, company=None):
        return verification.verify_company(company or self.company, fetcher=FakePageFetcher(SITE), llm=llm, pause=0,
                                           email_lookup=lambda d: "MX")

    def test_new_a_grade_gets_a_research_card_once(self):
        self.run_verify(FakeLLMClient({"outreach.verify": VERDICT | {"suggested_grade": "B"}}))
        self.assertFalse(ResearchCard.objects.exists())  # 只查 A 级
        self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))
        self.assertFalse(ResearchCard.objects.exists())  # 以前核验过的客户重新核验，不自动查
        LeadCompany.objects.filter(pk=self.company.pk).update(verified_at=None)
        with patch("apps.outreach.research_card.SearchSettings.load", side_effect=RuntimeError("boom")):
            self.assertEqual(self.run_verify(FakeLLMClient({"outreach.verify": VERDICT})).verify_status, "DONE")  # 排不上不影响核验
        LeadCompany.objects.filter(pk=self.company.pk).update(verified_at=None)
        self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))
        self.assertTrue(ResearchCard.objects.get(company=self.company).auto)

    def test_a_grade_queues_auto_xfindly_for_owner_with_daily_number(self):
        from apps.outreach import xfindly
        from apps.outreach.models import ContactLookup, SearchChannel, XfindlyAutoLimit

        SearchChannel.objects.filter(code=xfindly.CHANNEL_CODE).update(is_enabled=True)
        owner = Employee.objects.create(employee_code="AUTO_OWNER", display_name="业务丙")
        LeadCompany.objects.filter(pk=self.company.pk).update(owner_employee=owner)
        self.company.refresh_from_db()
        self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))  # 没设每天数量：不自动查
        self.assertFalse(ContactLookup.objects.exists())
        XfindlyAutoLimit.objects.create(employee=owner, daily_limit=3)
        company = self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))
        self.assertEqual(company.grade, "A")
        lookup = ContactLookup.objects.get()
        self.assertEqual((lookup.auto, lookup.requested_by_employee, lookup.domain, lookup.status),
                         (True, owner, company.website_domain, "QUEUED"))
        self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))  # 已经排过，重新核验不再排
        self.assertEqual(ContactLookup.objects.count(), 1)

    def test_ai_verdict_with_evidence(self):
        llm = FakeLLMClient({"outreach.verify": VERDICT})
        company = self.run_verify(llm)
        self.assertEqual((company.grade, company.grade_source, company.company_type, company.verify_status),
                         ("A", "AI", "RETAILER", "DONE"))
        self.assertEqual(company.product_categories, ["bistro sets", "loungers"])
        self.assertEqual(company.verify_result["evidence_ids"], ["E1"])  # 不存在的 E9 去掉
        score = company.verify_result["score"]
        dims = {dim["key"]: dim["points"] for dim in score["dims"]}
        self.assertEqual(dims["product_match"], 18)
        self.assertEqual(dims["purchase_potential"], 15)  # 超过满分的截到 15
        self.assertIsNone(dims["margin"])  # 证据编号不存在 → 证据不足
        self.assertIsNone(dims["repeat"])
        self.assertIsNone(dims["credit"])  # 官网看不出，待补充
        self.assertIsNone(dims["decision_maker"])  # 只有通用邮箱
        self.assertEqual(company.social_links, {"linkedin": {"url": "https://www.linkedin.com/company/nordic-patio",
                                                             "source": "官网"}})  # 关于我们页上的领英
        self.assertEqual(dims["strategic_market"], 5 if self.company.country_code in scoring.STRATEGIC_MARKETS else 0)
        self.assertEqual((company.score, company.score_max), (score["total"], score["assessed_max"]))
        self.assertEqual(score["total"], 18 + 15 + dims["strategic_market"])
        self.assertEqual(score["assessed_max"], 20 + 15 + 5)
        self.assertEqual(score["band"], "")  # 已评满分不到 70，不下等级
        self.assertNotIn("ai_scores", company.verify_result)
        self.assertEqual([p["url"] for p in company.verify_result["pages"]],
                         ["https://shop.test", "https://shop.test/about-us", "https://shop.test/outdoor-furniture"])
        self.assertEqual(Evidence.objects.filter(company=company, source_type="WEBSITE").count(), 3)
        self.assertNotIn("other.test", llm.calls[0].user)
        self.assertIn("B：卖户外家具", llm.calls[0].system)
        from apps.ai_gateway.models import AISettings

        AISettings.objects.update_or_create(singleton=True, defaults={"grading_rules": "只看是否卖遮阳伞"})
        self.run_verify(llm)
        self.assertIn("只看是否卖遮阳伞", llm.calls[-1].system)
        self.assertNotIn("B：卖户外家具", llm.calls[-1].system)
        contact = company.contacts.get()
        self.assertEqual((contact.email_status, contact.is_generic_email), ("VALID", True))
        # 再核验一次：证据更新而不是重复
        self.run_verify(llm)
        self.assertEqual(Evidence.objects.filter(company=company, source_type="WEBSITE").count(), 3)

    def test_rules_when_ai_fails_and_manual_grade_kept(self):
        company = self.run_verify(FakeLLMClient())  # 没预设 → AI 失败 → 规则
        self.assertEqual((company.grade, company.grade_source), ("A", "RULE"))
        self.assertIn("关键词规则", company.grade_reason)
        verification.set_grade(company=company, grade="C", reason="其实主要卖室内")
        company = self.run_verify(FakeLLMClient({"outreach.verify": VERDICT}))
        self.assertEqual((company.grade, company.grade_source, company.verify_result["suggested_grade"]), ("C", "MANUAL", "A"))
        company = verification.set_grade(company=company, grade="", reason="")
        self.assertEqual((company.grade, company.grade_source), ("A", "AI"))

        soft = LeadCompany.objects.create(name="Softwarehaus", website_url="https://soft.test")
        self.assertEqual(self.run_verify(FakeLLMClient(), soft).grade, "E")
        down = LeadCompany.objects.create(name="Down", website_url="https://down.test")
        down = self.run_verify(FakeLLMClient(), down)
        self.assertEqual((down.grade, down.verify_error), ("EXCLUDE", "网页不存在"))
        robots = LeadCompany.objects.create(name="Robots", website_url="https://robots.test")
        with patch.object(FakePageFetcher, "fetch", side_effect=ProviderError("ROBOTS_DISALLOWED", "robots")):
            robots = self.run_verify(FakeLLMClient(), robots)
        self.assertEqual(robots.grade, "D")
        none = self.run_verify(FakeLLMClient(), LeadCompany.objects.create(name="No site"))
        self.assertEqual(none.grade, "D")

    @override_settings(OUTREACH_VERIFY_PER_MINUTE=2)
    def test_queue_and_rate_limit(self):
        others = [LeadCompany.objects.create(name=f"C{i}", website_url=f"https://c{i}.test") for i in range(3)]
        now = timezone.now()
        self.assertEqual(verification.request_verification(company_ids=[c.pk for c in others], now=now), 3)
        first = verification.claim_next(now)
        second = verification.claim_next(now)
        self.assertEqual({first.pk, second.pk} <= {c.pk for c in others}, True)
        self.assertIsNone(verification.claim_next(now))  # 每分钟 2 家
        LeadCompany.objects.filter(pk__in=[first.pk, second.pk]).update(verify_status="DONE", verified_at=now)
        self.assertIsNone(verification.claim_next(now + timedelta(seconds=30)))
        self.assertIsNotNone(verification.claim_next(now + timedelta(minutes=2)))


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class LeadApiTests(APITestCase):
    def setUp(self):
        from django.core.management import call_command

        from apps.mailer.models import Mailbox, SecurityMode

        call_command("load_sample_templates", "--activate", stdout=open("/dev/null", "w"))
        self.user = get_user_model().objects.create_user(username="lead_api")
        self.employee = Employee.objects.create(user=self.user, employee_code="LEADAPI", display_name="业务甲", email="a@hitree.com")
        Mailbox.objects.create(email_address="a@hitree.test", display_name="A", username="", smtp_host="mailpit", smtp_port=1025,
                               smtp_security=SecurityMode.NONE, is_active=True, owner_employee=self.employee)
        grant(self.user, "outreach.view_leadcompany", "outreach.add_leadcompany", "outreach.change_leadcompany",
              "outreach.add_sequence")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}

    def post(self, path, data=None, etag=None, **kwargs):
        headers = dict(self.headers, **({"HTTP_IF_MATCH": etag} if etag else {}))
        return self.client.post(path, data or {}, **kwargs, **headers)

    @patch("apps.outreach.verification.request_verification")
    def test_upload_preview_confirm(self, _):
        upload = SimpleUploadedFile("list.xlsx", xlsx([["Patio Pro", "patiopro.example", "USA", "Sarah", "Lee", "", "sarah@patiopro.example", ""]]))
        response = self.post(f"{BASE}/imports/", {"file": upload}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["counts"]["new"], data["mapping"]["email"], data["owner_name"]), (1, 6, "业务甲"))
        response = self.client.patch(f"{BASE}/imports/{data['id']}/", {"mapping": {**data["mapping"], "notes": None}},
                                     format="json", HTTP_IF_MATCH=response["ETag"], **self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        confirmed = self.post(f"{BASE}/imports/{data['id']}/confirm/", etag=response["ETag"], format="json")
        self.assertEqual((confirmed.status_code, confirmed.data["data"]["status"]), (200, "IMPORTED"))
        listing = self.client.get(f"{BASE}/companies/", {"import_batch": data["id"]}).data["data"]
        self.assertEqual((listing[0]["name"], listing[0]["import_file_name"], listing[0]["owner"]["display_name"]),
                         ("Patio Pro", "list.xlsx", "业务甲"))
        template = self.client.get(f"{BASE}/imports/template/")
        self.assertEqual(template.status_code, 200)
        self.assertTrue(template.content.startswith(b"PK"))
        bad = self.post(f"{BASE}/imports/", {"file": SimpleUploadedFile("x.pdf", b"%PDF")}, format="multipart")
        self.assertEqual(bad.status_code, 400)

    def stage(self, company):
        row = next(r for r in self.client.get(f"{BASE}/companies/").data["data"] if r["id"] == str(company.pk))
        return row["letter_stage"], row["letter_stage_label"]

    def test_grade_verify_bulk_and_generation_queue(self):
        company = LeadCompany.objects.create(name="Nordic Patio", website_url="https://nordic-patio.test", country_code="SE",
                                             owner_employee=self.employee)
        LeadContact.objects.create(company=company, full_name="Anna", email="anna@nordic-patio.test")
        LeadContact.objects.create(company=company, full_name="Bad", email="bad@nordic-patio.test", email_status="INVALID")
        other_owner = Employee.objects.create(employee_code="OTHERLEAD", display_name="业务乙")
        theirs = LeadCompany.objects.create(name="Theirs", owner_employee=other_owner)
        excluded = LeadCompany.objects.create(name="Excluded", grade="EXCLUDE")
        LeadContact.objects.create(company=excluded, email="x@excluded.test")
        self.assertEqual(generation_queue.eligible_contacts([excluded.pk]), [])
        LeadContact.objects.create(company=theirs, email="t@theirs.test")

        response = self.post(f"{BASE}/companies/{company.pk}/grade/", {"grade": "B"}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.post(f"{BASE}/companies/{company.pk}/grade/", {"grade": "B", "reason": "展会见过"}, format="json")
        self.assertEqual((response.data["data"]["grade"], response.data["data"]["grade_source"]), ("B", "MANUAL"))
        response = self.post(f"{BASE}/companies/{company.pk}/verify/", format="json")
        self.assertEqual(response.data["data"]["verify_status"], "PENDING")

        options = self.client.get(f"{BASE}/companies/options/").data["data"]
        self.assertIn({"value": str(self.employee.pk), "label": "业务甲"}, options["owners"])

        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(company.pk), str(theirs.pk)], "action": "generate"}, format="json")
        self.assertEqual((response.data["count"], response.data["skipped"]), (1, 1), response.data)
        contact = company.contacts.get(full_name="Anna")
        self.assertEqual(LeadContact.objects.get(pk=contact.pk).generate_status, "PENDING")
        self.assertEqual(self.stage(company), ("QUEUED", "排队中"))
        with patch("apps.outreach.sequences.get_llm_client", return_value=fake_llm()):
            self.assertTrue(generation_queue.process_next(uuid4(), llm=fake_llm()))
        self.assertEqual(LeadContact.objects.get(pk=contact.pk).generate_status, "DONE")
        self.assertEqual(Sequence.objects.get().status, "PENDING_REVIEW")
        self.assertFalse(generation_queue.process_next(uuid4()))
        self.assertEqual(self.stage(company), ("GENERATED", "已生成开发信"))
        # 生成过的公司再选不再生成，开发信停掉了也一样
        Sequence.objects.update(status="STOPPED")
        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(company.pk)], "action": "generate"}, format="json")
        self.assertEqual((response.data["count"], response.data["skipped"]), (0, 1))
        self.assertIn("1 家已经生成过", response.data["message"])
        self.assertEqual(self.stage(company), ("GENERATED", "已生成开发信"))
        rows = self.client.get(f"{BASE}/companies/", {"letter_stage": "NONE"}).data["data"]
        self.assertNotIn(str(company.pk), [r["id"] for r in rows])
        # 没有启用的模板：当场说，不排队
        TemplateSet.objects.update(is_active=False)
        LeadContact.objects.create(company=excluded, email="y@excluded.test")
        fresh = LeadCompany.objects.create(name="Fresh", owner_employee=self.employee)
        LeadContact.objects.create(company=fresh, email="f@fresh.test")
        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(fresh.pk)], "action": "generate"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("开发信模板", str(response.data))
        self.assertEqual(LeadContact.objects.get(email="f@fresh.test").generate_status, "")

        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(company.pk)], "action": "assign",
                                                          "owner_id": str(other_owner.pk)}, format="json")
        self.assertEqual(response.data["count"], 1)
        company.refresh_from_db()
        self.assertEqual(company.owner_employee, other_owner)
        filtered = self.client.get(f"{BASE}/companies/", {"owner": "me"}).data["data"]
        self.assertEqual([r["name"] for r in filtered], ["Fresh"])


    def test_bulk_generation_picks_one_contact_per_company(self):
        company = LeadCompany.objects.create(name="Many People", website_url="https://many.test", owner_employee=self.employee)
        LeadContact.objects.create(company=company, email="info@many.test", email_status="VALID", is_generic_email=True)
        LeadContact.objects.create(company=company, full_name="Clerk", email="clerk@many.test", email_status="VALID")
        boss = LeadContact.objects.create(company=company, full_name="Boss", email="boss@many.test", email_status="RISKY",
                                          is_decision_maker=True)
        other = LeadCompany.objects.create(name="Two People", owner_employee=self.employee)
        LeadContact.objects.create(company=other, full_name="Later", email="later@two.test")
        LeadContact.objects.create(company=other, full_name="Generic", email="sales@two.test", email_status="VALID",
                                   is_generic_email=True)
        valid = LeadContact.objects.create(company=other, full_name="Valid", email="valid@two.test", email_status="VALID")

        picked = generation_queue.best_contact_per_company(generation_queue.eligible_contacts([company.pk, other.pk]))
        self.assertEqual({c.pk for c in picked}, {boss.pk, valid.pk})  # 决策人优先；没有决策人时验证过的非通用邮箱优先

        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(company.pk), str(other.pk)], "action": "generate"}, format="json")
        self.assertEqual(response.data["count"], 2, response.data)
        self.assertEqual(set(LeadContact.objects.filter(generate_status="PENDING").values_list("pk", flat=True)), {boss.pk, valid.pk})
        # 正在生成的公司再选也不再排第二个人
        response = self.post(f"{BASE}/companies/bulk/", {"ids": [str(company.pk)], "action": "generate"}, format="json")
        self.assertEqual((response.data["count"], response.data["skipped"]), (0, 1))
        self.assertIn("正在生成", response.data["message"])


class ScoringTests(TestCase):
    def test_band_and_decision_maker(self):
        self.assertEqual(scoring.band(70, 85), "A1/A2 重点开发")
        self.assertEqual(scoring.band(40, 85), "低优先级")
        self.assertEqual(scoring.band(60, 60), "")
        company = LeadCompany.objects.create(name="Score GmbH", country_code="FR")
        LeadContact.objects.create(company=company, full_name="Marie Dupont", title="Acheteuse", email="marie@score.test")
        result = scoring.compute(company, None, set())
        dims = {dim["key"]: dim for dim in result["dims"]}
        self.assertEqual(dims["decision_maker"]["points"], 5)
        self.assertEqual(dims["strategic_market"]["points"], 0)
        self.assertEqual((result["total"], result["assessed_max"]), (5, 10))
        self.assertEqual(sum(item.weight for item in scoring.DIMENSIONS), 100)
