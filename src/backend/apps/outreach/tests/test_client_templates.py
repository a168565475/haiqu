from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from apps.outreach import templates as template_rules
from apps.outreach.generation.render import render_sequence
from apps.outreach.models import TemplateSet

VALUES = {
    "contact_name": "Anna", "company_name": "Acme Garden GmbH", "brand": "Acme Living",
    "product_category": "folding camping chairs", "buyer_need": "lighter chairs that pack flat for festival season",
    "custom_paragraph": "I noticed your new festival range.", "sender_name": "Lily Chen",
    "review_paragraph": "I noticed a few reviews of your Trinity stool mention the seat fabric tearing near the seams.",
    "sender_company": "Zhejiang Hitree Leisure Products Co., Ltd.",
}


class NoLLM:
    def complete_json(self, request):
        raise AssertionError("中文对照用客户原文，不应再调 AI 翻译")


class ClientTemplateTests(TestCase):
    def load(self):
        out = StringIO()
        call_command("load_client_templates", stdout=out)
        return TemplateSet.objects.get(version="hitree-five-20261216"), out.getvalue()

    def test_loads_as_clean_draft_once(self):
        template_set, out = self.load()
        self.assertIn("已导入", out)
        self.assertIn("草稿", out)
        self.assertEqual((template_set.is_active, template_set.approved_at, template_set.day_offsets), (False, None, [0, 3, 8, 14, 22]))
        self.assertEqual(template_set.letters.count(), 7)
        self.assertEqual(template_rules.check_template_set(template_set), [])  # 没有错误，也没有 [方括号]、缺落款这类提醒
        _, again = self.load()
        self.assertIn("已存在", again)

    def test_refresh_replaces_a_draft_but_never_an_approved_set(self):
        template_set, _ = self.load()
        letter = template_set.letters.get(step_number=3)
        letter.body = "old text"
        letter.save()
        out = StringIO()
        call_command("load_client_templates", "--refresh", stdout=out)
        self.assertIn("已更新", out.getvalue())
        self.assertIn("{{review_paragraph}}", template_set.letters.get(step_number=3).body)
        self.assertEqual(template_set.letters.count(), 7)
        TemplateSet.objects.filter(pk=template_set.pk).update(approved_at=timezone.now())
        with self.assertRaises(CommandError):
            call_command("load_client_templates", "--refresh", stdout=StringIO())
        self.assertEqual(template_set.letters.count(), 7)

    def test_standard_letters_read_as_the_client_wrote_them(self):
        template_set, _ = self.load()
        letters = render_sequence(template_set, language="en", variant="STANDARD", values=VALUES,
                                  values_zh={"product_category": "折叠露营椅", "buyer_need": "更轻、能平放的节庆款", "custom_paragraph": "注意到贵司新的节庆系列。"},
                                  llm=NoLLM())
        first, second, third, _fourth, fifth = letters
        self.assertEqual(first.subject, "3 folding furniture ideas for Acme Living")
        self.assertTrue(first.body.startswith("Hi Anna,\n\nThis is Lily Chen from Zhejiang Hitree Leisure Products, a manufacturer"))
        self.assertIn("I’m reaching out because Acme Living offers folding camping chairs. We see an opportunity", first.body)
        self.assertIn("lower landed cost.\n\nI noticed your new festival range.\n\nOur team develops", first.body)
        self.assertIn("one direction worth exploring is lighter chairs that pack flat for festival season.", second.body)
        self.assertIn("the carton is damaged.\n\nI noticed a few reviews of your Trinity stool mention the seat fabric tearing near the seams."
                      "\n\nAt Hitree, our production control", third.body)
        self.assertNotIn("Jason Cheng", "".join(letter.body for letter in letters))
        for letter in letters:
            self.assertTrue(letter.body.endswith("Best regards,\nLily Chen\nZhejiang Hitree Leisure Products Co., Ltd."))
            self.assertNotIn("[", letter.subject + letter.body)
        self.assertIn("Thank you for considering Hitree.\n\nBest regards,", fifth.body)
        self.assertIn("关注到贵品牌经营折叠露营椅。", first.body_zh)
        self.assertIn("我是浙江嗨趣休闲用品有限公司Lily Chen。", first.body_zh)
        self.assertEqual([letter.day_offset for letter in letters], [0, 3, 8, 14, 22])

    def test_exploratory_drops_only_the_half_sentence_that_needs_evidence(self):
        template_set, _ = self.load()
        values = {**VALUES, "product_category": "", "buyer_need": "", "custom_paragraph": "", "review_paragraph": ""}
        letters = render_sequence(template_set, language="en", variant="EXPLORATORY", values=values, llm=NoLLM())
        self.assertEqual([letter.variant for letter in letters], ["EXPLORATORY", "EXPLORATORY", "STANDARD", "STANDARD", "STANDARD"])
        self.assertIn("I’m reaching out because we see an opportunity to support Acme Living in three practical areas", letters[0].body)
        self.assertIn("lower landed cost.\n\nOur team develops", letters[0].body)  # 没有定制段落：整段去掉
        self.assertIn("For Acme Living, we can discuss an exclusive ODM design", letters[1].body)
        self.assertNotIn("direction worth exploring", letters[1].body)
        self.assertIn("the carton is damaged.\n\nAt Hitree, our production control", letters[2].body)  # 没查到差评：整段去掉

    def test_review_paragraph_only_once_and_only_in_body(self):
        errors = template_rules.check_letter(subject="{{review_paragraph}}", body="{{review_paragraph}}\n\n{{review_paragraph}}",
                                             variant="STANDARD")
        self.assertIn("差评段落 {{review_paragraph}} 只能放在正文里。", errors)
        self.assertIn("差评段落 {{review_paragraph}} 只能出现一次。", errors)
