"""搜索时带上当地语言的词：英文照存照搜，当地说法来自人工 > 知识库 > AI（只翻一次）；英语国家不翻；出错只用英文搜。"""
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.outreach import search, search_terms
from apps.outreach.models import LocalSearchTerm, SearchChannel, SearchSettings

from .test_api import grant
from .test_imports import Base
from .test_search import company, logged
from .test_sequences import BASE

JAPANESE = {"beach chair": ["ビーチチェア"], "outdoor brand": ["アウトドアブランド", "アウトドアメーカー"]}


def translator(table):
    def answer(request):
        words = [line[2:] for line in request.user.splitlines() if line.startswith("- ")]
        return {"terms": [{"english": word, "local": table.get(word, [])} for word in words]}
    return answer


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake")
class SearchTermFlowTests(Base, TestCase):
    def setUp(self):
        self.make_people()
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)

    def search(self, market, products, buyer_types, terms=JAPANESE, fail=False):
        fake = FakeLLMClient({"outreach.search": {"companies": [company("A", "https://a.example", country=market)],
                                                  "notes_zh": ""}})
        if fail:
            def broken(request):
                raise LLMError("TIMEOUT", "timeout")
            fake.script(search_terms.TASK, broken)
        else:
            fake.script(search_terms.TASK, translator(terms))
        search.queue_searches(markets=[market], products=products, buyer_types=buyer_types, employee=self.employee)
        run = search.execute(search.claim_next(timezone.now()), llm=logged(fake))
        prompt = next(call.user for call in fake.calls if call.task == "outreach.search")
        return run, prompt, [call for call in fake.calls if call.task == search_terms.TASK]

    def test_japan_uses_kb_words_and_translates_the_rest_once(self):
        run, prompt, translations = self.search("JP", ["camping chair", "beach chair"], ["outdoor brand", "importer"])
        self.assertEqual((run.status, run.product, run.buyer_type), ("DONE", "camping chair, beach chair", "outdoor brand, importer"))
        self.assertEqual(run.search_terms, {"ja": {"camping chair": ["キャンプチェア"], "beach chair": ["ビーチチェア"],
                                                   "outdoor brand": ["アウトドアブランド", "アウトドアメーカー"],
                                                   "importer": ["輸入商社"]}})
        self.assertIn("- camping chair (Japanese): キャンプチェア", prompt)
        self.assertIn("- outdoor brand (Japanese): アウトドアブランド, アウトドアメーカー", prompt)
        self.assertIn("Find up to", prompt)  # 英文那句照旧
        self.assertEqual(len(translations), 1)
        self.assertIn("- beach chair\n- outdoor brand", translations[0].user)
        self.assertNotIn("camping chair", translations[0].user)  # 知识库有的不再翻
        self.assertEqual(LocalSearchTerm.objects.get(language="ja", english_key="beach chair").source, "AI")
        # 第二次同样的词：不再调 AI
        _run, prompt, translations = self.search("JP", ["beach chair"], ["outdoor brand"], terms={})
        self.assertEqual(translations, [])
        self.assertIn("ビーチチェア", prompt)

    def test_manual_edit_wins_and_empty_means_english_only(self):
        LocalSearchTerm.objects.create(language="ja", english="beach chair", terms=["浜辺チェア"], source="MANUAL")
        LocalSearchTerm.objects.create(language="ja", english="importer", terms=[], source="MANUAL")
        run, prompt, translations = self.search("JP", ["beach chair"], ["importer"])
        self.assertEqual(translations, [])
        self.assertEqual(run.search_terms, {"ja": {"beach chair": ["浜辺チェア"]}})
        self.assertNotIn("輸入商社", prompt)

    def test_english_country_not_translated_and_failure_still_searches(self):
        run, prompt, translations = self.search("US", ["beach chair"], ["importer"])
        self.assertEqual((run.status, run.search_terms, translations), ("DONE", {}, []))
        self.assertNotIn("local terms", prompt)
        run, prompt, translations = self.search("KR", ["beach chair"], [], fail=True)
        self.assertEqual((run.status, run.search_terms, len(translations)), ("DONE", {}, 1))
        self.assertFalse(LocalSearchTerm.objects.filter(language="ko").exists())

    def test_multilingual_country(self):
        table = {"beach chair": ["Strandstuhl"]}
        run, prompt, translations = self.search("CH", ["beach chair"], [], terms=table)
        self.assertEqual(sorted(run.search_terms), ["de", "fr", "it"])
        self.assertEqual(len(translations), 3)
        self.assertIn("(German): Strandstuhl", prompt)


@override_settings(OUTREACH_ENVIRONMENT="development")
class SearchTermApiTests(Base, APITestCase):
    def setUp(self):
        self.make_people()
        grant(self.user, "outreach.view_searchsettings", "outreach.change_searchsettings")
        self.client.force_login(self.user)
        config = SearchSettings.load()
        config.products, config.buyer_types = ["camping chair", "beach chair"], ["importer"]
        config.save()

    def rows(self, response):
        return {row["english"]: (row["terms"], row["source"]) for row in response.data["data"]["rows"]}

    def test_view_edit_fill(self):
        response = self.client.get(f"{BASE}/search/terms/", {"language": "ja"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.rows(response), {"camping chair": (["キャンプチェア"], "KB"), "beach chair": ([], ""),
                                               "importer": (["輸入商社"], "KB")})
        self.assertIn({"value": "ja", "en": "Japanese", "zh": "日语"}, response.data["data"]["languages"])
        response = self.client.patch(f"{BASE}/search/terms/word/", {"language": "ja", "english": "importer",
                                                                     "terms": ["輸入商社", " 輸入代理店 ", "輸入商社"]}, format="json")
        self.assertEqual(self.rows(response)["importer"], (["輸入商社", "輸入代理店"], "MANUAL"))
        fake = FakeLLMClient({search_terms.TASK: translator({"beach chair": ["ビーチチェア"]})})
        from unittest.mock import patch

        with patch("apps.outreach.api.search_views.get_llm_client", return_value=fake):
            response = self.client.post(f"{BASE}/search/terms/fill/", {"language": "ja"}, format="json")
        self.assertEqual(self.rows(response)["beach chair"], (["ビーチチェア"], "AI"))
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(self.client.get(f"{BASE}/search/terms/", {"language": "xx"}).status_code, 400)
