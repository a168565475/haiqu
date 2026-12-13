"""多语言开发信（M7-T3）：选语言、模板信翻译、填空翻译、翻不好退回英文、无称呼的问候。"""
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.outreach import sequences
from apps.outreach.generation import localize
from apps.outreach.generation.render import fill_text
from apps.outreach.models import LeadCompany, LeadContact, TemplateLetter, TemplateSet

from .test_api import grant
from .test_sequences import Fixture, fake_llm


def german(letter: TemplateLetter) -> TemplateLetter:
    body = letter.body.replace("Hi {{contact_name}},", "Hallo {{contact_name}},")
    return TemplateLetter(template_set=letter.template_set, step_number=letter.step_number, language_code="de",
                          variant=letter.variant, subject="DE " + letter.subject, body="[de]\n" + body, emphasis=letter.emphasis)


def translated_letter(request):
    subject, rest = request.user.split("\n\nBODY:\n", 1)
    body = rest.split("\n\nEMPHASISED SENTENCES:\n", 1)[0]
    return {"subject": "DE " + subject.removeprefix("SUBJECT:\n"), "body": "[de]\n" + body, "emphasis": ["not in body"]}


def localized_values(request):
    out = {name: "" for name in localize.AI_FIELDS}
    for line in request.user.splitlines():
        for name in localize.AI_FIELDS:
            if line.startswith(f"{name}: "):
                out[name] = "DE " + line.split(": ", 1)[1]
    return out


class PickTests(SimpleTestCase):
    def test_fill_text_without_name(self):
        self.assertEqual(fill_text("Hallo {{contact_name}},\nDanke", {"contact_name": ""}), "Hallo,\nDanke")
        self.assertEqual(fill_text("Hi {{contact_name}},", {"contact_name": "there"}), "Hi there,")


@override_settings(OUTREACH_ENVIRONMENT="development")
class LocalizeFlowTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        self.template = TemplateSet.objects.get(is_active=True)
        self.company.country_code = "DE"
        self.company.save()

    def add_german(self):
        TemplateLetter.objects.bulk_create([german(letter) for letter in self.template.letters.filter(language_code="en")])

    def llm(self, values=localized_values):
        llm = fake_llm()
        llm.script(localize.VALUES_TASK, values)
        return llm

    def test_pick_language_by_contact_then_country(self):
        self.assertEqual(localize.wanted_language(self.contact), "de")
        self.assertEqual(localize.pick_language(self.template, self.contact), "en")  # 还没有德语模板
        self.add_german()
        self.assertEqual(localize.pick_language(self.template, self.contact), "de")
        self.contact.language_code = "fr-FR"
        self.assertEqual(localize.wanted_language(self.contact), "fr")
        self.company.country_code = "SE"
        self.contact.language_code = ""
        self.assertEqual(localize.wanted_language(self.contact), "en")

    def test_german_sequence_uses_localized_values(self):
        self.add_german()
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=self.llm())
        self.assertEqual(sequence.language_code, "de")
        values = sequence.generation["values"]
        self.assertTrue(values["product_category"].startswith("DE "))
        self.assertFalse(sequence.generation["values_en"]["product_category"].startswith("DE "))
        first = sequence.drafts.get(step_number=1)
        self.assertTrue(first.body.startswith("[de]"))
        self.assertIn(values["product_category"], first.body + first.subject)

    def test_bad_translation_falls_back_to_english(self):
        self.add_german()
        bad = lambda request: {name: "Preis 20 € billig" for name in localize.AI_FIELDS}  # noqa: E731
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=self.llm(bad))
        self.assertEqual(sequence.language_code, "en")
        self.assertTrue(any("先用英文" in item for item in sequence.generation["warnings"]))

    def test_unnamed_contact_german_greeting(self):
        self.add_german()
        self.contact.full_name = ""
        self.contact.save()
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=self.llm())
        body = sequence.drafts.get(step_number=1).body
        self.assertIn("Hallo,", body)
        self.assertNotIn("there", body)

    def test_translate_letter_keeps_placeholders(self):
        letter = self.template.letters.filter(language_code="en", step_number=1).first()
        result = localize.translate_letter(letter, "de", FakeLLMClient({localize.TRANSLATE_TASK: translated_letter}))
        self.assertTrue(result["subject"].startswith("DE "))
        self.assertEqual(result["emphasis"], [])  # 对不上正文的重点句去掉
        broken = FakeLLMClient({localize.TRANSLATE_TASK: {"subject": "x", "body": "kein Platzhalter", "emphasis": []}})
        with self.assertRaises(localize.LocalizeError):
            localize.translate_letter(letter, "de", broken)
        with self.assertRaises(localize.LocalizeError):
            localize.translate_letter(letter, "sv", broken)


class TranslateApiTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_templateset", "outreach.add_templateset", "outreach.change_templateset")
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.client.force_login(self.user)

    def test_translate_into_draft_copy(self):
        active = TemplateSet.objects.get(is_active=True)
        copy = self.client.post(f"/api/v1/outreach/templates/{active.pk}/copy/", {"version": "v-de"}, format="json")
        self.assertEqual(copy.status_code, 201, copy.data)
        draft_id, etag = copy.data["data"]["id"], copy["ETag"]
        with self.settings(OUTREACH_ENVIRONMENT="development"), \
                __import__("unittest").mock.patch("apps.outreach.api.views.get_llm_client",
                                                  return_value=FakeLLMClient({localize.TRANSLATE_TASK: translated_letter})):
            response = self.client.post(f"/api/v1/outreach/templates/{draft_id}/translate/",
                                        {"language": "de", "step_number": 1, "variant": "STANDARD"}, format="json",
                                        HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(TemplateLetter.objects.filter(template_set_id=draft_id, language_code="de", step_number=1).exists())
        locked = self.client.post(f"/api/v1/outreach/templates/{active.pk}/translate/",
                                  {"language": "de", "step_number": 1, "variant": "STANDARD"}, format="json")
        self.assertIn(locked.status_code, (400, 412, 428))
