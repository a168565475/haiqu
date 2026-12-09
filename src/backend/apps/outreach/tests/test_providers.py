from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from apps.outreach.providers.base import ProviderError, SearchHit
from apps.outreach.providers.fake import FakePageFetcher, FakeSearchProvider
from apps.outreach.providers.registry import get_page_fetcher, get_search_provider


class FakeProviderTests(SimpleTestCase):
    def test_search_returns_scripted_hits(self):
        hit = SearchHit(url="https://acme.example", title="Acme")
        provider = FakeSearchProvider({"camping chair importer": [hit]})
        self.assertEqual(provider.search("camping chair importer"), [hit])
        self.assertEqual(provider.search("other"), [])
        self.assertEqual(provider.queries, ["camping chair importer", "other"])

    def test_fetcher_returns_page_or_not_found(self):
        fetcher = FakePageFetcher({"https://acme.example": "<h1>Acme</h1>"})
        self.assertEqual(fetcher.fetch("https://acme.example").text, "<h1>Acme</h1>")
        with self.assertRaises(ProviderError) as ctx:
            fetcher.fetch("https://missing.example")
        self.assertEqual(ctx.exception.code, "PAGE_NOT_FOUND")


class ProviderRegistryTests(SimpleTestCase):
    @override_settings(OUTREACH_SEARCH_PROVIDER="fake", OUTREACH_PAGE_FETCHER="fake")
    def test_fake_providers(self):
        self.assertIsInstance(get_search_provider(), FakeSearchProvider)
        self.assertIsInstance(get_page_fetcher(), FakePageFetcher)

    @override_settings(OUTREACH_PAGE_FETCHER="web")
    def test_web_fetcher(self):
        from apps.outreach.providers.web import WebPageFetcher

        self.assertIsInstance(get_page_fetcher(), WebPageFetcher)

    @override_settings(OUTREACH_SEARCH_PROVIDER="browseract")
    def test_unimplemented_provider_is_configuration_error(self):
        with self.assertRaises(ImproperlyConfigured):
            get_search_provider()
