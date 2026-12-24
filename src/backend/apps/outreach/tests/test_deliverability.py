"""M10-T1「送得到」：有一封没发成就停、换人重发；写信前用 XFindly 查邮箱。"""
import io
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.mailer.models import OutboundMessage, OutboundStatus, Suppression
from apps.outreach import emailcheck, finders, generation_queue, selectors, sequences, xfindly
from apps.outreach.models import (ContactLookup, ContactLookupStatus, Draft, LeadCompany, LeadContact, SearchChannel, Sequence,
                                  XfindlyAutoLimit)

from .test_api import grant
from .test_sequences import BASE, Fixture, fake_llm
from .test_xfindly import FERNET, FakeXfindly, make_account

DEV = dict(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"], OUTREACH_PUBLIC_BASE_URL="https://erp.example.com",
           OUTREACH_GENERATE_PER_MINUTE=50)


class Sent(Fixture):
    """一组已经审核通过的开发信。"""

    def active(self, contact=None):
        sequence = sequences.generate_sequence(contact=contact or self.contact, actor_employee=self.employee, llm=fake_llm())
        return sequences.approve(sequence=sequence, actor_employee=self.employee)

    def message(self, sequence, step=1):
        return sequence.drafts.get(step_number=step).outbound_message

    def fail_letter(self, sequence, code="CHANGYOU_407", detail="畅邮回执：无效邮件：被判为垃圾邮件。", step=1, status="FAILED"):
        message = self.message(sequence, step)
        OutboundMessage.objects.filter(pk=message.pk).update(status=status, error_code=code, error_detail=detail)
        with self.captureOnCommitCallbacks(execute=True):
            sequences.on_message_finished(message_id=message.pk, status=status, error_code=code)
        sequence.refresh_from_db()
        return sequence

    def add_contact(self, name, email, **fields):
        return LeadContact.objects.create(company=self.company, full_name=name, email=email, **fields)

    def row(self):
        return selectors.lead_companies().get(pk=self.company.pk)


@override_settings(**DEV)
class StopTests(Sent, TestCase):
    def setUp(self):
        self.make_world()

    def test_any_failed_letter_cancels_the_rest(self):
        sequence = self.fail_letter(self.active())
        self.assertEqual((sequence.status, sequence.stop_reason), ("STOPPED", "第 1 封没发成：被判为垃圾邮件"))
        self.assertEqual([self.message(sequence, step).status for step in (2, 3, 4, 5)], ["CANCELLED"] * 4)

    def test_later_letter_failing_also_stops(self):
        sequence = self.active()
        OutboundMessage.objects.filter(pk=self.message(sequence).pk).update(status="SENT", sent_at=timezone.now())
        self.fail_letter(sequence, code="AUTH_FAILED", detail="共尝试 3 次：邮箱登录失败", step=2)
        self.assertEqual((sequence.status, sequence.stop_reason), ("STOPPED", "第 2 封没发成：邮箱登录失败"))

    def test_company_shows_undelivered_with_reason_until_a_new_letter(self):
        self.fail_letter(self.active(), code="CHANGYOU_604", detail="畅邮回执：畅邮取消发送：邮箱地址不存在。")
        self.assertEqual((self.row().letter_stage, self.row().undelivered_code), ("UNDELIVERED", "CHANGYOU_604"))
        bo = self.add_contact("Bo", "bo@nordicpatio.example")
        LeadContact.objects.filter(pk=bo.pk).update(generate_status="PENDING")
        self.assertEqual(self.row().letter_stage, "QUEUED")
        LeadContact.objects.filter(pk=bo.pk).update(generate_status="DONE")
        self.active(bo)
        self.assertEqual(self.row().letter_stage, "GENERATED")

    def test_another_person_still_receiving_letters_is_not_undelivered(self):
        other = self.active(self.add_contact("Bo", "bo@nordicpatio.example"))
        OutboundMessage.objects.filter(pk=self.message(other).pk).update(status="SENT", sent_at=timezone.now())
        self.fail_letter(self.active())
        self.assertEqual(self.row().letter_stage, "SENT")

    def test_unknown_result_is_not_a_failure(self):
        sequence = self.active()
        OutboundMessage.objects.filter(pk=self.message(sequence).pk).update(status="FAILED", error_code="RESULT_UNKNOWN")
        sequences.stop(sequence=sequence, reason="人工停止")
        self.assertEqual(self.row().letter_stage, "GENERATED")

    def test_command_stops_old_ones_only_when_told_to(self):
        sequence = self.active()
        message = self.message(sequence)
        OutboundMessage.objects.filter(pk=message.pk).update(status="FAILED", error_code="CHANGYOU_601", error_detail="x")
        healthy = self.active(self.add_contact("Bo", "bo@nordicpatio.example"))
        out = io.StringIO()
        call_command("fix_letter_delivery", stdout=out)
        sequence.refresh_from_db()
        self.assertEqual(sequence.status, "ACTIVE")
        self.assertIn("要停的开发信：1 组", out.getvalue())
        call_command("fix_letter_delivery", "--apply", stdout=out)
        sequence.refresh_from_db()
        healthy.refresh_from_db()
        self.assertEqual((sequence.status, sequence.stop_reason, healthy.status),
                         ("STOPPED", "第 1 封没发成：平台黑名单", "ACTIVE"))
        self.assertEqual(self.message(sequence, 2).status, OutboundStatus.CANCELLED)


@override_settings(**DEV)
class ResendTests(Sent, APITestCase):
    def setUp(self):
        self.make_world()
        grant(self.user, "outreach.view_leadcompany", "outreach.add_sequence")
        self.client = APIClient()
        self.client.force_login(self.user)

    def listed(self):
        return self.client.get(f"{BASE}/companies/").data["data"][0]

    def test_offers_someone_who_was_never_written_to(self):
        self.fail_letter(self.active(), code="CHANGYOU_604", detail="x")
        self.assertIsNone(self.listed()["resend_contact"])
        self.add_contact("Gray", "gray@nordicpatio.example", email_status="INVALID")
        self.assertIsNone(self.listed()["resend_contact"])
        bo = self.add_contact("Bo", "bo@nordicpatio.example", title="Buyer")
        row = self.listed()
        self.assertEqual((row["letter_stage_label"], row["letter_error"]), ("没发成", "第 1 封没发成：邮箱地址不存在"))
        self.assertEqual(row["resend_contact"], {"id": str(bo.pk), "full_name": "Bo", "title": "Buyer", "email": bo.email})
        response = self.client.post(f"{BASE}/companies/{self.company.pk}/resend/")
        self.assertEqual(response.status_code, 202, response.data)
        bo.refresh_from_db()
        self.assertEqual((bo.generate_status, bo.generate_first, bo.generate_requested_by), ("PENDING", True, self.employee))
        self.assertEqual(self.listed()["letter_stage"], "QUEUED")
        self.assertEqual(self.client.post(f"{BASE}/companies/{self.company.pk}/resend/").status_code, 400)

    def test_no_offer_when_our_domain_or_the_letter_was_refused(self):
        self.add_contact("Bo", "bo@nordicpatio.example")
        sequence = self.fail_letter(self.active())
        for code in ("CHANGYOU_405", "CHANGYOU_407", "CHANGYOU_505", "CHANGYOU_507"):
            OutboundMessage.objects.filter(pk=self.message(sequence).pk).update(error_code=code)
            self.assertIsNone(self.listed()["resend_contact"], code)
            self.assertEqual(self.client.post(f"{BASE}/companies/{self.company.pk}/resend/").status_code, 400)

    def test_bulk_generation_writes_to_the_other_person(self):
        self.fail_letter(self.active(), code="CHANGYOU_601", detail="x")
        bo = self.add_contact("Bo", "bo@nordicpatio.example")
        response = self.client.post(f"{BASE}/companies/bulk/", {"ids": [str(self.company.pk)], "action": "generate"}, format="json")
        self.assertEqual(response.data["count"], 1, response.data)
        self.assertEqual(LeadContact.objects.get(generate_status="PENDING"), bo)

    def test_salespeople_only_resend_their_own(self):
        self.fail_letter(self.active(), code="CHANGYOU_604", detail="x")
        self.add_contact("Bo", "bo@nordicpatio.example")
        LeadCompany.objects.update(owner_employee=None)
        self.assertEqual(self.client.post(f"{BASE}/companies/{self.company.pk}/resend/").status_code, 404)


class DomainOnlyTests(SimpleTestCase):
    @override_settings(OUTREACH_ENVIRONMENT="production")
    def test_a_working_domain_does_not_verify_the_address(self):
        result = emailcheck.check_email("anna@good.com", lookup=lambda domain: "MX")
        self.assertEqual((result.status, result.detail), ("UNVERIFIED", "域名能收信，邮箱没验过"))


@override_settings(**DEV, OUTREACH_MAILBOX_FERNET_KEYS=FERNET)
class XfindlyFirstTests(Sent, TestCase):
    """acme.de 在假的 XFindly 里有：info 绿、maria.schulz 绿（采购负责人）、tom.becker 黄、jan.vogel 灰。"""

    def setUp(self):
        self.make_world()
        LeadCompany.objects.filter(pk=self.company.pk).update(website_url="https://acme.de", website_domain="acme.de", name="Acme")
        LeadContact.objects.all().delete()
        self.company.refresh_from_db()
        self.fake = FakeXfindly()
        self.channel = SearchChannel.objects.get(code=xfindly.CHANNEL_CODE)
        xfindly._register(self.channel, self.fake)
        SearchChannel.objects.filter(pk=self.channel.pk).update(is_enabled=True)
        make_account()

    def write(self, contact, first=False):
        generation_queue.request_generation(contacts=[contact], employee=self.employee, first=first)
        with patch.object(xfindly, "http_request", self.fake), \
                patch("apps.outreach.online_research.should_run", return_value=False):
            self.assertTrue(generation_queue.process_next(uuid4(), llm=fake_llm()))
        contact.refresh_from_db()
        return contact

    def clear_letters(self):
        Draft.objects.all().delete()
        Sequence.objects.all().delete()

    def searched(self):
        return sum(call[2] == "get_company_contacts" for call in self.fake.calls if call[0] == "mcp")

    def test_looks_the_company_up_once_and_switches_to_a_verified_person(self):
        office = self.add_contact("", "office@acme.de")
        self.write(office)
        self.assertEqual(Sequence.objects.get().to_email, "maria.schulz@acme.de")
        self.assertEqual((office.generate_status, self.searched()), ("", 1))
        maria = LeadContact.objects.get(email="maria.schulz@acme.de")
        self.assertEqual((maria.generate_status, maria.generate_requested_by), ("DONE", self.employee))
        self.clear_letters()
        self.write(maria)
        self.assertEqual(self.searched(), 1)

    def test_known_address_gets_the_xfindly_result(self):
        jan = self.add_contact("Jan", "jan.vogel@acme.de", email_status="VALID", email_check_detail="域名能收信")
        self.write(jan)
        self.assertEqual((jan.email_status, jan.email_verified_by), ("INVALID", xfindly.CHANNEL_CODE))
        self.assertEqual(Sequence.objects.get().to_email, "maria.schulz@acme.de")

    def test_a_person_the_salesperson_chose_is_not_swapped(self):
        office = self.add_contact("Office", "office@acme.de")
        self.write(office, first=True)
        self.assertEqual(Sequence.objects.get().to_email, "office@acme.de")
        jan = self.add_contact("Jan", "jan2@acme.de", email_status="INVALID", email_check_detail="XFindly：可能收不到信")
        self.write(jan, first=True)
        self.assertEqual(jan.generate_status, "FAILED")
        self.assertIn("可能收不到信", jan.generate_error)

    def test_still_writes_when_xfindly_cannot_be_used(self):
        self.fake.per_token["access-1"] = {"get_company_contacts": {"error": "INSUFFICIENT_QUOTA"}}
        office = self.write(self.add_contact("Office", "office@acme.de"))
        self.assertEqual((office.generate_status, office.email_status), ("DONE", "UNVERIFIED"))
        SearchChannel.objects.filter(pk=self.channel.pk).update(is_enabled=False)
        self.clear_letters()
        calls = len(self.fake.calls)
        self.assertEqual(self.write(office).generate_status, "DONE")
        self.assertEqual(len(self.fake.calls), calls)

    def test_takes_over_a_waiting_automatic_lookup(self):
        XfindlyAutoLimit.objects.create(employee=self.employee, daily_limit=5)
        LeadCompany.objects.filter(pk=self.company.pk).update(grade="A")
        self.company.refresh_from_db()
        waiting = finders.queue_auto_lookup(self.company)
        self.write(self.add_contact("Office", "office@acme.de"))
        waiting.refresh_from_db()
        self.assertEqual((waiting.status, ContactLookup.objects.count()), (ContactLookupStatus.DONE, 1))

    def test_checking_the_site_again_keeps_the_xfindly_result(self):
        now = timezone.now()
        gray = self.add_contact("Jan", "jan@acme.de", email_status="INVALID", email_verified_by=xfindly.CHANNEL_CODE,
                                email_check_detail="XFindly：可能收不到信")
        green = self.add_contact("Maria", "maria@acme.de", email_status="VALID", email_verified_by=xfindly.CHANNEL_CODE)
        plain = self.add_contact("Office", "office@acme.de")
        emailcheck.check_contacts(self.company.contacts.all(), lookup=lambda domain: "MX", now=now)
        for contact in (gray, green, plain):
            contact.refresh_from_db()
        self.assertEqual((gray.email_status, green.email_status, plain.email_status), ("INVALID", "VALID", "UNVERIFIED"))
        self.assertEqual(gray.email_check_detail, "XFindly：可能收不到信")
        emailcheck.check_contacts(self.company.contacts.all(), lookup=lambda domain: "NXDOMAIN", now=now)
        green.refresh_from_db()
        self.assertEqual((green.email_status, green.email_verified_by), ("INVALID", ""))

    def test_verified_people_come_before_unverified_decision_makers(self):
        clerk = self.add_contact("Clerk", "clerk@acme.de", email_status="VALID")
        self.add_contact("Boss", "boss@acme.de", is_decision_maker=True)
        picked = generation_queue.best_contact_per_company(generation_queue.eligible_contacts([self.company.pk]))
        self.assertEqual(picked, [clerk])

    def test_command_restores_results_that_were_overwritten(self):
        lookup = ContactLookup.objects.create(
            company=self.company, channel=self.channel, domain="acme.de", status="DONE", started_at=timezone.now() - timedelta(days=3),
            people=[{"full_name": "Jan", "email": "jan@acme.de", "email_status": "INVALID"}])
        jan = self.add_contact("Jan", "jan@acme.de", email_status="VALID", email_check_detail="域名能收信")
        plain = self.add_contact("Office", "office@acme.de", email_status="VALID", email_check_detail="域名能收信")
        manual = self.add_contact("Known", "known@acme.de", email_status="VALID", email_check_detail="业务员确认")
        call_command("fix_letter_delivery", "--apply", stdout=io.StringIO())
        for contact in (jan, plain, manual):
            contact.refresh_from_db()
        self.assertEqual((jan.email_status, jan.email_verified_by), ("INVALID", lookup.channel.code))
        self.assertEqual((plain.email_status, plain.email_check_detail), ("UNVERIFIED", "域名能收信，邮箱没验过"))
        self.assertEqual(manual.email_status, "VALID")
