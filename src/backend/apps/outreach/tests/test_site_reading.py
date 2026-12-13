"""写信前补读官网产品页：挑对页面、去掉菜单、读过不重读、读不到不影响。"""
from django.test import TestCase, override_settings

from apps.outreach import site_reading
from apps.outreach.generation import evidence as evidence_mod
from apps.outreach.models import Evidence, LeadCompany
from apps.outreach.providers.fake import FakePageFetcher

MENU = "<nav><p>Startseite</p><p>Gartenmöbel</p><p>Camping</p><p>Kontakt</p><p>Warenkorb (0)</p></nav>"
FOOTER = "<footer><p>© 2026 Garten Shop GmbH · Impressum · Datenschutz</p></footer>"
LINKS = ("<a href='/news/sommerfest'>News</a><a href='/kontakt'>Kontakt</a><a href='/warenkorb'>Warenkorb</a>"
         "<a href='/ueber-uns'>Über uns</a><a href='/katalog/gartenmoebel'>Gartenmöbel</a>"
         "<a href='/camping-stuehle'>Campingstühle</a><a href='/produkte'>Produkte</a><a href='/agb.pdf'>AGB</a>"
         "<a href='https://other.test/stuhl'>Partner</a>")
LONG = "Klappbarer Campingstuhl aus Aluminium, 120 kg belastbar, mit Getränkehalter und Tragetasche. " * 4
SITE = {
    "https://garten.test": f"<title>Garten Shop</title>{MENU}<p>Willkommen im Garten Shop.</p>{LINKS}{FOOTER}",
    "https://garten.test/camping-stuehle": f"<title>Campingstühle</title>{MENU}<h1>Campingstühle</h1><p>{LONG}</p>{FOOTER}",
    "https://garten.test/katalog/gartenmoebel": f"<title>Gartenmöbel</title>{MENU}<p>{'Gartenbank aus Akazienholz, wetterfest. ' * 8}</p>{FOOTER}",
    "https://garten.test/produkte": f"<title>Produkte</title>{MENU}<p>Kurz.</p>{FOOTER}",
}


@override_settings(OUTREACH_ENVIRONMENT="development")
class SiteReadingTests(TestCase):
    def setUp(self):
        self.company = LeadCompany.objects.create(name="Garten Shop", website_url="garten.test", country_code="DE")

    def test_picks_product_pages_not_news_contact_or_cart(self):
        links = [("/news/sommerfest", "News"), ("/kontakt", "Kontakt"), ("/warenkorb", "Warenkorb"), ("/ueber-uns", "Über uns"),
                 ("/katalog/gartenmoebel", "Gartenmöbel"), ("/camping-stuehle", "Campingstühle"), ("/produkte", "Produkte"),
                 ("/agb.pdf", "AGB"), ("https://other.test/stuhl", "Partner")]
        self.assertEqual(site_reading.pick_product_links("https://garten.test", links),
                         ["https://garten.test/katalog/gartenmoebel", "https://garten.test/camping-stuehle",
                          "https://garten.test/produkte"])

    def test_domain_words_do_not_count_and_one_page_per_branch(self):
        base = "https://www.gartenmoebel-shop.test"
        links = [(f"{base}/account/login", "Anmelden"), (f"{base}/zelte", "Zelte"), (f"{base}/zelte/ersatzteile", "Ersatzteile"),
                 (f"{base}/zelte/heringe", "Heringe"), (f"{base}/campingstuehle", "Campingstühle")]
        self.assertEqual(site_reading.pick_product_links(base, links), [f"{base}/campingstuehle", f"{base}/zelte"])
        company = LeadCompany.objects.create(name="GM", website_url=base)
        Evidence.objects.create(company=company, source_type="WEBSITE", url=base + "/", excerpt="home", retrieved_at=company.created_at)
        fetcher = FakePageFetcher({})
        site_reading.deepen(company, fetcher=fetcher, pause=0)
        self.assertEqual(fetcher.requested, [base])  # 域名里的 gartenmoebel 不算「读过产品页」

    def test_long_menu_does_not_crowd_out_content(self):
        menu = "".join(f"<li>Kategorie {index}</li>" for index in range(3000))
        site = {"https://big.test": f"<ul>{menu}</ul><a href='/camping-stuehle'>Campingstühle</a>",
                "https://big.test/camping-stuehle": f"<ul>{menu}</ul><p>{LONG}</p>"}
        company = LeadCompany.objects.create(name="Big", website_url="big.test")
        self.assertEqual(site_reading.deepen(company, fetcher=FakePageFetcher(site), pause=0), 1)
        self.assertIn("120 kg", Evidence.objects.get(company=company).excerpt)

    def test_stores_page_content_without_menu_and_reads_once(self):
        fetcher = FakePageFetcher(SITE)
        self.assertEqual(site_reading.deepen(self.company, fetcher=fetcher, pause=0), 2)  # 「Produkte」去掉菜单后太短，不存
        rows = {row.url: row.excerpt for row in Evidence.objects.filter(company=self.company)}
        self.assertEqual(set(rows), {"https://garten.test/camping-stuehle", "https://garten.test/katalog/gartenmoebel"})
        chairs = rows["https://garten.test/camping-stuehle"]
        self.assertIn("120 kg belastbar", chairs)
        for menu in ("Startseite", "Warenkorb", "Impressum"):
            self.assertNotIn(menu, chairs)
        items = evidence_mod.collect(self.company)
        self.assertTrue(any("120 kg" in item.text for item in items))
        again = FakePageFetcher(SITE)
        self.assertEqual(site_reading.deepen(self.company, fetcher=again, pause=0), 0)
        self.assertEqual(again.requested, [])  # 30 天内读过，不再去读

    def test_unreachable_site_or_no_website_is_harmless(self):
        self.assertEqual(site_reading.deepen(self.company, fetcher=FakePageFetcher({}), pause=0), 0)
        bare = LeadCompany.objects.create(name="No site")
        self.assertEqual(site_reading.deepen(bare, fetcher=FakePageFetcher(SITE), pause=0), 0)
        self.assertFalse(Evidence.objects.exists())


class AsciiUrlTests(TestCase):
    def test_non_english_paths_and_hosts_are_encoded(self):
        from apps.outreach.providers.web import ascii_url

        self.assertEqual(ascii_url("https://haushalt-international.de/de-de/strandundcampingmöbel/"),
                         "https://haushalt-international.de/de-de/strandundcampingm%C3%B6bel/")
        self.assertEqual(ascii_url("https://пример.рф/каталог?a=1"),
                         "https://xn--e1afmkfd.xn--p1ai/%D0%BA%D0%B0%D1%82%D0%B0%D0%BB%D0%BE%D0%B3?a=1")
        self.assertEqual(ascii_url("https://shop.test/already%20encoded/"), "https://shop.test/already%20encoded/")
