"""今日工作台（M7-T2）：数字对、业务员只看自己的、主管看全部、未开发筛选。"""
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.mailer.models import InboundCategory, InboundMessage, Mailbox, OutboundMessage, OutboundStatus, SecurityMode
from apps.organizations.models import Employee
from apps.outreach import selectors, workbench
from apps.outreach.models import (Draft, InboundLink, LeadCompany, LeadContact, LeadGrade, ReplyLabel, Sequence, SequenceStatus)

from .test_api import grant

BASE = "/api/v1/outreach"


def person(name):
    user = get_user_model().objects.create_user(username=f"wb_{uuid4().hex[:6]}")
    return user, Employee.objects.create(user=user, employee_code=f"W{uuid4().hex[:5].upper()}", display_name=name)


class WorkbenchTests(APITestCase):
    def setUp(self):
        self.user, self.me = person("小王")
        _, self.other = person("小李")
        now = timezone.now()
        self.mine_a = LeadCompany.objects.create(name="Mine A", grade=LeadGrade.A, owner_employee=self.me)
        LeadCompany.objects.create(name="Mine B", grade=LeadGrade.B, owner_employee=self.me)
        LeadCompany.objects.create(name="Mine C", grade=LeadGrade.C, owner_employee=self.me)
        LeadCompany.objects.create(name="Other A", grade=LeadGrade.A, owner_employee=self.other)
        contacted = LeadCompany.objects.create(name="Contacted A", grade=LeadGrade.A, owner_employee=self.me)
        contact = LeadContact.objects.create(company=contacted, email="x@contacted.test")
        Sequence.objects.create(contact=contact, owner_employee=self.me, to_email="x@contacted.test",
                                status=SequenceStatus.PENDING_REVIEW)
        box = Mailbox.objects.create(email_address="me@hitree.test", display_name="Me", username="", smtp_host="mailpit",
                                     smtp_port=1025, smtp_security=SecurityMode.NONE, is_active=True, owner_employee=self.me,
                                     daily_limit=40)
        sent = OutboundMessage.objects.create(mailbox=box, idempotency_key=uuid4().hex, from_address=box.email_address,
                                              to_address="x@contacted.test", subject="Hi", status=OutboundStatus.SENT,
                                              sent_at=now)
        for label, owner in [(ReplyLabel.INTERESTED, self.me), (ReplyLabel.OTHER, self.me), (ReplyLabel.QUESTION, self.other)]:
            mail = InboundMessage.objects.create(mailbox=box, message_id=uuid4().hex, from_address="x@contacted.test",
                                                 subject="Re: Hi", received_at=now, category=InboundCategory.REPLY,
                                                 outbound_message=sent)
            InboundLink.objects.create(inbound=mail, owner_employee=owner, ai_label=label, company=contacted)

    def test_mine_vs_all(self):
        mine = workbench.summary(employee=self.me, see_all=False)
        self.assertEqual(mine["scope"], "mine")
        self.assertEqual((mine["replies"]["total"], mine["replies"]["hot"], mine["replies"]["interested"]), (2, 1, 1))
        self.assertEqual(mine["replies"]["items"][0]["ai_label"], ReplyLabel.INTERESTED)  # 有兴趣排前面
        self.assertEqual(mine["review"]["total"], 1)
        self.assertEqual((mine["leads"]["total"], mine["leads"]["a"], mine["leads"]["b"]), (2, 1, 1))  # 写过开发信的不算
        self.assertEqual(mine["sending"]["sent_today"], 1)
        self.assertEqual(mine["sending"]["capacity"], 40)
        self.assertEqual(mine["sending"]["week"][-1], {"date": timezone.localdate().isoformat(), "sent": 1, "replied": 3})
        self.assertEqual(mine["mailboxes"][0]["state"], "OK")
        everyone = workbench.summary(employee=self.me, see_all=True)
        self.assertEqual((everyone["replies"]["total"], everyone["replies"]["hot"]), (3, 2))
        self.assertEqual(everyone["leads"]["total"], 3)

    def test_unfit_companies_are_not_waiting_for_letters(self):
        LeadCompany.objects.filter(pk=self.mine_a.pk).update(status="DISQUALIFIED", unfit_reason="PEER")
        self.assertEqual(workbench.summary(employee=self.me, see_all=False)["leads"]["total"], 1)
        rows = selectors.lead_companies(grade="A,B", developed="false", owner=str(self.me.pk))
        self.assertEqual([row.name for row in rows], ["Mine B"])  # 点进去的列表和工作台的数一致
        self.assertEqual([row.name for row in selectors.lead_companies(developed="false", status="DISQUALIFIED")], ["Mine A"])

    def test_api_and_filters(self):
        grant(self.user, "outreach.view_leadcompany", "outreach.view_inboundlink")
        self.client.force_login(self.user)
        data = self.client.get(f"{BASE}/workbench/").data["data"]
        self.assertEqual(data["scope"], "mine")
        names = {row["name"] for row in self.client.get(f"{BASE}/companies/", {"grade": "A,B", "developed": "false"}).data["data"]}
        self.assertEqual(names, {"Mine A", "Mine B"})  # 别人的公司看不到
        rows = self.client.get(f"{BASE}/inbound/", {"ai_label": "INTERESTED,QUESTION"}).data["data"]
        self.assertEqual(len(rows), 1)  # 只看自己的
        other_user, _ = person("无权")
        client = APIClient()
        client.force_login(other_user)
        self.assertEqual(client.get(f"{BASE}/workbench/").status_code, 403)


class LetterStageTests(APITestCase):
    """线索公司列表的开发信进度：生成失败 → 已生成 → 已发送 → 已收到回复。"""

    def test_stages(self):
        user, me = person("小王")
        grant(user, "outreach.view_leadcompany")
        self.client.force_login(user)
        company = LeadCompany.objects.create(name="Stage GmbH", owner_employee=me)
        LeadCompany.objects.create(name="Untouched", owner_employee=me)
        ready = LeadCompany.objects.create(name="Ready", owner_employee=me)
        LeadContact.objects.create(company=ready, email="hi@ready.test")
        contact = LeadContact.objects.create(company=company, email="a@stage.test", generate_status="FAILED",
                                             generate_error="还没有启用的开发信模板")

        def stage(**query):
            rows = self.client.get(f"{BASE}/companies/", query).data["data"]
            return {r["name"]: (r["letter_stage"], r["letter_stage_label"], r["letter_error"]) for r in rows}

        self.assertEqual(stage()["Stage GmbH"], ("FAILED", "生成失败", "还没有启用的开发信模板"))
        self.assertEqual(stage()["Untouched"][:2], ("NO_EMAIL", "没有邮箱"))
        self.assertEqual(stage()["Ready"][:2], ("", ""))
        sequence = Sequence.objects.create(contact=contact, owner_employee=me, to_email=contact.email,
                                           status=SequenceStatus.PENDING_REVIEW)
        self.assertEqual(stage()["Stage GmbH"][:2], ("GENERATED", "已生成开发信"))
        box = Mailbox.objects.create(email_address="me2@hitree.test", display_name="Me", username="", smtp_host="mailpit",
                                     smtp_port=1025, smtp_security=SecurityMode.NONE, is_active=True)
        sent = OutboundMessage.objects.create(mailbox=box, idempotency_key=uuid4().hex, from_address=box.email_address,
                                              to_address=contact.email, subject="Hi", status=OutboundStatus.SENT,
                                              sent_at=timezone.now())
        Draft.objects.create(sequence=sequence, step_number=1, subject="Hi", body="Hello", outbound_message=sent)
        self.assertEqual(stage()["Stage GmbH"][:2], ("SENT", "已发送开发信"))
        mail = InboundMessage.objects.create(mailbox=box, message_id=uuid4().hex, from_address=contact.email,
                                             subject="Re: Hi", received_at=timezone.now(), category=InboundCategory.REPLY)
        InboundLink.objects.create(inbound=mail, owner_employee=me, company=company)
        self.assertEqual(stage()["Stage GmbH"][:2], ("REPLIED", "已收到回复"))
        self.assertEqual(list(stage(letter_stage="REPLIED")), ["Stage GmbH"])
        self.assertEqual(list(stage(letter_stage="NONE")), ["Ready"])
        self.assertEqual(list(stage(letter_stage="NO_EMAIL")), ["Untouched"])
