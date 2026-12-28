"""超级开发信（M10）：指令、痛点、写信和检查、海报、两封的发送、在合作客户拦住。"""
import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer import queue as send_queue
from apps.mailer.models import OutboundMessage, SendSettings
from apps.outreach import generation_queue, product_cards, sequences, super_letters
from apps.outreach.models import (Evidence, EvidenceSource, LeadCompany, LeadContact, LetterPoster, PainList, SearchSettings, Sequence,
                                  TemplateSet)

from .super_kb import SuperKB
from .test_api import grant
from .test_sequences import BASE, Fixture, fake_llm

DEV = dict(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_PUBLIC_BASE_URL="https://erp.example.com",
           OUTREACH_GENERATE_PER_MINUTE=50)
REVIEW = "[Customer reviews, web research] Two buyers said the seat fabric tore. (product: Fjord Stool)\n[中文] 两名买家反映座布撕裂。"
PAIN = {"kind": "REVIEW", "problem_en": "Some Fjord Stool buyers say the seat fabric tore.", "problem_zh": "Fjord 凳子座布撕裂", "evidence_ids": ["[E2]"],
        "product": "XY-118D", "answer": "Double-layer 600D polyester", "fit": "STRONG"}


def letters(**email1):
    return {
        "answer_basis": "Double-layer 600D polyester",
        "email1": {"subject": "Padded folding armchair, 500 minimum", "subject_zh": "夹棉折叠椅，500 把起订", "body_zh": "你好 Anna，\n\n有买家说座布撕裂。",
                   "body": "Hi Anna,\n\nSome buyers of your Fjord Stool say the seat fabric tore. We can make a padded armchair with two layers of 600D polyester. "
                           "The minimum is 500 chairs. My next email will show the seat. Would a two-layer seat fit your range?", **email1},
        "email2": {"subject": "A look at the two-layer seat", "subject_zh": "看看双层座面", "before": "Following up on the torn seat fabric.",
                   "after": "The photo shows the padded armchair. Do any of your chairs use two layers now?", "before_zh": "接着上封说座布。", "after_zh": "图里是夹棉椅。"},
        "poster": {"kicker": "For the Nordic Patio range", "headline": ["Seat fabric", "tearing?"], "sub": "Folding armchair with a double-layer 600D polyester seat",
                   "kicker_zh": "给 Nordic Patio", "headline_zh": "座布撕裂？", "sub_zh": "双层 600D 座面的折叠椅"}}


GERMAN = {"kicker": "Für Nordic Patio", "headline": ["Sitzbezug", "gerissen?"], "sub": "Klappsessel mit doppellagigem 600D-Sitz", "big": "500 Stück",
          "big_note": "Mindestmenge pro Artikel", "facts": ["Lieferzeit etwa 45 Tage", "Ihre Farben, Logo, Verpackung", "ISO 9001:2015"]}


def german(request):
    rows = [part.split("\n\nBODY:\n") for part in request.user.split("=== LETTER ")[1:]]
    return {"letters": [{"step": int(head.split(" ===")[0]), "subject": "DE " + head.split("SUBJECT:\n")[1], "body": "DE " + body.replace("[POSTER]", "").strip()}
                        for head, body in rows]}


def super_llm(**scripts):
    return FakeLLMClient({"outreach.super_letter": letters(), "outreach.super_check": {"problems": []}, "outreach.super_pains": {"items": [PAIN]},
                          "outreach.super_poster_translate": GERMAN, "outreach.translate_sequence": german,
                          "outreach.claims_check": {"statements": []}, **scripts})


class World(SuperKB, Fixture):
    def make_super(self):
        self.use_kb()
        self.make_world()
        Evidence.objects.all().delete()
        Evidence.objects.create(company=self.company, source_type=EvidenceSource.ONLINE, url="https://shop.example/fjord", excerpt=REVIEW, retrieved_at=timezone.now())
        LeadCompany.objects.filter(pk=self.company.pk).update(country_code="US")
        self.company.refresh_from_db()
        self.contact.refresh_from_db()

    def options(self, **raw):
        PainList.objects.update_or_create(company=self.company, defaults={"status": "DONE", "items": super_letters.find_pains(self.company, super_llm())})
        self.company = LeadCompany.objects.get(pk=self.company.pk)
        return super_letters.clean_options({"pain": 0, "product": "XY-118D", **raw}, self.company)

    def generate(self, llm=None, **raw):
        return super_letters.generate(contact=self.contact, options=self.options(**raw), actor_employee=self.employee, llm=llm or super_llm())


@override_settings(**DEV)
class PainTests(World, TestCase):
    def setUp(self):
        self.make_super()

    def test_only_problems_with_evidence_best_fit_first(self):
        weak = {**PAIN, "problem_zh": "想要便宜", "fit": "WEAK"}
        no_answer = {**PAIN, "problem_zh": "安装费力", "answer": " "}
        invented = {**PAIN, "problem_zh": "没有依据的", "evidence_ids": ["E9"]}
        found = super_letters.find_pains(self.company, super_llm(**{"outreach.super_pains": {"items": [weak, no_answer, invented, PAIN]}}))
        self.assertEqual([(item["problem_zh"], item["fit_label"]) for item in found], [("Fjord 凳子座布撕裂", "接得住"), ("想要便宜", "勉强"), ("安装费力", "接不住")])
        self.assertEqual(found[0]["proof"][0]["text_zh"], "两名买家反映座布撕裂。")

    def test_cut_off_answers_are_asked_once_more_then_reported(self):
        """想得停不下来被截断的：再要一次；还不行就写明没找成，不能悄悄没有。"""
        answers = []

        def respond(request):
            answers.append(request.max_tokens)
            if len(answers) in (1, 3, 4):
                raise LLMError("TRUNCATED", "回答没有写完：太长了。")
            return {"items": [PAIN]}

        llm = super_llm(**{"outreach.super_pains": respond})
        self.assertEqual(len(super_letters.find_pains(self.company, llm)), 1)
        self.assertEqual(answers, [super_letters.PAIN_TOKENS] * 2)
        row = super_letters.request_pains(self.company, self.employee)
        with patch("apps.outreach.super_letters.online_research.ensure"):
            super_letters.process_pains(uuid4(), llm=llm)
        row.refresh_from_db()
        self.assertEqual((row.status, row.error, len(answers)), ("FAILED", "AI 调用失败：回答没有写完：太长了。", 4))

    def test_other_errors_are_not_asked_again(self):
        def respond(request):
            raise LLMError("QUOTA_EXCEEDED", "余额不足")

        llm = super_llm(**{"outreach.super_pains": respond})
        with self.assertRaises(LLMError):
            super_letters.find_pains(self.company, llm)
        self.assertEqual(len(llm.calls), 1)

    def test_background_task_and_failure(self):
        row = super_letters.request_pains(self.company, self.employee)
        self.assertEqual(super_letters.request_pains(self.company, self.employee).pk, row.pk)
        with patch.object(super_letters.online_research, "ensure") as research:
            self.assertTrue(super_letters.process_pains(uuid4(), llm=super_llm()))
        research.assert_called_once()
        row.refresh_from_db()
        self.assertEqual((row.status, len(row.items)), ("DONE", 1))
        self.assertFalse(super_letters.process_pains(uuid4(), llm=super_llm()))
        super_letters.request_pains(self.company, self.employee, force=True)
        with patch.object(super_letters.online_research, "ensure"):
            super_letters.process_pains(uuid4(), llm=FakeLLMClient())
        row.refresh_from_db()
        self.assertEqual((row.status, len(row.items)), ("FAILED", 1))  # 上次找到的还在
        self.assertIn("AI 调用失败", row.error)


@override_settings(**DEV)
class OptionTests(World, TestCase):
    def setUp(self):
        self.make_super()

    def errors(self, **raw):
        with self.assertRaises(ValidationError) as caught:
            self.options(**raw)
        return set(caught.exception.detail)

    def test_instruction_reads_like_the_training_commands(self):
        options = self.options(hook="LOW_MOQ", note="别提颜色")
        self.assertEqual(super_letters.instruction(options, self.company),
                         "给 Nordic Patio AB 写两封开发信。抓住「Fjord 凳子座布撕裂」，给他推夹棉扶手露营椅 XY-118D，用单品的卖法，拿低起订量吸引他。"
                         "语气美国：简短直接。第二封隔 3 个工作日发海报。补充：别提颜色")

    def test_choices_are_checked(self):
        self.assertEqual(self.errors(pain=5), {"pain"})
        self.assertEqual(self.errors(product="XY-999"), {"product"})
        self.assertEqual(self.errors(model="COMBO"), {"second_product"})
        self.assertEqual(self.errors(hook="GIFT", wait_days=0.5), {"hook", "wait_days"})
        self.assertEqual(self.options(own_pain="他们嫌椅子太重")["pain"]["text_zh"], "他们嫌椅子太重")

    def test_answer_belongs_to_the_product_it_came_from(self):
        self.assertEqual(self.options()["pain"]["answer"], "Double-layer 600D polyester")
        self.assertEqual(self.options(product="XY-118A")["pain"]["answer"], "")

    def test_product_without_photo_gets_a_text_follow_up(self):
        self.assertEqual(self.options(product="XY-605A")["follow_up"], "TEXT")

    def test_sentence_fills_the_form(self):
        self.options()
        reply = {"pain_index": 0, "own_pain": "", "product": "XY-118D", "model": "", "hook": "SAMPLE", "tone": "nonsense", "follow_up": "", "wait_days": 0, "note": "口气轻松点"}
        found = super_letters.parse_sentence("抓座布撕裂，推夹棉椅，先寄样品，口气轻松点", self.company, super_llm(**{"outreach.super_parse": reply}))
        self.assertEqual(found, {"pain": 0, "product": "XY-118D", "hook": "SAMPLE", "note": "口气轻松点"})


@override_settings(**DEV)
class WriteTests(World, TestCase):
    def setUp(self):
        self.make_super()

    def test_two_letters_and_a_poster_waiting_for_review(self):
        sequence = self.generate()
        self.assertEqual((sequence.kind, sequence.status, sequence.template_set, sequence.language_code), ("SUPER", "PENDING_REVIEW", None, "en"))
        first, second = sequence.drafts.order_by("step_number")
        self.assertTrue(first.body.startswith("Hi Anna,\n\nSome buyers of your Fjord Stool"))
        self.assertTrue(first.body.endswith("Best regards,\nLily Chen\nZhejiang Hitree Leisure Products Co., Ltd."))
        self.assertIn("Hi Anna,\n\nFollowing up on the torn seat fabric.\n\n[POSTER]\n\nThe photo shows", second.body)
        self.assertIn("[POSTER]", second.body_zh)
        poster = sequence.poster
        self.assertEqual((poster.photo, poster.texts["big"], poster.image), ("xy-118d-main", "500 pcs", None))
        self.assertEqual(poster.texts["facts"], ["Lead time about 45 days", "Your colours, logo, packaging", "ISO 9001:2015"])
        self.assertIn("抓住「Fjord 凳子座布撕裂」", sequence.generation["instruction_zh"])
        self.assertFalse(sequence.generation["needs_attention"])

    def test_material_binds_problem_and_model(self):
        llm = super_llm()
        self.generate(llm)
        prompt = next(call for call in llm.calls if call.task == "outreach.super_letter").user
        self.assertIn("The picture shows the whole product (展开，正面)", prompt)
        for expected in ("Two buyers said the seat fabric tore", "钢管 Ø19×1 mm", "from 500 pcs per item", "Very short and direct", 'greet as "Hi Anna,"'):
            self.assertIn(expected, prompt)
        self.assertNotIn("Ø16", prompt)  # 同系列别的型号的规格不能混进来

    def test_tables_use_their_own_minimum(self):
        llm = super_llm()
        self.generate(llm, product="XY-605A")
        self.assertIn("from 200–300 pcs per item", next(call for call in llm.calls if call.task == "outreach.super_letter").user)

    def test_bought_in_products_are_never_called_our_own_make(self):
        ours = letters(subject="A folding table for your range", body="Hi Anna,\n\nSome buyers of your Fjord Stool say the seat fabric tore. We can make a folding table for your range. "
                            "Orders start at 200 pieces. My next email has the size. What size do you need?")
        supply = letters(subject=ours["email1"]["subject"], body=ours["email1"]["body"].replace("We can make", "We can supply"))
        answers = iter([ours, supply])
        llm = super_llm(**{"outreach.super_letter": lambda request: next(answers)})
        sequence = self.generate(llm, product="XY-605A")
        first, retry = [call.user for call in llm.calls if call.task == "outreach.super_letter"]
        self.assertIn("made by a partner factory", first)
        self.assertIn("do not say we make it", retry)
        self.assertEqual(sequence.generation["issues"], [])
        self.assertIn("made by a partner factory", next(call for call in llm.calls if call.task == "outreach.super_check").user)

    def test_its_own_sign_off_is_dropped(self):
        """落款由程序加。它自己又写一遍的话，成品会重复，还会被数成多一句（第三遍试做的 f08）。"""
        ours = letters()
        signed = letters(body=ours["email1"]["body"] + "\n\nBest regards", body_zh=ours["email1"]["body_zh"] + "\n\n此致\n敬礼")
        signed["email2"] = {**signed["email2"], "after": signed["email2"]["after"] + "\n\nKind regards,\nLily"}
        llm = super_llm(**{"outreach.super_letter": signed})
        sequence = self.generate(llm)
        self.assertEqual([call.task for call in llm.calls].count("outreach.super_letter"), 1)
        for draft in sequence.drafts.all():
            self.assertEqual(draft.body.lower().count("regards"), 1, draft.body)
            self.assertEqual(draft.body_zh.count("此致"), 1, draft.body_zh)

    def test_rewrites_with_the_problems_until_it_passes(self):
        bad = letters(body="Hi Anna,\n\nWe offer the best price, only $9. Delivery within 15 days. Our XY-118 is certified. Order 900 now?")
        answers = iter([bad, letters()])
        llm = super_llm(**{"outreach.super_letter": lambda request: next(answers)})
        sequence = self.generate(llm)
        retry = [call for call in llm.calls if call.task == "outreach.super_letter"][1].user
        for expected in ("提到了价格或折扣", "承诺了时间", "no model codes", "number 900"):
            self.assertIn(expected, retry)
        self.assertEqual(sequence.generation["issues"], [])

    def test_what_is_still_wrong_is_shown_to_the_reviewer(self):
        problem = {"where": "email2", "kind": "US", "severity": "error", "quote": "The photo shows", "problem_zh": "照片上看不出来，改掉。"}
        llm = super_llm(**{"outreach.super_letter": letters(subject="x" * 70), "outreach.super_check": {"problems": [problem]}})
        sequence = self.generate(llm)
        self.assertEqual(sum(call.task == "outreach.super_letter" for call in llm.calls), 3)
        sequence.refresh_from_db()
        self.assertEqual(sequence.generation["issues"], ["有一处标题或海报文字太长（70 个字符）"])
        self.assertTrue(sequence.generation["needs_attention"])
        check = sequence.generation["ai_check"]["problems"]
        self.assertEqual([(row["step"], row["severity"], row["problem_zh"]) for row in check], [(2, "error", "照片上看不出来，改掉。")])

    def test_a_check_that_fails_does_not_lose_the_letter(self):
        """小重跑：检查的回答太长被截断，整封信跟着没了。信留着，写明这道没查成。"""
        def broken(request):
            raise LLMError("TRUNCATED", "回答没有写完：太长了。")

        llm = super_llm(**{"outreach.super_check": broken})
        sequence = self.generate(llm)
        sequence.refresh_from_db()
        self.assertEqual((sequence.drafts.count(), sum(call.task == "outreach.super_letter" for call in llm.calls)), (2, 1))
        row, = sequence.generation["ai_check"]["problems"]
        self.assertEqual((row["severity"], row["kind_label"]), ("warn", "没查成"))
        self.assertIn("请自己看一遍", row["problem_zh"])
        with self.assertRaises(ValidationError):  # 业务员自己点“AI 检查”的，照旧直接报没成
            super_letters.check(sequence, llm=llm)

    def test_a_combination_keeps_the_two_minimums_apart(self):
        both = letters(body="Hi Anna,\n\nSome of your buyers say the seat fabric tore. Our table starts at 200 pcs and the chair at 500 pcs. My next email will show the table. Would that fit your range?")
        llm = super_llm(**{"outreach.super_letter": both})
        sequence = self.generate(llm, product="XY-605A", model="COMBO", second_product="XY-118D")
        self.assertEqual([issue for issue in sequence.generation["issues"] if "没有出处" in issue], [])  # 两样的数都算有出处
        hook = next(line for line in llm.calls[0].user.splitlines() if line.startswith("HOOK:"))
        self.assertRegex(hook, r"from 200–300 pcs per item for the Aluminium Folding Table, 500 pcs per item for the Reinforced Padded Camping Chair")
        self.assertEqual(super_letters._minimum(product_cards.load()["XY-118D"], None), "500 pcs per item")

    def test_the_paired_product_stays_in(self):
        """组合小重跑：检查不知道是搭配着卖，把第二个产品当跑题，重写时整段删了。"""
        alone = letters(body="Hi Anna,\n\nSome of your buyers say the seat fabric tore. Our table starts at 200–300 pcs. My next email will show the table. Would that fit your range?")
        both = letters(body="Hi Anna,\n\nSome of your buyers say the seat fabric tore. Our table starts at 200–300 pcs, the chair at 500 pcs. My next email will show the table. Would that fit your range?")
        answers = iter([alone, both])
        llm = super_llm(**{"outreach.super_letter": lambda request: next(answers)})
        sequence = self.generate(llm, product="XY-605A", model="COMBO", second_product="XY-118D")
        self.assertEqual((sequence.generation["issues"], "the chair at 500 pcs" in sequence.drafts.get(step_number=1).body), ([], True))
        writes = [call.user for call in llm.calls if call.task == "outreach.super_letter"]
        self.assertIn("email1 must also name the SECOND PRODUCT (Reinforced Padded Camping Chair)", writes[1])
        checks = [call.user for call in llm.calls if call.task == "outreach.super_check"]
        self.assertIn("never ask to remove it)\nThe main product plus the SECOND PRODUCT", checks[0])
        self.assertIn("already has its own version of a product we offer", checks[0])  # 对方自己有这类产品：提醒业务员，不逼着删
        claims = next(call.user for call in llm.calls if call.task == "outreach.claims_check")
        self.assertNotIn("HOW THE SALESPERSON CHOSE", claims)  # 怎么卖的要求不是我方事实的出处
        llm.calls.clear()
        super_letters.check(sequence, llm=llm)  # 审核页点“AI 检查”也一样知道
        self.assertIn("HOW THE SALESPERSON CHOSE", next(call.user for call in llm.calls if call.task == "outreach.super_check"))

    def test_which_kinds_of_product_a_text_names(self):
        self.assertEqual(super_letters._kinds("Aluminium Folding Camping Cot"), {"bed"})
        self.assertEqual(super_letters._kinds("a camp bed and two armchairs"), {"bed", "chair"})
        self.assertEqual(super_letters._kinds("cotton material, 4 per carton, attention"), set())

    def test_company_named_best_is_not_a_superlative(self):
        LeadCompany.objects.filter(pk=self.company.pk).update(name="Best Garden Demo, Inc.")
        self.contact.refresh_from_db()
        data = letters()
        data["poster"]["kicker"] = "For Best Garden Demo"
        self.assertEqual(self.generate(super_llm(**{"outreach.super_letter": data})).generation["issues"], [])

    def test_ai_failure_leaves_nothing_behind(self):
        with self.assertRaises(ValidationError):
            self.generate(FakeLLMClient())
        self.assertFalse(Sequence.objects.exists())

    def test_letters_and_poster_follow_the_customers_language(self):
        LeadCompany.objects.filter(pk=self.company.pk).update(country_code="DE")
        self.contact = LeadContact.objects.get(pk=self.contact.pk)
        sequence = self.generate()
        second = sequence.drafts.get(step_number=2)
        self.assertEqual(sequence.local_language, "de")
        self.assertIn("[POSTER]", second.body_local)  # 翻译弄丢了海报的位置，自动补回
        self.assertEqual(LetterPoster.objects.get().texts_local["headline"], ["Sitzbezug", "gerissen?"])

    def test_poster_stays_english_when_its_translation_is_wrong(self):
        LeadCompany.objects.filter(pk=self.company.pk).update(country_code="DE")
        self.contact = LeadContact.objects.get(pk=self.contact.pk)
        sequence = self.generate(super_llm(**{"outreach.super_poster_translate": {**GERMAN, "big": "50 Stück"}}))
        self.assertEqual(LetterPoster.objects.get().texts_local, {})
        self.assertIn("海报没翻译成功", sequence.generation["warnings"][0])

    def test_rewrite_keeps_the_instruction(self):
        sequence = self.generate()
        llm = super_llm(**{"outreach.super_letter": letters(subject="Two-layer seat, 500 minimum")})
        sequences.regenerate(sequence=sequence, actor_employee=self.employee, llm=llm)
        sequence.refresh_from_db()
        self.assertEqual(sequence.drafts.get(step_number=1).subject, "Two-layer seat, 500 minimum")
        self.assertEqual(sequence.generation["super"]["product"], "XY-118D")


@override_settings(**DEV)
class SendTests(World, TestCase):
    def setUp(self):
        self.make_super()

    def test_second_letter_waits_workdays_and_carries_the_poster(self):
        sequence = self.generate()
        friday = timezone.make_aware(timezone.datetime(2026, 12, 11, 15, 0))
        sequences.approve(sequence=sequence, actor_employee=self.employee, now=friday)
        first, second = [draft.outbound_message for draft in sequence.drafts.order_by("step_number")]
        self.assertEqual((first.scheduled_at, first.html_body), (None, ""))
        self.assertEqual(second.scheduled_at, friday + timedelta(days=5))  # 周五 + 3 个工作日 = 下周三
        poster = LetterPoster.objects.get()
        self.assertIn(f'src="https://erp.example.com/api/v1/outreach/posters/{poster.token}.jpg"', second.html_body)
        for text in (second.text_body, second.html_body):
            self.assertNotIn("[POSTER]", text)
            self.assertIn("Following up on the torn seat fabric.", text)
        self.assertIn("Seat fabric tearing?\nFolding armchair with a double-layer 600D polyester seat\n500 pcs to start, per item\nLead time about 45 days", second.text_body)
        self.assertIn(str(poster.token), send_queue.build_email(second, force_html=True).html_body)

    def test_picture_is_public_only_after_approval(self):
        sequence = self.generate()
        url = f"{BASE}/posters/{LetterPoster.objects.get().token}.jpg"
        self.assertEqual(self.client.get(url).status_code, 404)
        sequences.approve(sequence=sequence, actor_employee=self.employee)
        response = self.client.get(url)
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/jpeg"))
        self.assertEqual(self.client.get(f"{BASE}/posters/{uuid4()}.jpg").status_code, 404)

    def test_active_customers_are_never_written_to(self):
        sequence = self.generate()
        SearchSettings.load()
        SearchSettings.objects.update(active_customers=["nordicpatio.example"])
        with self.assertRaisesMessage(ValidationError, "在合作客户"):  # 写好以后才加进名单的，也通不过
            sequences.approve(sequence=sequence, actor_employee=self.employee)
        sequences.discard(sequence=sequence, actor_employee=self.employee)
        with self.assertRaisesMessage(ValidationError, "在合作客户"):
            self.generate()
        self.assertFalse(OutboundMessage.objects.exists())

    def test_no_reviewed_product_pages_means_no_super_letters(self):
        options = self.options()
        self.use_kb(status="草稿")
        with self.assertRaisesMessage(ValidationError, "产品规格页"):
            super_letters.generate(contact=self.contact, options=options, actor_employee=self.employee, llm=super_llm())


@override_settings(**DEV)
class SuperApiTests(World, APITestCase):
    def setUp(self):
        self.make_super()
        grant(self.user, "outreach.view_leadcompany", "outreach.add_sequence", "outreach.view_sequence", "outreach.change_sequence")
        self.client = APIClient()
        self.client.force_login(self.user)
        self.url = f"{BASE}/companies/{self.company.pk}/super-letter/"

    def test_window_start_review_and_edit(self):
        self.options()
        page = self.client.get(self.url, {"contact": str(self.contact.pk)}).data["data"]
        self.assertEqual((page["blocked_reason"], page["tone"], page["conditions"]), ("", "US", ["每款 500 个起订（桌子、套装 200–300 个）", "约 45 天交货"]))
        self.assertEqual([(p["value"], p["has_photo"]) for p in page["products"]], [("XY-118A", True), ("XY-118D", True), ("XY-605A", False)])
        self.assertEqual(page["pains"]["items"][0]["proof"][0]["url"], "https://shop.example/fjord")
        TemplateSet.objects.update(is_active=False)  # 不用五封模板也能写
        body = {"contact_id": str(self.contact.pk), "pain": 0, "product": "XY-118D", "model": "SINGLE", "hook": "LOW_MOQ", "tone": "US", "follow_up": "POSTER", "wait_days": 3}
        response = self.client.post(f"{self.url}start/", body, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        self.assertEqual(self.client.post(f"{self.url}start/", body, format="json").status_code, 400)
        with patch("apps.outreach.online_research.should_run", return_value=False):
            generation_queue.process_next(uuid4(), llm=super_llm())
        sequence = Sequence.objects.get()
        self.contact.refresh_from_db()
        self.assertEqual((sequence.kind, self.contact.generate_status), ("SUPER", "DONE"))

        listed = self.client.get(f"{BASE}/sequences/", {"kind": "SUPER"}).data["data"]
        self.assertEqual([(row["kind_label"], row["step_count"]) for row in listed], [("超级开发信", 2)])
        self.assertEqual(self.client.get(f"{BASE}/sequences/", {"kind": "STANDARD"}).data["data"], [])
        detail = self.client.get(f"{BASE}/sequences/{sequence.pk}/")
        self.assertEqual(detail.data["data"]["poster"]["headline"], ["Seat fabric", "tearing?"])
        image = self.client.get(f"{BASE}/sequences/{sequence.pk}/poster/", {"shape": "tall", "download": "1"})
        self.assertEqual((image["Content-Type"], "attachment" in image["Content-Disposition"]), ("image/jpeg", True))

        def patch_poster(data):
            etag = self.client.get(f"{BASE}/sequences/{sequence.pk}/")["ETag"]
            return self.client.patch(f"{BASE}/sequences/{sequence.pk}/poster/", data, format="json", HTTP_IF_MATCH=etag)

        self.assertEqual(patch_poster({"sub": "Cheapest chair, $9"}).status_code, 400)
        self.assertEqual(patch_poster({"photo": "xy-118a-main"}).status_code, 400)  # 别的型号的照片不行
        changed = patch_poster({"photo": "xy-118d-cup", "headline": ["Torn seat", "fabric?"]})
        self.assertEqual((changed.data["data"]["poster"]["photo"], changed.data["data"]["poster"]["headline"]), ("xy-118d-cup", ["Torn seat", "fabric?"]))

    def test_editing_the_letter_keeps_the_poster_in_place(self):
        sequence = self.generate()
        etag = self.client.get(f"{BASE}/sequences/{sequence.pk}/")["ETag"]
        response = self.client.patch(f"{BASE}/sequences/{sequence.pk}/letters/2/", {"subject": "New", "body": "Hi Anna,\n\nOne line.\n\nAnother."}, format="json",
                                     HTTP_IF_MATCH=etag)
        self.assertEqual(response.data["data"]["drafts"][1]["body"], "Hi Anna,\n\nOne line.\n\n[POSTER]\n\nAnother.")

    def test_results_by_kind(self):
        sequence = self.generate()
        sequences.approve(sequence=sequence, actor_employee=self.employee)
        OutboundMessage.objects.filter(draft__step_number=1).update(status="SENT", sent_at=timezone.now())
        rows = self.client.get(f"{BASE}/sequences/results/").data["data"]
        self.assertEqual([(row["kind"], row["sent"], row["replied"]) for row in rows], [("STANDARD", 0, 0), ("SUPER", 1, 0)])

    def test_other_salespeople_cannot_use_it(self):
        LeadCompany.objects.update(owner_employee=None)
        for call in (self.client.get(self.url, {"contact": str(self.contact.pk)}), self.client.post(f"{self.url}pains/"), self.client.post(f"{self.url}start/", {})):
            self.assertEqual(call.status_code, 404)

    def test_standard_letters_are_unchanged(self):
        sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        self.assertEqual((sequence.kind, sequence.drafts.count()), ("STANDARD", 5))
        self.assertIsNone(self.client.get(f"{BASE}/sequences/{sequence.pk}/").data["data"]["poster"])
