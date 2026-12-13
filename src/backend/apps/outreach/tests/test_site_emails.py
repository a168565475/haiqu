"""官网核验时找对外邮箱：已读页面、联系 / 法律信息页、Cloudflare 加密和 ★ 写法；只有联系表单的记下表单页；批量生成说清楚为什么没排上。"""
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APITestCase

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer.models import Suppression
from apps.outreach import site_emails, verification
from apps.outreach.models import LeadCompany, LeadContact
from apps.outreach.providers.fake import FakePageFetcher

from .test_api import grant
from .test_imports import Base
from .test_sequences import BASE


def cloudflare(email, key=0x42):
    return f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in email)


class EmailParsingTests(SimpleTestCase):
    def test_written_forms(self):
        html = f'<a href="mailto:Sales@Camp.co.jp?subject=Hi">x</a><span data-cfemail="{cloudflare("info@camp.co.jp")}"></span>'
        text = "お問い合わせ：export★camp.co.jp\nＭＡＩＬ：ｓｈｏｐ＠ｃａｍｐ．ｃｏ．ｊｐ\nlogo@2x.png recruit@camp.co.jp other@gmail.com"
        found = site_emails.emails_on_page(html, text, [("mailto:Sales@Camp.co.jp?subject=Hi", "x")])
        self.assertEqual(found[:2], ["sales@camp.co.jp", "info@camp.co.jp"])
        self.assertIn("export@camp.co.jp", found)
        self.assertIn("shop@camp.co.jp", found)
        self.assertNotIn("logo@2x.png", found)
        self.assertEqual(site_emails.usable(found, "https://www.camp.co.jp/"),
                         ["sales@camp.co.jp", "export@camp.co.jp", "info@camp.co.jp", "shop@camp.co.jp"])  # 招聘、外部邮箱不要
        self.assertTrue(site_emails.belongs_to_site("a@shop.camp.co.jp", "camp.co.jp"))
        self.assertTrue(site_emails.belongs_to_site("a@camp.co.jp", "https://shop.camp.co.jp"))
        self.assertFalse(site_emails.belongs_to_site("a@notcamp.co.jp", "camp.co.jp"))

    def test_contact_pages_picked_in_order(self):
        links = [("/news", "ニュース"), ("/company/", "会社概要"), ("/law", "特定商取引法に基づく表記"), ("/contact/", "お問い合わせ"),
                 ("https://other.jp/contact", "x")]
        self.assertEqual(site_emails.contact_page_links("https://camp.co.jp/", links, set()),
                         ["https://camp.co.jp/contact/", "https://camp.co.jp/law"])


HOME = """<html><head><title>キャンプ用品</title></head><body><nav><a href="/products">商品一覧</a>
<a href="/contact">お問い合わせ</a><a href="/tokusho">特定商取引法に基づく表記</a></nav>
<p>アウトドア家具とキャンプ用品の専門店です。</p></body></html>"""
CONTACT_FORM = """<html><body><h1>お問い合わせ</h1><form action="/send"><input name="n"><textarea name="m"></textarea></form></body></html>"""
TOKUSHO = """<html><body><h1>特定商取引法に基づく表記</h1><p>販売業者：株式会社キャンプ</p>
<p>メールアドレス：info★camp.test（★を@に変えてください）</p></body></html>"""
PRODUCTS = "<html><body><h1>商品一覧</h1><p>折りたたみチェア、キャンプテーブル</p></body></html>"


@override_settings(OUTREACH_ENVIRONMENT="development")
class SiteEmailVerificationTests(Base, TestCase):
    def setUp(self):
        self.make_people()

    def verify(self, company, pages):
        fetcher = FakePageFetcher(pages)
        company = verification.verify_company(company, fetcher=fetcher, llm=FakeLLMClient(), pause=0,
                                              email_lookup=lambda d: "MX")
        return company, fetcher

    def test_email_on_legal_page_becomes_contact(self):
        company = LeadCompany.objects.create(name="キャンプ", website_url="https://camp.test", country_code="JP")
        company, fetcher = self.verify(company, {"https://camp.test": HOME, "https://camp.test/products": PRODUCTS,
                                                 "https://camp.test/contact": CONTACT_FORM, "https://camp.test/tokusho": TOKUSHO})
        contact = company.contacts.get()
        self.assertEqual((contact.email, contact.notes), ("info@camp.test", "官网上找到：https://camp.test/tokusho"))
        self.assertEqual(company.verify_result["site_emails"], ["info@camp.test"])
        self.assertEqual(company.verify_result["contact_form_url"], "")
        self.assertEqual(len(company.verify_result["pages"]), 2)  # 联系页不当成证据
        # 再核验一次：已经有邮箱，不再读联系页，也不重复加
        fetcher_count = len(fetcher.requested)
        company, fetcher = self.verify(company, {"https://camp.test": HOME, "https://camp.test/products": PRODUCTS})
        self.assertEqual(company.contacts.count(), 1)
        self.assertNotIn("https://camp.test/contact", fetcher.requested)
        self.assertEqual(fetcher_count, 4)

    def test_only_contact_form(self):
        company = LeadCompany.objects.create(name="フォーム", website_url="https://form.test", country_code="JP")
        home = HOME.replace("/tokusho", "/news")
        company, _ = self.verify(company, {"https://form.test": home, "https://form.test/contact": CONTACT_FORM})
        self.assertEqual(company.contacts.count(), 0)
        self.assertEqual(company.verify_result["contact_form_url"], "https://form.test/contact")

    def test_suppressed_or_archived_email_not_added_back(self):
        company = LeadCompany.objects.create(name="Gone", website_url="https://camp.test", country_code="JP")
        Suppression.objects.create(email="info@camp.test", reason="UNSUBSCRIBE")
        company, _ = self.verify(company, {"https://camp.test": HOME, "https://camp.test/tokusho": TOKUSHO})
        self.assertEqual(company.contacts.count(), 0)


@override_settings(OUTREACH_ENVIRONMENT="development")
class BulkMessageTests(Base, APITestCase):
    def setUp(self):
        self.make_people()
        grant(self.user, "outreach.add_sequence", "outreach.view_leadcompany")
        self.client.force_login(self.user)
        from django.core.management import call_command

        call_command("load_sample_templates", "--activate", stdout=open("/dev/null", "w"))

    def test_says_why_nothing_was_queued(self):
        bare = LeadCompany.objects.create(name="Bare", owner_employee=self.employee)
        LeadContact.objects.create(company=bare, full_name="No mail")
        gone = LeadCompany.objects.create(name="Gone", owner_employee=self.employee)
        LeadContact.objects.create(company=gone, email="x@gone.test")
        Suppression.objects.create(email="x@gone.test", reason="UNSUBSCRIBE")
        ids = [str(bare.pk), str(gone.pk)]
        rows = {r["name"]: r for r in self.client.get(f"{BASE}/companies/").data["data"]}
        self.assertEqual(rows["Bare"]["letter_stage"], "NO_EMAIL")
        response = self.client.post(f"{BASE}/companies/bulk/", {"ids": ids, "action": "generate"}, format="json",
                                    HTTP_X_CSRFTOKEN="x")
        self.assertEqual(response.data["count"], 0, response.data)
        self.assertIn("1 家没有邮箱", response.data["message"])
        self.assertIn("1 家的邮箱这次不能发", response.data["message"])
