from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, SecurityMode, SendSettings, Suppression
from apps.mailer.queue import process_next
from apps.mailer.transport.base import GuardedSender
from apps.mailer.transport.fake import FakeMailSender
from apps.organizations.models import Employee
from apps.outreach import sequences
from apps.outreach.generation.render import fill_text
from apps.outreach.models import Draft, Evidence, EvidenceSource, LeadCompany, LeadContact, Sequence, TemplateLetter

from .test_api import grant
from .test_generation import RESEARCH, WEBSITE, fill

BASE = "/api/v1/outreach"
WORKDAY = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Europe/Stockholm"))


def translate(request):
    subject, body = request.user.split("\n\nBODY:\n", 1)
    return {"subject_zh": "【中】" + subject.removeprefix("SUBJECT:\n"), "body_zh": "【中】" + body}


def fake_llm(**fill_kwargs):
    data = fill(paragraph="Your 2027 balcony collection caught my eye.", refs=("E2",), **fill_kwargs)
    data.update(product_category_zh="铝制小餐桌椅", buyer_need_zh="小阳台家具", custom_paragraph_zh="注意到你们 2027 年的阳台系列。")
    return FakeLLMClient({"outreach.research": RESEARCH, "outreach.fill": data, "outreach.translate_template": translate})


class Fixture:
    def make_world(self):
        call_command("load_sample_templates", "--activate", stdout=open("/dev/null", "w"))
        user = get_user_model().objects.create_user(username=f"seq_{uuid4().hex[:6]}")
        self.employee = Employee.objects.create(user=user, employee_code=f"SEQ{uuid4().hex[:4].upper()}", display_name="审核员",
                                                email="lily@hitree.com")
        self.user = user
        self.mailbox = Mailbox.objects.create(email_address="lily@hitree.test", display_name="Lily Chen", username="",
                                              smtp_host="mailpit", smtp_port=1025, smtp_security=SecurityMode.NONE,
                                              is_active=True, owner_employee=self.employee)
        self.company = LeadCompany.objects.create(name="Nordic Patio AB", website_url="https://nordicpatio.example",
                                                  country_code="SE", owner_employee=self.employee)
        Evidence.objects.create(company=self.company, source_type=EvidenceSource.WEBSITE, url="https://nordicpatio.example",
                                excerpt=WEBSITE, retrieved_at=timezone.now())
        self.contact = LeadContact.objects.create(company=self.company, full_name="Anna Lind", email="anna@nordicpatio.example")


class RenderTests(TestCase):
    def test_mailbox_signature_replaces_sign_off(self):
        from apps.outreach.generation.render import RenderedLetter
        letter = RenderedLetter(step_number=1, day_offset=0, variant="STANDARD", subject="S",
                                body="Hi Anna,\n\nBest regards,\nLily Chen\nHitree", body_zh="你好\n\n此致\nLily Chen\nHitree",
                                subject_zh="", emphasis=())
        values = {"sender_name": "Lily Chen", "sender_company": "Hitree"}
        out = sequences.with_signature([letter], "{{sender_name}} | Sales\nZhejiang Hitree Leisure Products Co., Ltd", values)
        self.assertEqual(out[0].body, "Hi Anna,\n\nBest regards,\nLily Chen | Sales\nZhejiang Hitree Leisure Products Co., Ltd")
        self.assertTrue(out[0].body_zh.endswith("此致\nLily Chen | Sales\nZhejiang Hitree Leisure Products Co., Ltd"))
        self.assertEqual(sequences.with_signature([letter], "  ", values)[0].body, letter.body)
        # 签名里没有名字：名字保留在签名上一行
        self.assertTrue(sequences.with_signature([letter], "Hitree", values)[0].body.endswith("Best regards,\nLily Chen\nHitree"))
        self.assertTrue(sequences.with_signature([letter], "Lily Chen | Sales", values)[0].body.endswith("Best regards,\nLily Chen | Sales"))

    def test_fill_text_drops_empty_custom_paragraph_line(self):
        text = "Hi {{contact_name}},\n\n{{custom_paragraph}}\n\nThanks"
        self.assertEqual(fill_text(text, {"contact_name": "Anna", "custom_paragraph": ""}), "Hi Anna,\n\nThanks")
        self.assertEqual(fill_text(text, {"contact_name": "Anna", "custom_paragraph": "Nice."}), "Hi Anna,\n\nNice.\n\nThanks")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"],
                   OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class SequenceFlowTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()
        config = SendSettings.load()
        config.min_gap_seconds = config.max_gap_seconds = 0
        config.save()

    def generate(self, **kwargs):
        return sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm(**kwargs))

    def test_generate_renders_five_letters_with_chinese(self):
        sequence = self.generate()
        drafts = list(sequence.drafts.order_by("step_number"))
        self.assertEqual((sequence.status, len(drafts), sequence.mailbox, sequence.language_code), ("PENDING_REVIEW", 5, self.mailbox, "en"))
        first = drafts[0]
        self.assertEqual(first.subject, "Aluminium bistro sets for Nordic Patio")
        self.assertIn("Hi Anna,", first.body)
        self.assertIn("Your 2027 balcony collection caught my eye.", first.body)
        self.assertNotIn("{{", "".join(d.subject + d.body for d in drafts))
        self.assertTrue(first.subject_zh.startswith("【中】"))
        self.assertEqual(sequence.generation["emphasis"]["1"], ["Would it be useful if I sent a short selection of designs that could sit alongside your current range?"])
        self.assertEqual(sequence.generation["emphasis"]["2"], [])
        self.assertIn("铝制小餐桌椅", first.subject_zh)
        # 模板的中文对照缓存在模板信上，第二次不再翻译
        self.assertTrue(TemplateLetter.objects.exclude(zh_source_hash="").exists())

        with self.assertRaises(ValidationError):  # 同一邮箱不能有两组没结束的
            self.generate()

    def test_language_fallback_is_flagged(self):
        self.contact.language_code = "sv"  # 不支持翻译的语言：发英文并提醒
        self.contact.save()
        sequence = self.generate()
        self.assertEqual((sequence.language_code, sequence.local_language), ("en", ""))
        self.assertTrue(any("对方语言是 sv" in w for w in sequence.generation["warnings"]))

    def test_exploratory_when_no_evidence(self):
        sequence = self.generate(product="rattan loungers")
        self.assertEqual(sequence.generation["variant"], "EXPLORATORY")
        self.assertEqual(sequence.drafts.get(step_number=1).subject, "Outdoor furniture supplier for Nordic Patio AB")

    def test_reviewer_edits_are_checked_and_rerendered(self):
        sequence = self.generate()
        with self.assertRaises(ValidationError):
            sequences.update_values(sequence=sequence, data={"custom_paragraph": "We can do 20% discount."},
                                    actor_employee=self.employee, llm=fake_llm())
        sequences.update_values(sequence=sequence, data={"custom_paragraph": "", "product_category": "teak chairs"},
                                actor_employee=self.employee, llm=fake_llm())
        first = sequence.drafts.get(step_number=1)
        self.assertEqual(first.subject, "Teak chairs for Nordic Patio")
        self.assertNotIn("balcony collection", first.body)
        self.assertNotIn("\n\n\n", first.body)
        sequence.refresh_from_db()
        self.assertEqual(sequence.generation["edited_by_reviewer"], ["custom_paragraph", "product_category"])
        self.assertEqual((sequence.generation["evidence_refs"]["product_category"], sequence.generation["evidence_refs"]["buyer_need"]), ([], ["E2"]))
        with self.assertRaises(ValidationError):  # 标准版必须有品类
            sequences.update_values(sequence=sequence, data={"product_category": ""}, actor_employee=self.employee, llm=fake_llm())
        sequences.update_values(sequence=sequence, data={"variant": "EXPLORATORY"}, actor_employee=self.employee, llm=fake_llm())
        self.assertTrue(sequence.drafts.get(step_number=1).subject.startswith("Outdoor furniture supplier"))

    def test_approve_queues_with_day_offsets_then_stops_on_unsubscribe(self):
        sequence = self.generate()
        now = timezone.now()
        sequences.approve(sequence=sequence, actor_employee=self.employee, now=now)
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "ACTIVE")
        messages = [d.outbound_message for d in sequence.drafts.order_by("step_number")]
        self.assertEqual([m.status for m in messages], ["QUEUED"] * 5)
        self.assertIsNone(messages[0].scheduled_at)
        self.assertEqual(messages[1].scheduled_at, now + timedelta(days=3))
        self.assertEqual((messages[0].reply_to, messages[0].to_address, messages[0].recipient_country),
                         ("lily@hitree.com", "anna@nordicpatio.example", "SE"))
        with self.assertRaises(ValidationError):  # 不能重复通过
            sequences.approve(sequence=sequence, actor_employee=self.employee)

        sender = GuardedSender(FakeMailSender())
        with self.captureOnCommitCallbacks(execute=True):
            process_next(uuid4(), sender=sender, now=WORKDAY)
        messages[0].refresh_from_db()
        self.assertEqual(messages[0].status, "SENT")

        with self.captureOnCommitCallbacks(execute=True):
            Suppression.objects.create(email="anna@nordicpatio.example", reason="UNSUBSCRIBE")
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "STOPPED")
        self.assertIn("禁止发送名单", sequence.stop_reason)
        self.assertEqual(OutboundMessage.objects.filter(status=OutboundStatus.CANCELLED).count(), 4)

    def test_follow_ups_carry_the_letters_already_sent(self):
        sequence = self.generate()
        sequences.approve(sequence=sequence, actor_employee=self.employee, now=WORKDAY)
        messages = [d.outbound_message for d in sequence.drafts.order_by("step_number")]
        fake = FakeMailSender()
        for step in range(3):  # 第 1、2、3 封分别在周三、周四、周五上午发
            OutboundMessage.objects.filter(pk=messages[step].pk).update(scheduled_at=None)
            with self.captureOnCommitCallbacks(execute=True):
                process_next(uuid4(), sender=GuardedSender(fake), now=WORKDAY + timedelta(days=step))
        first, second, third = [email.text_body for _, email in fake.outbox]
        self.assertNotIn("Subject:", first)
        self.assertTrue(second.startswith(messages[1].text_body.rstrip()))
        self.assertIn(f"From: Lily Chen <lily@hitree.test>\nSent: 2026-12-09 10:00\nTo: anna@nordicpatio.example\n"
                      f"Subject: {messages[0].subject}\n\n{messages[0].text_body.strip()}", second)
        self.assertEqual(third.count("Subject: "), 2)
        self.assertLess(third.index(f"Subject: {messages[1].subject}"), third.index(f"Subject: {messages[0].subject}"))
        self.assertIn("Sent: 2026-12-10 10:00", third)

    def test_blocked_letter_stops_sequence_and_completion(self):
        sequence = self.generate()
        sequences.approve(sequence=sequence, actor_employee=self.employee)
        ids = list(sequence.drafts.values_list("outbound_message_id", flat=True))
        with self.captureOnCommitCallbacks(execute=True):
            sequences.on_message_finished(message_id=ids[0], status="BLOCKED", error_code="SUPPRESSED")
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "STOPPED")

        # 另一组：全部发完后变成「已完成」
        contact = LeadContact.objects.create(company=self.company, full_name="Bo", email="bo@nordicpatio.example")
        other = sequences.generate_sequence(contact=contact, actor_employee=self.employee, llm=fake_llm())
        sequences.approve(sequence=other, actor_employee=self.employee)
        OutboundMessage.objects.filter(pk__in=other.drafts.values("outbound_message_id")).update(status="SENT", sent_at=timezone.now())
        sequences.on_message_finished(message_id=other.drafts.first().outbound_message_id, status="SENT")
        other.refresh_from_db()
        self.assertEqual(other.status, "COMPLETED")

    def test_refuses_suppressed_and_discard_frees_the_address(self):
        Suppression.objects.create(domain="nordicpatio.example", reason="MANUAL")
        with self.assertRaises(ValidationError):
            self.generate()
        Suppression.objects.all().delete()
        sequence = self.generate()
        sequences.discard(sequence=sequence, actor_employee=self.employee, note="不合适")
        sequence.refresh_from_db()
        self.assertEqual((sequence.status, sequence.stop_reason), ("STOPPED", "审核时放弃：不合适"))
        self.assertEqual(self.generate().status, "PENDING_REVIEW")


class SequenceApiTests(Fixture, APITestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_leadcompany", "outreach.view_sequence", "outreach.add_sequence", "outreach.change_sequence")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.headers = {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}

    def call(self, method, path, data=None, etag=None):
        headers = dict(self.headers, **({"HTTP_IF_MATCH": etag} if etag else {}))
        return getattr(self.client, method)(path, data or {}, format="json", **headers)

    @patch("apps.outreach.sequences.get_llm_client")
    def test_generate_review_and_approve(self, get_llm):
        get_llm.return_value = fake_llm()
        response = self.call("post", f"{BASE}/sequences/generate/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["status"], data["variant"], len(data["drafts"]), data["drafts"][1]["day_offset"]),
                         ("PENDING_REVIEW", "STANDARD", 5, 3))
        self.assertEqual(data["evidence"][1]["ref"], "E2")
        sid, etag = data["id"], response["ETag"]

        company = self.client.get(f"{BASE}/companies/{self.company.pk}/").data["data"]
        self.assertEqual(company["contacts"][0]["sequence"]["status"], "PENDING_REVIEW")
        listing = self.client.get(f"{BASE}/sequences/", {"status": "PENDING_REVIEW"})
        self.assertEqual(listing.data["data"][0]["company_name"], "Nordic Patio AB")

        self.assertEqual(self.call("post", f"{BASE}/sequences/{sid}/approve/").status_code, 428)
        response = self.call("patch", f"{BASE}/sequences/{sid}/values/", {"brand": "NORDPATIO"}, etag)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.call("post", f"{BASE}/sequences/{sid}/approve/", etag=etag).status_code, 412)
        response = self.call("post", f"{BASE}/sequences/{sid}/approve/", etag=response["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["status"], "ACTIVE")
        self.assertEqual(response.data["data"]["drafts"][0]["message_status"], "QUEUED")

    def test_single_button_queues_ahead_of_a_batch(self):
        from apps.outreach import generation_queue

        other = LeadCompany.objects.create(name="Batch AB", website_url="https://batch.example", country_code="SE")
        batch = LeadContact.objects.create(company=other, full_name="Bo", email="bo@batch.example")
        generation_queue.request_generation(contacts=[batch], employee=self.employee, now=timezone.now() - timedelta(minutes=5))
        response = self.call("post", f"{BASE}/sequences/queue/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(response.status_code, 202, response.data)
        self.assertIn("已排队", response.data["message"])
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.generate_status, self.contact.generate_first), ("PENDING", True))
        self.assertEqual(generation_queue.claim_next(timezone.now()).pk, self.contact.pk)  # 比早排的批量先做
        again = self.call("post", f"{BASE}/sequences/queue/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(again.status_code, 400)
        self.assertEqual(Sequence.objects.count(), 0)

    def test_single_button_says_what_is_wrong_before_queueing(self):
        Suppression.objects.create(email=self.contact.email_normalized, reason="UNSUBSCRIBE")
        response = self.call("post", f"{BASE}/sequences/queue/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(response.status_code, 400)
        self.assertIn("禁止发送名单", str(response.data))
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.generate_status, "")

    def test_other_salespeople_cannot_see(self):
        other_user = get_user_model().objects.create_user(username="seq_other")
        other = Employee.objects.create(user=other_user, employee_code="SEQOTHER", display_name="别人")
        self.company.owner_employee = other
        self.company.save()
        response = self.call("post", f"{BASE}/sequences/generate/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(response.status_code, 404)  # 别人负责的公司：看不到
        response = self.call("post", f"{BASE}/sequences/queue/", {"contact_id": str(self.contact.pk)})
        self.assertEqual(response.status_code, 404)
        Sequence.objects.create(contact=self.contact, owner_employee=other, to_email="x@y.example", status="PENDING_REVIEW")
        self.assertEqual(self.client.get(f"{BASE}/sequences/").data["data"], [])


@override_settings(OUTREACH_ENVIRONMENT="development")
class LetterEditTests(Fixture, APITestCase):
    """审核时直接改某一封信：改过的照改过的发；有禁用说法、没填的空、空着都不让存；再改填空会覆盖。"""
    setUp = SequenceApiTests.setUp
    call = SequenceApiTests.call

    def test_edit_letter_then_approve_sends_edited_text(self):
        with patch("apps.outreach.sequences.get_llm_client", return_value=fake_llm()):
            response = self.call("post", f"{BASE}/sequences/generate/", {"contact_id": str(self.contact.pk)})
            sid, etag = response.data["data"]["id"], response["ETag"]
            url = f"{BASE}/sequences/{sid}/letters/2/"
            bad = self.call("patch", url, {"subject": "", "body": "Hi {{brand}}"}, etag)
            self.assertEqual(bad.status_code, 400)
            self.assertEqual(set(bad.data["error"]["field_errors"]), {"subject", "body"})
            body = "Hi Anna,\n\nMy own words for step two.\n\nFanny"
            response = self.call("patch", url, {"subject": "  My own  subject ", "body": body + "\n"}, etag)
            self.assertEqual(response.status_code, 200, response.data)
            data = response.data["data"]
            letter = next(d for d in data["drafts"] if d["step_number"] == 2)
            self.assertEqual((letter["subject"], letter["body"], letter["body_zh"]), ("My own subject", body, ""))
            self.assertEqual(data["generation"]["edited_letters"], [2])
            response = self.call("post", f"{BASE}/sequences/{sid}/approve/", etag=response["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        sent = Draft.objects.get(sequence_id=sid, step_number=2).outbound_message
        self.assertEqual(sent.subject, "My own subject")
        self.assertTrue(sent.text_body.startswith(body))

    def test_saving_values_overwrites_edited_letter(self):
        with patch("apps.outreach.sequences.get_llm_client", return_value=fake_llm()):
            response = self.call("post", f"{BASE}/sequences/generate/", {"contact_id": str(self.contact.pk)})
            sid, etag = response.data["data"]["id"], response["ETag"]
            response = self.call("patch", f"{BASE}/sequences/{sid}/letters/1/", {"subject": "Mine", "body": "Mine body"}, etag)
            response = self.call("patch", f"{BASE}/sequences/{sid}/values/", {"brand": "NORDPATIO"}, response["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("edited_letters", response.data["data"]["generation"])
        self.assertNotEqual(Draft.objects.get(sequence_id=sid, step_number=1).subject, "Mine")
