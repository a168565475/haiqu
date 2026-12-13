"""开发信按对方国家翻译：英文照写，另存一份对方语言的译文，默认发译文（退订那行也是这个语言），英文版留着可以改发。"""
import re
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.ai_gateway.llm.base import LLMError
from apps.mailer import queue as send_queue
from apps.outreach import sequences
from apps.outreach.models import Draft, LeadCompany, LeadContact

from .test_sequences import BASE, Fixture, SequenceApiTests, fake_llm


def fake_translator(request):
    letters = re.findall(r"=== LETTER (\d+) ===\nSUBJECT:\n(.*?)\n\nBODY:\n(.*?)(?=\n\n=== LETTER |\Z)", request.user, re.S)
    return {"letters": [{"step": int(step), "subject": f"[de] {subject}", "body": f"[de] {body}"} for step, subject, body in letters]}


def llm_with(translator=fake_translator):
    llm = fake_llm()
    llm.script("outreach.translate_sequence", translator)
    return llm


@override_settings(OUTREACH_ENVIRONMENT="development")
class LetterTranslationTests(Fixture, APITestCase):
    setUp = SequenceApiTests.setUp
    call = SequenceApiTests.call

    def german(self):
        company = LeadCompany.objects.create(name="Garten GmbH", website_url="https://garten.example", country_code="DE",
                                             owner_employee=self.employee)
        return LeadContact.objects.create(company=company, full_name="Jonas Weber", email="jonas@garten.example")

    def generate(self, contact, llm):
        with patch("apps.outreach.sequences.get_llm_client", return_value=llm):
            response = self.call("post", f"{BASE}/sequences/generate/", {"contact_id": str(contact.pk)})
        self.assertEqual(response.status_code, 201, response.data)
        return response

    def test_german_customer_gets_german_by_default_and_english_is_kept(self):
        response = self.generate(self.german(), llm_with())
        data = response.data["data"]
        self.assertEqual((data["language_code"], data["local_language"], data["local_language_label"], data["send_english"]),
                         ("en", "de", "德语", False))
        first = data["drafts"][0]
        self.assertTrue(first["subject_local"].startswith("[de] ") and first["body_local"].startswith("[de] "))
        self.assertFalse(first["body"].startswith("[de]"))  # 英文原文不动
        self.assertFalse(any(line.startswith("翻译成") or "对方语言" in line for line in data["generation"]["warnings"]))
        sid = data["id"]
        approved = self.call("post", f"{BASE}/sequences/{sid}/approve/", etag=response["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        message = Draft.objects.get(sequence_id=sid, step_number=1).outbound_message
        self.assertTrue(message.subject.startswith("[de] "))
        self.assertEqual(message.language_code, "de")
        self.assertIn("Wenn Sie keine weiteren Nachrichten", send_queue.build_email(message).text_body)

    def test_switch_to_english_and_edit_retranslates_that_letter(self):
        response = self.generate(self.german(), llm_with())
        sid = response.data["data"]["id"]
        with patch("apps.outreach.sequences.get_llm_client", return_value=llm_with()), \
                patch("apps.outreach.sequences._llm_or_none", return_value=llm_with()):
            response = self.call("patch", f"{BASE}/sequences/{sid}/letters/2/", {"subject": "My subject", "body": "My body 42"},
                                 response["ETag"])
        second = next(d for d in response.data["data"]["drafts"] if d["step_number"] == 2)
        self.assertEqual((second["subject_local"], second["body_local"]), ("[de] My subject", "[de] My body 42"))
        response = self.call("post", f"{BASE}/sequences/{sid}/send-language/", {"english": True}, response["ETag"])
        self.assertTrue(response.data["data"]["send_english"])
        self.call("post", f"{BASE}/sequences/{sid}/approve/", etag=response["ETag"])
        message = Draft.objects.get(sequence_id=sid, step_number=2).outbound_message
        self.assertEqual((message.subject, message.language_code), ("My subject", "en"))
        self.assertIn("unsubscribe here", send_queue.build_email(message).text_body)

    def test_failed_or_unsafe_translation_falls_back_to_english_with_warning(self):
        def broken(request):
            raise LLMError("TIMEOUT", "timeout")

        data = self.generate(self.german(), llm_with(broken)).data["data"]
        self.assertEqual(data["local_language"], "")
        self.assertTrue(any(line.startswith("翻译成德语没成功") for line in data["generation"]["warnings"]))

        def drops_numbers(request):
            result = fake_translator(request)
            result["letters"][0]["body"] += " {{brand}}"  # 留了没填的空：不合格
            return result

        sid = data["id"]
        with patch("apps.outreach.sequences.get_llm_client", return_value=llm_with(drops_numbers)):
            response = self.call("post", f"{BASE}/sequences/{sid}/retranslate/", etag=self.client.get(f"{BASE}/sequences/{sid}/")["ETag"])
        self.assertEqual(response.data["data"]["local_language"], "")
        with patch("apps.outreach.sequences.get_llm_client", return_value=llm_with()):
            response = self.call("post", f"{BASE}/sequences/{sid}/retranslate/", etag=response["ETag"])
        self.assertEqual(response.data["data"]["local_language"], "de")
        self.assertFalse(any(line.startswith("翻译成") for line in response.data["data"]["generation"]["warnings"]))

    def test_english_speaking_country_is_not_translated(self):
        data = self.generate(self.contact, llm_with()).data["data"]  # 瑞典（SE）没有对应语言 → 英文
        self.assertEqual((data["local_language"], data["drafts"][0]["body_local"]), ("", ""))


class TranslateChecksTests(APITestCase):
    def run_with(self, body):
        from apps.ai_gateway.llm.fake import FakeLLMClient
        from apps.outreach.generation import localize

        llm = FakeLLMClient({"outreach.translate_sequence": {"letters": [{"step": 1, "subject": "Betreff", "body": body}]}})
        return localize.translate_letters([(1, "Subject", "We make 10+ designs a year. See https://hitree.example or mail a@hitree.example")],
                                          "de", llm)

    def test_numbers_links_and_emails_must_survive(self):
        from apps.outreach.generation.localize import LocalizeError

        ok = "Wir entwickeln 10+ Designs pro Jahr. Siehe https://hitree.example oder schreiben Sie an a@hitree.example"
        self.assertEqual(self.run_with(ok)[1], ("Betreff", ok))
        for bad in (ok.replace("10+", "zehn"), ok.replace("https://hitree.example", "unsere Website"),
                    ok.replace("a@hitree.example", "uns")):
            with self.assertRaises(LocalizeError):
                self.run_with(bad)
