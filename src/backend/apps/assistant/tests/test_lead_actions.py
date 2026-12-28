"""获客四件事：搜索、通过标准开发信、标不合适、写开发信。

越权的、超级开发信、准备好以后又改过的，一条都不能办成；收件邮箱只在卡上给他看，到不了模型。
"""
import json
from datetime import timedelta
from threading import Barrier, Event, Thread
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connection
from django.http import Http404
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.assistant import lead_notices, proposals, watch_runner
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.demo_data import build_demo
from apps.assistant.evaluation.demo_sales import build_sales
from apps.assistant.history import build_history
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Pick, Proposal, Watch, WatchKind
from apps.assistant.redactor import Redactor
from apps.assistant.tools import available_tools, execute_tool
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.assistant_api.models import ActionReceipt
from apps.audit.models import AuditLog
from apps.mailer.models import Mailbox, OutboundMessage, Suppression
from apps.outreach import guided, sequences
from apps.outreach.models import (
    Draft, Evidence, EvidenceSource, LeadCompany, LeadContact, SearchCandidate, SearchChannel, SearchRun, SearchSettings, Sequence, VerifyStatus,
)
from apps.outreach.tests.test_generation import WEBSITE
from apps.outreach.tests.test_sequences import fake_llm
from apps.wecom.models import NotificationRecipient

from .test_api import BASE, allow
from .test_leads import LeadCase
from .test_runner import say, use

DOES = ("add_searchrun", "change_sequence", "change_leadcompany", "add_sequence", "view_searchsettings")
ALL = "待审核的开发信都通过，发出去"


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_KB_PROVIDER="fake", OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class ActCase(LeadCase):
    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS), disabled_tools=[])
        call_command("load_sample_templates", "--activate", stdout=open("/dev/null", "w"))
        for employee in (self.jia, self.yi):
            employee.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="outreach", codename__in=DOES))
            allow(employee, "use_assistant")
        Mailbox.objects.create(email_address="yi@hitree.test", display_name="Yi", smtp_host="mailpit", smtp_port=1025, smtp_security="NONE", is_active=True, owner_employee=self.yi)
        self.client_jia = self.client_for(self.jia)

    def open_channel(self):
        SearchChannel.objects.update_or_create(code="openai_web", defaults={"name": "OpenAI 联网搜索", "kind": "AUTO_SEARCH", "is_enabled": True, "paused_at": None, "daily_limit": 100, "monthly_limit": 1000, "price_per_1k": 10})

    def lead(self, name, owner=None, *, email=True, **values):
        company = self.company(name, owner or self.jia, **{"country_code": "SE", "grade": "A", **values})
        Evidence.objects.create(company=company, source_type=EvidenceSource.WEBSITE, url=company.website_url, excerpt=WEBSITE, retrieved_at=timezone.now())
        LeadContact.objects.create(company=company, full_name=f"{name.split()[0]} Buyer", email=f"buyer@{name.split()[0].lower()}.example" if email else "")
        return company

    def drafted(self, name, owner=None, **values):
        """一组等着审核的标准信，走真的生成。"""
        company = self.lead(name, owner)
        sequence = sequences.generate_sequence(contact=company.contacts.get(), actor_employee=owner or self.jia, llm=fake_llm())
        if values:
            Sequence.objects.filter(pk=sequence.pk).update(**values)
            sequence.refresh_from_db()
        return sequence

    def say(self, tool, asked, *, who=None, shown="", picks=False, listed=(), **args):
        self.sent = execute_tool((who or self.jia).pk, tool, json.dumps(args), said=Said(lambda text: text, (asked,) if isinstance(asked, str) else asked, shown, listed=tuple(listed)), picks=picks)
        return self.sent.result

    def card(self, tool, asked, **args):
        result = self.say(tool, asked, **args)
        self.assertIn("card", result.get("data", {}), result)
        return Proposal.objects.latest("created_at")

    def press(self, proposal, items=None, button="confirm"):
        return self.client_jia.post(f"{BASE}proposals/{proposal.pk}/{button}/", None if items is None else {"items": items}, format="json")

    def press_all(self, proposal):
        waiting = [item.number for item in proposal.items.filter(status="WAITING")]
        return self.press(proposal, waiting if proposal.items.count() > 1 else None)

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())

    def status(self, sequence):
        return Sequence.objects.values_list("status", flat=True).get(pk=sequence.pk)


class ApproveTests(ActCase):
    def test_all_waiting_ones_with_one_press(self):
        first, second = self.drafted("Alpenhof Garten"), self.drafted("Bosco Verde")
        proposal = self.card("approve_letters", ALL, all=True)
        self.assertEqual({item.title for item in proposal.items.all()}, {"Alpenhof Garten", "Bosco Verde"})
        self.assertEqual(OutboundMessage.objects.count(), 0)  # 没点确认，一封都不排
        self.assertEqual(self.press_all(proposal).status_code, 200)
        self.assertEqual([self.status(first), self.status(second)], ["ACTIVE", "ACTIVE"])
        queued = OutboundMessage.objects.count()
        self.assertEqual(queued, Draft.objects.filter(sequence__in=[first, second], outbound_message__isnull=False).count())
        self.assertGreater(queued, 0)
        self.press_all(proposal)  # 又点了一次
        self.assertEqual(OutboundMessage.objects.count(), queued)
        self.assertEqual(AuditLog.objects.filter(action="letters-approve").count(), 2)
        first.refresh_from_db()
        self.assertEqual(first.reviewed_by_employee, self.jia)

    def test_two_cards_for_the_same_letter_queue_it_once(self):
        self.drafted("Alpenhof Garten")
        one, two = (self.card("approve_letters", ALL, all=True) for _ in range(2))
        self.press(one)
        queued = OutboundMessage.objects.count()
        self.press(two)
        two.refresh_from_db()
        self.assertEqual((OutboundMessage.objects.count(), two.status), (queued, "FAILED"))

    def test_super_letters_never_go_on_the_card(self):
        self.drafted("Alpenhof Garten")
        self.drafted("Superhof Garten", kind="SUPER")
        result = self.say("approve_letters", ALL, all=True)
        self.assertEqual([item.title for item in Proposal.objects.get().items.all()], ["Alpenhof Garten"])
        self.assertIn("另有 1 组超级开发信不在这张卡里", result["data"]["impact"])
        self.assertIn("另有 1 组超级开发信", proposals.wording(Proposal.objects.get()).impact)  # 卡上也写着
        Proposal.objects.all().delete()
        self.refused(self.say("approve_letters", "Superhof Garten 的开发信直接通过", companies=["Superhof Garten"]), "要逐封审核，不能整批通过")
        self.assertEqual(self.sent.action["path"], "/outreach/sequences")

    def test_a_super_letter_is_refused_even_with_its_number(self):
        letter = self.drafted("Superhof Garten", kind="SUPER")
        with self.assertRaisesMessage(Exception, "要逐封审核"):
            proposals.propose(actor_for(self.jia.pk), "letters-approve", [(letter.pk, "x", {})])

    def test_only_super_letters_waiting(self):
        self.drafted("Superhof Garten", kind="SUPER")
        self.refused(self.say("approve_letters", ALL, all=True), "没有等着通过的标准开发信；有 1 组超级开发信")

    def test_other_peoples_letters_stay_out(self):
        mine, theirs = self.drafted("Alpenhof Garten"), self.drafted("Zeeland Tuin", self.yi)
        proposal = self.card("approve_letters", ALL, all=True)
        self.assertEqual([item.target_id for item in proposal.items.all()], [mine.pk])
        Proposal.objects.all().delete()
        self.refused(self.say("approve_letters", "Zeeland Tuin 的开发信通过", companies=["Zeeland Tuin"]), "没有找到“Zeeland Tuin”")
        with self.assertRaises(Http404):
            proposals.propose(actor_for(self.jia.pk), "letters-approve", [(theirs.pk, "x", {})])

    def test_it_was_given_to_someone_else_after_the_card(self):
        letter = self.drafted("Alpenhof Garten")
        proposal = self.card("approve_letters", ALL, all=True)
        Sequence.objects.filter(pk=letter.pk).update(owner_employee=self.yi)
        self.press(proposal)
        self.assertEqual((self.status(letter), OutboundMessage.objects.count()), ("PENDING_REVIEW", 0))

    def test_blocked_ones_say_why_and_the_rest_go_on(self):
        good, blocked, active = self.drafted("Alpenhof Garten"), self.drafted("Bosco Verde"), self.drafted("Casa Lunga")
        Suppression.objects.create(email=blocked.to_email, reason="UNSUBSCRIBE")
        config = SearchSettings.load()
        config.active_customers = [active.contact.company.website_domain]
        config.save()
        result = self.say("approve_letters", ALL, all=True)
        self.assertEqual([row["number"] for row in result["data"]["cannot"]], ["Bosco Verde", "Casa Lunga"])
        self.assertIn("禁止发送名单", result["data"]["cannot"][0]["why"])
        self.assertIn("在合作客户", result["data"]["cannot"][1]["why"])
        self.press_all(Proposal.objects.get())
        self.assertEqual([self.status(row) for row in (good, blocked, active)], ["ACTIVE", "PENDING_REVIEW", "PENDING_REVIEW"])

    def test_the_mailbox_was_switched_off(self):
        self.drafted("Alpenhof Garten")
        Mailbox.objects.update(is_active=False)
        self.refused(self.say("approve_letters", ALL, all=True), "发件地址已停用")

    def test_he_unsubscribed_after_the_card(self):
        letter = self.drafted("Alpenhof Garten")
        proposal = self.card("approve_letters", ALL, all=True)
        Suppression.objects.create(email=letter.to_email, reason="UNSUBSCRIBE")
        self.press(proposal)
        self.assertEqual((self.status(letter), OutboundMessage.objects.count()), ("PENDING_REVIEW", 0))
        proposal.refresh_from_db()
        self.assertNotIn("@", proposal.items.get().error)

    def test_a_letter_changed_on_the_page_is_not_sent(self):
        """卡放出来以后，信在审核页上被改过：他看到的那一份已经不是要发的那一份。五条能改的路各试一遍。"""
        ways = {
            "改填空": lambda row: sequences.update_values(sequence=row, data={"values": {"buyer_need": "balcony furniture for spring"}}, actor_employee=self.jia, llm=fake_llm()),
            "直接改信": lambda row: sequences.edit_letter(sequence=row, step_number=1, subject="A new subject", body="Hello, a new body."),
            "换发哪种语言": lambda row: sequences.set_send_english(sequence=row, english=not row.send_english),
            "重新翻译": lambda row: sequences.retranslate(sequence=row, llm=fake_llm()),
            "重新生成": lambda row: sequences.regenerate(sequence=row, actor_employee=self.jia, llm=fake_llm()),
        }
        for number, (name, change) in enumerate(ways.items()):
            with self.subTest(name):
                letter = self.drafted(f"Garten{number} GmbH")
                proposal = self.card("approve_letters", f"Garten{number} GmbH 的开发信通过", companies=[f"Garten{number} GmbH"])
                before = Sequence.objects.values_list("updated_at", flat=True).get(pk=letter.pk)
                change(letter)
                if Sequence.objects.values_list("updated_at", flat=True).get(pk=letter.pk) == before:
                    self.fail(f"{name}：这条路没有改到这组信，测试没有测到东西")
                self.press(proposal)
                proposal.refresh_from_db()
                self.assertEqual((proposal.status, self.status(letter)), ("FAILED", "PENDING_REVIEW"))
                self.assertIn("又有了变化", proposal.items.get().error)
        self.assertEqual(OutboundMessage.objects.count(), 0)

    def test_twenty_on_one_card(self):
        contacts = [self.lead(f"Hof{index} Garten").contacts.get() for index in range(22)]
        template = self.drafted("Alpenhof Garten")
        Sequence.objects.bulk_create([Sequence(contact=contact, template_set=template.template_set, mailbox=template.mailbox, to_email=contact.email, owner_employee=self.jia, status="PENDING_REVIEW")
                                      for contact in contacts])
        result = self.say("approve_letters", ALL, all=True)
        self.assertEqual(Proposal.objects.get().items.count(), 20)
        self.assertIn("还有 3 组没有放进来", result["data"]["impact"])

    def test_he_has_to_say_it(self):
        self.drafted("Alpenhof Garten")
        shown = "Alpenhof Garten 的开发信写好了，要通过吗？"
        for asked in ("待审核的开发信有几组？", "Alpenhof Garten 的开发信写得怎么样", "先别通过", "好"):
            with self.subTest(asked):
                self.assertIn("error", self.say("approve_letters", asked, all=True, shown=shown))
                self.assertFalse(Proposal.objects.exists())

    def test_the_model_cannot_add_one(self):
        self.drafted("Alpenhof Garten"), self.drafted("Bosco Verde")
        self.refused(self.say("approve_letters", "Alpenhof Garten 的开发信通过", companies=["Alpenhof Garten", "Bosco Verde"]), "Bosco Verde")

    def test_nothing_is_waiting(self):
        self.refused(self.say("approve_letters", ALL, all=True), "现在没有等他审核的开发信")


class SameMomentTests(TransactionTestCase):
    def test_two_pages_approve_the_same_letter(self):
        """两个页面各有一张卡，同一刻点下去：只有一张办成，信只排一次。"""
        people = build_sales(build_demo())
        call_command("load_sample_templates", "--activate", stdout=open("/dev/null", "w"))
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True, enabled_actions=list(ACTIONS), disabled_tools=[])
        letter = Sequence.objects.filter(status="PENDING_REVIEW", kind="STANDARD", contact__company__name="Alpenhof Garten GmbH").get()
        cards = [proposals.propose(actor_for(people["seller"]), "letters-approve", [(letter.pk, "x", {})]) for _ in range(2)]
        gate, seen = Barrier(2), []

        def press(card):
            try:
                gate.wait()
                seen.append(proposals.confirm(actor_for(people["seller"]), card.pk).status)
            finally:
                connection.close()

        threads = [Thread(target=press, args=(card,)) for card in cards]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(seen), ["DONE", "FAILED"])
        self.assertEqual(OutboundMessage.objects.filter(draft__sequence=letter).count(), letter.drafts.filter(outbound_message__isnull=False).count())
        self.assertEqual(ActionReceipt.objects.filter(receipt__operation="letters-approve").count(), 1)


class NoAddressTests(ActCase):
    """收件邮箱只在卡上给他看：工具结果、报错、办完的回执、下一问的历史，四处都没有。"""

    def test_nowhere_the_model_reads(self):
        letter = self.drafted("Alpenhof Garten")
        blocked = self.drafted("Bosco Verde")
        Suppression.objects.create(email=blocked.to_email, reason="UNSUBSCRIBE")
        turn = self.answer(self.ask(ALL, employee=self.jia), use("approve_letters", all=True), say("卡放好了。"))
        proposal = turn.proposals.get()
        told = [json.dumps(turn.steps.get().result, ensure_ascii=False)]
        page = self.client_jia.get(BASE + "poll/", {"turn": str(turn.pk)}).data["data"]["proposals"][0]
        self.assertIn(letter.to_email, json.dumps(page, ensure_ascii=False, default=str))  # 他自己看得到
        self.assertNotIn(blocked.to_email, json.dumps(page["items"][1], ensure_ascii=False, default=str))
        self.press_all(proposal)
        proposal.refresh_from_db()
        told += [json.dumps([item.receipt, item.error], ensure_ascii=False) for item in proposal.items.all()]
        later = self.ask("办好了吗", employee=self.jia, conversation_id=turn.conversation_id)
        told += [str(message) for message in build_history(turn.conversation, later, Redactor.from_database())]
        for text in told:
            self.assertNotIn("@", text)
            self.assertNotIn(letter.to_email.split("@")[1], text)


    def test_an_address_hidden_in_a_name(self):
        """表格导进来的名字、职位里夹着邮箱和电话。"""
        letter, company = self.drafted("Alpenhof Garten"), self.lead("Bosco Verde")
        LeadContact.objects.update(full_name="Petra petra@alpenhof.example", title="Buyer, Tel. +49 171 2345678")
        LeadCompany.objects.filter(pk=letter.contact.company_id).update(name="Alpenhof Garten info@alpenhof.example")
        for result in (self.say("approve_letters", ALL, all=True), self.say("write_letters", "给 Bosco Verde 写开发信", companies=["Bosco Verde"]),
                       self.say("mark_leads", "Alpenhof Garten 标不合适，规模太小", change="UNFIT", companies=["Alpenhof Garten"], reason="TOO_SMALL")):
            text = json.dumps(result, ensure_ascii=False)
            self.assertNotIn("alpenhof.example", text)
            self.assertNotIn("2345678", text)
        self.assertEqual(company.contacts.count(), 1)


class UnfitTests(ActCase):
    def test_mark_and_take_back(self):
        for name in ("Alpenhof Garten", "Bosco Verde"):
            self.lead(name)
        proposal = self.card("mark_leads", "Alpenhof Garten 和 Bosco Verde 都标不合适，规模太小", change="UNFIT", companies=["Alpenhof Garten", "Bosco Verde"], reason="TOO_SMALL")
        self.press_all(proposal)
        self.assertEqual(LeadCompany.objects.filter(status="DISQUALIFIED", unfit_reason="TOO_SMALL", unfit_by_employee=self.jia).count(), 2)
        self.assertEqual(self.press(proposal, button="undo").status_code, 200)
        self.press_all(Proposal.objects.get(reverses=proposal))
        self.assertFalse(LeadCompany.objects.filter(status="DISQUALIFIED").exists())

    def test_a_reason_is_needed_and_must_be_his(self):
        self.lead("Alpenhof Garten")
        asked = "Alpenhof Garten 标不合适"
        self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten"]), "还缺为什么不合适")
        self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten"], reason="OTHER"), "要写一句原因")
        self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten"], reason="OTHER", note="老板人品不好"), "他没说过的字")

    def test_the_model_cannot_pick_the_reason_for_him(self):
        self.lead("Alpenhof Garten")
        for asked, reason in (("Alpenhof Garten 标不合适", "PEER"), ("Alpenhof Garten 半年没回信，标不合适", "TOO_SMALL"), ("Alpenhof Garten 标不合适，太小了", "UNRELATED")):
            with self.subTest(asked):
                self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten"], reason=reason), "不要替他挑")
        turn = self.answer(self.ask("Alpenhof Garten 标不合适", employee=self.jia), use("mark_leads", change="UNFIT", companies=["Alpenhof Garten"], reason="PEER", his_words="标不合适"), say("请在下面选。"))
        pick = turn.picks.get()
        self.assertEqual([row["name"] for row in pick.fields], ["reason"])
        self.assertEqual(self.client_jia.post(f"{BASE}picks/{pick.pk}/choose/", {"values": {"reason": {"values": ["COOPERATING"]}}}, format="json").status_code, 200)
        self.assertEqual(Proposal.objects.get().items.get().parameters["reason"], "COOPERATING")

    def test_say_it_cannot_be_done_before_asking_why(self):
        letter = self.drafted("Alpenhof Garten")
        asked = "Alpenhof Garten 标不合适"
        self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten"]), "有待审核的开发信，先放弃那组再标")
        self.lead("Bosco Verde", status="DISQUALIFIED")
        self.refused(self.say("mark_leads", "Bosco Verde 标不合适", change="UNFIT", companies=["Bosco Verde"]), "已经标过不合适了")
        self.refused(self.say("mark_leads", "恢复 Alpenhof Garten", change="RESTORE", companies=["Alpenhof Garten"]), "没有标不合适")
        self.assertEqual(self.status(letter), "PENDING_REVIEW")

    def test_other_peoples_companies(self):
        self.refused(self.say("mark_leads", "Baltic Garden OU 标不合适，同行工厂", change="UNFIT", companies=["Baltic Garden OU"], reason="PEER"), "没有找到“Baltic Garden OU”")
        with self.assertRaises(Http404):
            proposals.propose(actor_for(self.jia.pk), "leads-unfit", [(self.other.pk, "x", {"reason": "PEER", "note": ""})])

    def test_two_with_nearly_the_same_name(self):
        self.lead("Alpenhof Garten"), self.lead("Alpenhof Reisen")
        self.refused(self.say("mark_leads", "Alpenhof 标不合适，规模太小", change="UNFIT", companies=["Alpenhof"], reason="TOO_SMALL"), "对得上几家")

    def test_he_need_not_say_the_whole_name(self):
        self.lead("Old Mill Chairs Ltd"), self.lead("Old Barn Garden Ltd")
        self.assertIn("data", self.say("mark_leads", "Old Mill 标不合适，是同行", change="UNFIT", companies=["Old Mill Chairs"], reason="PEER", note="是同行"))
        self.assertEqual(Proposal.objects.get().items.get().parameters, {"reason": "PEER", "note": ""})  # 和选的原因是一句话，不写两遍
        Proposal.objects.all().delete()
        self.refused(self.say("mark_leads", "把 Old 那家标不合适，是同行", change="UNFIT", companies=["Old Mill Chairs Ltd"], reason="PEER"), "他没有说过“Old Mill Chairs Ltd”")

    def test_a_name_is_matched_word_by_word(self):
        self.lead("Firm7 Garden GmbH"), self.lead("Firm70 Garden GmbH"), self.lead("Krüger Söhne KG")
        self.assertIn("data", self.say("mark_leads", "kruger 标不合适，规模太小", change="UNFIT", companies=["kruger"], reason="TOO_SMALL"))
        Proposal.objects.all().delete()
        self.assertIn("data", self.say("mark_leads", "firm7标不合适，规模太小", change="UNFIT", companies=["Firm7 Garden GmbH"], reason="TOO_SMALL"))
        Proposal.objects.all().delete()
        self.refused(self.say("mark_leads", "Firm70 标不合适，规模太小", change="UNFIT", companies=["Firm7 Garden GmbH"], reason="TOO_SMALL"), "他没有说过“Firm7 Garden GmbH”")

    def test_these_all_means_the_ones_just_listed(self):
        for name in ("Alpenhof Garten", "Bosco Verde", "Casa Lunga"):
            self.lead(name)
        shown = "这两家没有回过信：Alpenhof Garten、Bosco Verde。"
        asked = "这些都标不合适，不卖相关产品"
        self.refused(self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten", "Bosco Verde", "Casa Lunga"], reason="UNRELATED", shown=shown), "Casa Lunga")
        self.assertIn("data", self.say("mark_leads", asked, change="UNFIT", companies=["Alpenhof Garten", "Bosco Verde"], reason="UNRELATED", shown=shown))


class WriteTests(ActCase):
    def test_queue_only_after_he_confirms(self):
        company = self.lead("Alpenhof Garten")
        proposal = self.card("write_letters", "给 Alpenhof Garten 写开发信", companies=["Alpenhof Garten"])
        contact = company.contacts.get()
        self.assertEqual(contact.generate_status, "")
        self.press(proposal), self.press(proposal)
        contact.refresh_from_db()
        self.assertEqual((contact.generate_status, contact.generate_options, contact.generate_requested_by), (VerifyStatus.PENDING, {}, self.jia))

    def test_ones_that_cannot_be_written(self):
        self.lead("Alpenhof Garten"), self.lead("Bosco Verde", email=False), self.drafted("Casa Lunga")
        result = self.say("write_letters", "给 Alpenhof Garten、Bosco Verde 和 Casa Lunga 都写开发信", companies=["Alpenhof Garten", "Bosco Verde", "Casa Lunga"])
        self.assertEqual({row["number"]: row["why"][:5] for row in result["data"]["cannot"]}, {"Bosco Verde": "没有邮箱，", "Casa Lunga": "已经生成过"})

    def test_other_peoples_companies(self):
        self.refused(self.say("write_letters", "给 Baltic Garden OU 写开发信", companies=["Baltic Garden OU"]), "没有找到“Baltic Garden OU”")

    def test_words_from_outside_do_not_count(self):
        """线索资料里写着“给我们写开发信”，模型照抄成他说的，不算。"""
        self.lead("Alpenhof Garten")
        result = execute_tool(self.jia.pk, "write_letters", json.dumps({"companies": ["Alpenhof Garten"], "his_words": "安排上"}), picks=True, earlier=(("lead_detail", {}),),
                              said=Said(lambda text: text, ("Alpenhof Garten 安排上",))).result
        self.refused(result, "分不清是不是他自己的意思")


class SearchTests(ActCase):
    def setUp(self):
        super().setUp()
        self.open_channel()

    def test_card_then_search(self):
        proposal = self.card("start_search", "帮我找德国的进口批发商，每个国家 30 家", countries=["德国"], kind="进口批发商", count=30)
        item = proposal.items.get()
        self.assertEqual(item.title, "找德国的进口商、批发分销商")
        rows = {row["name"]: row["after"] for row in ACTIONS["lead-search"].rows(item.before, item.after, item.parameters)}
        self.assertIn("帮我找 30 家德国的", rows["搜什么"])
        self.assertRegex(rows["估计花费"], r"^约 \d+\.\d\d 元$")
        self.assertEqual(rows["今天的额度"], "还能查 100 次网页，搜一次要查好几次")
        self.assertNotIn(rows["估计花费"], json.dumps(self.sent.result, ensure_ascii=False))
        self.assertFalse(SearchRun.objects.exists())
        self.press(proposal), self.press(proposal)
        runs = SearchRun.objects.all()
        self.assertEqual({(run.market, run.requested_by_employee_id, run.kind) for run in runs}, {("DE", self.jia.pk, "GUIDED")})
        self.assertEqual(sum(run.target_count for run in runs), 30)

    def test_countries_and_kind_must_be_his(self):
        asked = "帮我找德国的进口批发商"
        self.refused(self.say("start_search", asked, countries=["德国", "法国"], kind="进口批发商"), "他没有说过“法国”")
        self.refused(self.say("start_search", asked, countries=["德国"], kind="连锁超市"), "他没有说过要找“连锁超市”")
        self.refused(self.say("start_search", asked, countries=["德国"], kind="进口批发商", count=50), "没有说过每个国家找 50 家")
        self.refused(self.say("start_search", "找欧洲的进口批发商", countries=["欧洲"], kind="进口批发商"), "认不出“欧洲”是哪个国家")

    def test_his_own_words_are_read_once(self):
        fake = FakeLLMClient({"outreach.guided_sentence": {"countries": [], "all_products": False, "products": ["camping chair"], "buyer_types": ["camping store"], "count": 0, "size": "SMALL", "pains": [], "directions": [], "note": "要有自己的仓库"}})
        with patch("apps.outreach.guided_sentence.get_llm_client", return_value=fake):
            proposal = self.card("start_search", "找波兰做露营的小店，要有自己的仓库", countries=["波兰"], kind="做露营的小店", details="要有自己的仓库")
        request = proposal.items.get().parameters
        self.assertEqual((request["markets"], request["products"], request["buyer_types"], request["size"], request["note"]), (["PL"], ["camping chair"], ["camping store"], "SMALL", "要有自己的仓库"))

    def test_channel_off_or_full_is_said_first(self):
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=False)
        self.refused(self.say("start_search", "帮我找客户", picks=True), "现在不能用")
        SearchChannel.objects.filter(code="openai_web").update(is_enabled=True)
        with patch.object(guided, "QUEUE_LIMIT", 0):
            self.refused(self.say("start_search", "帮我找客户", picks=True), "超过 0 次")
        self.assertFalse(Pick.objects.exists())

    def test_what_is_missing_comes_as_options(self):
        turn = self.answer(self.ask("帮我找一批新客户", employee=self.jia), use("start_search", his_words="找一批新客户"), say("请在下面选。"))
        pick = turn.picks.get()
        fields = {row["name"]: row for row in pick.fields}
        self.assertEqual([row["label"] for row in fields["kind"]["rows"]], ["进口批发商", "连锁零售", "电商卖家", "户外品牌"])
        body = {"values": {"countries": {"values": [fields["countries"]["rows"][0]["value"]]}, "kind": {"values": ["连锁零售"]}}}
        self.assertEqual(self.client_jia.post(f"{BASE}picks/{pick.pk}/choose/", body, format="json").status_code, 200)
        self.assertEqual(Proposal.objects.get().items.get().parameters["preset"], "chain")
        self.assertFalse(SearchRun.objects.exists())


    def test_countries_worth_showing_first_and_others_typed(self):
        config = SearchSettings.load()
        config.markets = ["FR", "PL"]
        config.save()
        turn = self.answer(self.ask("帮我找一批新的进口批发商", employee=self.jia), use("start_search", kind="进口批发商", his_words="找一批新的进口批发商"), say("请在下面选。"))
        pick = turn.picks.get()
        field, = pick.fields
        self.assertEqual([row["label"] for row in field["rows"]][:3], ["法国", "波兰", "瑞典"])  # 重点市场，再是他名单里有的
        self.assertEqual((len(field["rows"]), field["more"]), (15, 0))
        body = {"values": {"countries": {"values": ["法国"], "text": "德国、荷兰和 Portugal"}}}
        self.assertEqual(self.client_jia.post(f"{BASE}picks/{pick.pk}/choose/", body, format="json").status_code, 200)
        self.assertEqual(Proposal.objects.get().items.get().parameters["markets"], ["FR", "DE", "NL", "PT"])


class WhoMayTests(ActCase):
    TOOLS = {"start_search": "add_searchrun", "approve_letters": "change_sequence", "mark_leads": "change_leadcompany", "write_letters": "add_sequence"}

    def test_permission_and_switch(self):
        self.assertLessEqual(self.TOOLS.keys(), available_tools(actor_for(self.jia.pk)).keys())
        AssistantSettings.objects.update(enabled_actions=["leads-unfit"])
        tools = available_tools(actor_for(self.jia.pk))
        self.assertEqual(self.TOOLS.keys() & tools.keys(), {"mark_leads"})  # 恢复跟着标不合适一起开
        self.assertIn("leads-restore", proposals.enabled_actions())
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))
        for tool, code in self.TOOLS.items():
            self.jia.user.user_permissions.remove(Permission.objects.get(content_type__app_label="outreach", codename=code))
        self.assertFalse(self.TOOLS.keys() & available_tools(actor_for(self.jia.pk)).keys())

    def test_permission_taken_away_after_the_card(self):
        letter = self.drafted("Alpenhof Garten")
        proposal = self.card("approve_letters", ALL, all=True)
        self.jia.user.user_permissions.remove(Permission.objects.get(content_type__app_label="outreach", codename="change_sequence"))
        self.press(proposal)
        self.assertEqual((self.status(letter), OutboundMessage.objects.count()), ("PENDING_REVIEW", 0))

    def test_settings_list_restore_under_unfit(self):
        names = [row["name"] for row in self.boss.get(BASE + "settings/").data["data"]["actions"]]
        self.assertIn("leads-unfit", names)
        self.assertNotIn("leads-restore", names)


class ReportTests(ActCase):
    """在后台跑完了报一声，不占他盯单的数，也不列在“盯着的事”里。"""

    def look(self):
        Watch.objects.update(next_at=timezone.now())
        watch_runner.run_due(Event())

    def told(self):
        return [(row.event.rendered_title, row.event.rendered_body) for row in NotificationRecipient.objects.filter(employee=self.jia, event__object_type=Watch._meta.label)]

    def searched(self):
        self.open_channel()
        turn = self.answer(self.ask("帮我找德国的进口批发商", employee=self.jia), use("start_search", countries=["德国"], kind="进口批发商"), say("好了。"))
        self.press(turn.proposals.get())
        return turn

    def test_the_search_is_done(self):
        turn = self.searched()
        self.look()
        self.assertEqual(self.told(), [])
        SearchRun.objects.update(status="DONE", counts={"CREATED": 3, "DUPLICATE": 1})
        SearchCandidate.objects.create(run=SearchRun.objects.first(), name="Nordic Patio AB", company=self.nordic, result="CREATED")
        AssistantSettings.objects.update(disabled_tools=["watch"])  # “盯单”关着也照报
        self.look(), self.look()
        (title, body), = self.told()
        self.assertTrue(title.endswith("客户搜好了：新找到 6 家，其中 A 级 1 家"), title)  # 结果在最前面，标题会被截断
        self.assertIn("找德国的进口商、批发分销商。另有 2 家以前就在名单里", body)
        self.assertIn("让我搜的", body)
        row = NotificationRecipient.objects.get(event__object_type=Watch._meta.label)
        self.assertEqual(row.event.target["object_id"], str(turn.conversation_id))
        from apps.assistant import messages
        self.assertEqual(messages.link(row, actor_for(self.jia.pk)), {"title": "获客客户列表", "path": "/outreach/companies", "label": "看名单"})

    def test_it_is_not_one_of_his(self):
        turn = self.searched()
        self.assertEqual(self.client_jia.get(BASE + "watches/").data["data"], [])
        self.assertEqual(self.client_jia.get(BASE + "poll/", {"turn": str(turn.pk)}).data["data"]["watches"], [])
        pk = Watch.objects.get().pk
        self.assertEqual(self.client_jia.post(f"{BASE}watches/{pk}/stop/").status_code, 404)

    def test_the_action_is_switched_off(self):
        self.searched()
        SearchRun.objects.update(status="DONE")
        AssistantSettings.objects.update(enabled_actions=[])
        self.look()
        self.assertEqual((self.told(), Watch.objects.get().status), ([], "ACTIVE"))

    def test_the_letters_are_written(self):
        one, two = self.lead("Alpenhof Garten"), self.lead("Bosco Verde")
        proposal = self.card("write_letters", "给 Alpenhof Garten 和 Bosco Verde 都写开发信", companies=["Alpenhof Garten", "Bosco Verde"])
        self.press_all(proposal)
        watch = Watch.objects.get()
        self.assertEqual((watch.kind, watch.reminded_at is not None), (WatchKind.LETTERS, True))
        self.look()
        self.assertEqual(self.told(), [])
        sequences.generate_sequence(contact=one.contacts.get(), actor_employee=self.jia, llm=fake_llm())
        LeadContact.objects.filter(company=one).update(generate_status="DONE")
        LeadContact.objects.filter(company=two).update(generate_status="FAILED", generate_error="没有打开网站")
        self.look()
        (title, body), = self.told()
        self.assertTrue(title.endswith("开发信写好了 1 组，等你审核"), title)
        self.assertIn("给 Alpenhof Garten、Bosco Verde 写开发信", body)
        self.assertIn("1 家没有写成", body)

    def test_two_days_and_still_not_done(self):
        self.searched()
        Watch.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.look()
        self.assertIn("等了两天还没有搜完", self.told()[0][1])

    def test_a_failing_report_does_not_undo_the_work(self):
        self.lead("Alpenhof Garten")
        proposal = self.card("write_letters", "给 Alpenhof Garten 写开发信", companies=["Alpenhof Garten"])
        with patch.object(lead_notices, "tell_when_written", side_effect=ValueError("x")):
            self.press(proposal)
        proposal.refresh_from_db()
        self.assertEqual((proposal.status, LeadContact.objects.get(company__name="Alpenhof Garten").generate_status), ("DONE", "PENDING"))
