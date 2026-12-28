"""试做命令（M11）：每家每步都做到、做不成的接着做、数据库什么都不留、只收假域名。模型是假的。"""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.models import AISettings
from apps.mailer.models import InboundMessage, OutboundMessage
from apps.outreach.management.commands.try_deepseek_letters import Command
from apps.outreach.models import LeadCompany, Sequence, TemplateSet

from .super_kb import SuperKB
from .test_generation import RESEARCH, fill
from .test_super_letters import DEV, PAIN, german, super_llm

REPLY = {"subject": "Re: x", "body": "Hi Anna,\n\nThank you.\n\nBest regards,\nLily Chen", "check_zh": ["补目录链接"]}


def company(key="t01", label="QUESTION", domain="nordicpatio.example"):
    return {"key": key, "name": "Nordic Patio AB", "website_url": f"https://www.{domain}", "country_code": "US", "company_type": "RETAILER", "product_categories": ["camping chairs"],
            "evidence": [{"source_type": "WEBSITE", "url": f"https://www.{domain}/a", "excerpt": "We sell aluminium bistro sets and furniture for small city balconies. Nordic Patio Fjord Stool."}],
            "contact": {"full_name": "Anna Lind", "title": "Buyer", "email": f"anna@{domain}", "language_code": "de", "is_decision_maker": True, "is_generic_email": False},
            "reply": {"text": "Please send your catalogue.", "expected_label": label}}


def scripted(**scripts):
    return super_llm(**{"outreach.research": RESEARCH, "outreach.fill": fill(refs=("E3",)), "outreach.letter_check": {"problems": [], "summary_zh": "没问题"},
                        "outreach.classify_reply": {"label": "INTERESTED", "summary_zh": "要目录"}, "outreach.reply_draft": REPLY, **scripts})


@override_settings(**DEV)
class TrialTests(SuperKB, TestCase):
    def setUp(self):
        self.use_kb()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_trial(self, *rows, llm=None, **options):
        source, self.out, text = self.folder / "in.json", self.folder / "out", StringIO()
        source.write_text(json.dumps({"companies": rows}), encoding="utf-8")
        self.llm = llm or scripted()
        with patch.object(Command, "client", lambda command, config: self.llm):
            call_command("try_deepseek_letters", str(source), out=str(self.out), stdout=text, **options)
        return text.getvalue()

    def answers(self, key="t01"):
        return json.loads((self.out / f"{key}.json").read_text(encoding="utf-8"))

    def test_every_step_is_done_and_nothing_stays(self):
        before = (AISettings.load().classify_replies, TemplateSet.objects.count())
        found = {"where": "email1", "kind": "THEM", "severity": "warn", "quote": "tore", "problem_zh": "语气重了"}
        self.run_trial(company(), company("t02", "NOT_INTERESTED", "other.example"), llm=scripted(**{"outreach.super_check": {"problems": [found]}}))
        out = self.answers()
        self.assertEqual(len(out["五封"]["letters"]), 5)
        self.assertEqual(len(out["超级开发信"]["letters"]), 2)
        for name, count in (("五封_de", 5), ("五封_fr", 5), ("超级开发信_de", 2), ("超级开发信_fr", 2)):
            self.assertEqual(len(out[name]["letters"]), count, name)
        self.assertIn("[POSTER]", out["超级开发信_de"]["letters"][1]["body"])
        self.assertEqual([row["problem_zh"] for row in out["超级开发信"]["ai_check"]], ["语气重了"])
        self.assertEqual(out["超级开发信"]["poster"]["headline"], ["Seat fabric", "tearing?"])
        card = out["超级开发信"]["product_card"]  # 写信时给模型看的那张，原样
        self.assertTrue(card.startswith("Reinforced Padded Camping Chair（"), card)
        self.assertIn("钢管 Ø19×1 mm", card)
        self.assertNotIn("COMPANY FACTS", card)
        self.assertEqual((out["发前检查"], out["回信分类"]), ({"problems": [], "summary_zh": "没问题"}, {"label": "INTERESTED", "summary_zh": "要目录"}))
        self.assertEqual(out["回信草稿"]["body"], REPLY["body"])
        self.assertNotIn("回信草稿", self.answers("t02"))  # 不感兴趣的不用回；分类对不对不影响这里
        self.assertEqual({call["step"] for call in out["calls"]}, set(out) - {"key", "company", "calls"})
        self.assertEqual((LeadCompany.objects.count(), Sequence.objects.count(), OutboundMessage.objects.count(), InboundMessage.objects.count()), (0, 0, 0, 0))
        self.assertEqual((AISettings.load().classify_replies, TemplateSet.objects.count()), before)

    def test_the_expected_answer_is_not_shown_to_the_model(self):
        self.run_trial(company(label="QUESTION"))
        self.assertFalse([call.task for call in self.llm.calls if "expected_label" in call.user or "审核看点" in call.user])
        reply = next(call for call in self.llm.calls if call.task == "outreach.reply_draft")
        self.assertIn("OUR EMAIL (the one they replied to)", reply.user)

    def test_a_step_that_fails_is_written_down_and_the_rest_goes_on(self):
        def broken(request):
            raise LLMError("SCHEMA_MISMATCH", "两次都没按格式回答")

        said = self.run_trial(company(), llm=scripted(**{"outreach.letter_check": broken, "outreach.classify_reply": broken, "outreach.super_letter": broken}))
        out = self.answers()
        self.assertIn("两次都没按格式回答", out["发前检查"]["failed"])
        self.assertIn("failed", out["回信分类"])
        self.assertIn("failed", out["超级开发信"])
        self.assertEqual((out["回信草稿"]["body"], len(out["五封_fr"]["letters"])), (REPLY["body"], 5))
        self.assertIn("发前检查", said)

    def test_no_problem_found_means_no_super_letter(self):
        self.run_trial(company(), llm=scripted(**{"outreach.super_pains": {"items": [{**PAIN, "evidence_ids": []}]}}))
        self.assertIn("skipped", self.answers()["超级开发信"])
        self.assertNotIn("超级开发信_de", self.answers())

    def test_every_draft_and_what_was_found_is_kept(self):
        """第一稿重写以后就看不到了，这里要留着；程序查的和 AI 查的分开。"""
        moved = {"where": "reply", "quote": "9 years", "about_zh": "椅子", "source": "", "source_about_zh": "", "verdict": "NONE", "problem_zh": "没有这个说法"}
        replies, claims = iter([{**REPLY, "body": "9 years. It costs $60."}, REPLY]), iter([[moved], []])
        self.run_trial(company(), llm=scripted(**{"outreach.reply_draft": lambda request: next(replies),
                                                  "outreach.claims_check": lambda request: {"statements": next(claims, [])}}))
        reply = self.answers()["回信草稿"]
        first, last = reply["每一稿"]
        self.assertEqual((reply["重写了几遍"], first["写的"]["body"], last["写的"]["body"], reply["body"]), (1, "9 years. It costs $60.", REPLY["body"], REPLY["body"]))
        self.assertEqual([item["quote"] for item in first["逐条核对_程序"]], ["$60"])
        self.assertEqual([item["quote"] for item in first["逐条核对_AI"]], ["9 years"])
        self.assertEqual((first["逐条核对_AI原始"], last["逐条核对_程序"], last["逐条核对_AI"]), ({"statements": [moved]}, [], []))
        letter = self.answers()["超级开发信"]
        self.assertEqual((letter["重写了几遍"], letter["每一稿"][0]["写信规矩_程序"], letter["每一稿"][0]["原来那道AI检查_原始"]), (0, [], {"problems": []}))
        self.assertNotIn("每一稿", self.answers()["五封"])

    def test_website_questions(self):
        page = {"url": "https://www.other.example/", "title": "Garden", "description": "", "text": "We sell garden chairs."}
        verdict = {"website_matches_company": "yes", "sells_outdoor_furniture": "yes", "company_type": "RETAILER", "product_categories": ["garden chairs"], "scale_signals": [],
                   "suggested_grade": "B", "reason_zh": "卖花园椅", "evidence_ids": ["E1"], "scores": None}
        row = {"key": "g01", "name": "Garden AB", "country_code": "SE", "website_url": "https://www.other.example", "notes": "", "pages": [page]}
        self.run_trial(row, llm=scripted(**{"outreach.verify": verdict}))
        out = self.answers("g01")
        self.assertEqual((out["官网核验"]["suggested_grade"], out["官网核验"]["evidence_ids"], out["分级规则"]), ("B", ["E1"], "默认"))
        self.assertEqual([call.task for call in self.llm.calls], ["outreach.verify"])
        self.assertIn("We sell garden chairs.", self.llm.calls[0].user)
        with self.assertRaisesMessage(CommandError, "不是假域名"):
            self.run_trial({**row, "pages": [{**page, "url": "https://real-shop.com/"}]})

    def test_only_the_super_letter_with_a_chosen_product(self):
        self.run_trial({**company(), "super": {"product": "XY-605A"}})
        out = self.answers()
        self.assertEqual(set(out), {"key", "company", "超级开发信", "calls"})
        self.assertIn("桌面：", out["超级开发信"]["product_card"])
        self.assertNotIn("搭配的产品", out["超级开发信"]["product_card"])

    def test_both_cards_of_a_combination_are_kept(self):
        self.run_trial({**company(), "super": {"product": "XY-605A", "model": "COMBO", "second_product": "XY-118D"}})
        first, _, second = self.answers()["超级开发信"]["product_card"].partition("搭配的产品：")
        self.assertIn("桌面：", first)
        self.assertIn("座面：", second)

    def test_only_some(self):
        self.run_trial(company(), company("t02", domain="other.example"), only=["t02"])
        self.assertEqual([path.name for path in self.out.iterdir()], ["t02.json"])

    def test_table_counts_each_kind_apart(self):
        call = {"step": "五封", "task": "outreach.fill", "ok": True, "format_retries": 0, "blank_answers": 0, "seconds": 2.0, "cost_usd": "0.0010"}
        lost = {"step": "五封", "task": "outreach.fill", "ok": False, "blank_answers": 2, "seconds": 1.0, "error": "x"}
        out = {"key": "t01", "company": "A", "五封": {"failed": "两次都没按格式回答"}, "超级开发信": {"pains": [], "skipped": "没找出能用的痛点"},
               "calls": [call, {**call, "format_retries": 1, "blank_answers": 1}, {**lost, "code": "BAD_RESPONSE"}, {**lost, "code": "TIMEOUT", "blank_answers": 0}]}
        (self.folder / "t01.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        call_command("try_deepseek_letters", "-", out=str(self.folder), table=True)
        table = (self.folder / "总表.md").read_text(encoding="utf-8")
        self.assertIn("| t01 A | 五封 | 4 | 1 | 1 | 1 | 1 | 3 | 6.0 | 0.0020 |", table)
        self.assertIn("| 合计 | | 4 | 1 | 1 | 1 | 1 | 3 |", table)
        self.assertIn("## 没写\n\n- t01 A：超级开发信，没找出能用的痛点", table)
        self.assertIn("## 没做成\n\n- t01 A：五封，两次都没按格式回答", table)

    def test_where_it_refuses_to_run(self):
        with self.assertRaisesMessage(CommandError, "不是假域名"):
            self.run_trial(company(domain="real-shop.com"))
        with override_settings(OUTREACH_ENVIRONMENT="production"), self.assertRaisesMessage(CommandError, "只能在 hq_letters_trial"):
            self.run_trial(company())
        with self.assertRaisesMessage(CommandError, "只试 DeepSeek"):
            self.run_trial(company(), model="gpt-6.2-sol")
