"""工价明细的单价和次数，以及厂长批准后再由指定的总经理批准。"""
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.organizations.models import Employee
from apps.wecom.models import NotificationDelivery, NotificationRecipient, WeComBinding, WeComConfig
from apps.wecom.notification_services import process_delivery

from ..models import WageFinalApprover, WageScheme, WageSchemeEvent, WageSchemeLinePiecePrice
from . import test_workshop_reporting_api as fixtures

API = "/api/v1/workshop-reporting/wage-schemes/"


class WageApprovalCase(fixtures.WorkshopReportingApiTests):
    """只借用上面那套资料，不重跑它的用例。"""

    def setUp(self):
        super().setUp()
        self.boss_user, self.boss = self.person("wage-boss", "测试总经理")
        self.other_user, _ = self.person("wage-other", "另一位管理员")

    def person(self, code, name):
        user = get_user_model().objects.create_superuser(username=code, password="test")
        return user, Employee.objects.create(user=user, employee_code=code.upper(), display_name=name)

    ACTIONS = ("view_wagescheme", "view_all_wagescheme", "approve_wagescheme")

    def demote(self, user):
        """去掉超级管理员，只留看和批工价的权限。"""
        get_user_model().objects.filter(pk=user.pk).update(is_superuser=False)
        user.refresh_from_db()
        user.user_permissions.set(Permission.objects.filter(
            content_type__app_label="workshop_reporting", codename__in=self.ACTIONS))

    def factory_manager(self):
        user, _ = self.person("wage-manager", "测试厂长")
        self.demote(user)
        return get_user_model().objects.get(pk=user.pk)

    def appoint(self):
        WageFinalApprover.objects.create(employee=self.boss)

    def act(self, user, action, body=None):
        self.client.force_authenticate(user)
        etag = self.client.get(f"{API}{self.pk}/")["ETag"]
        return self.client.post(f"{API}{self.pk}/{action}/", body or {}, format="json", HTTP_IF_MATCH=etag)

    def submitted(self, **line):
        payload = self.scheme_payload()
        payload["lines"][0].update(line)
        created = self.client.post(API, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.pk = created.data["data"]["id"]
        self.assertEqual(self.act(self.user, "submit").status_code, 200)
        return created.data["data"]


for name in [name for name in dir(fixtures.WorkshopReportingApiTests) if name.startswith("test_")]:
    setattr(WageApprovalCase, name, None)


class WageUnitPriceTests(WageApprovalCase):
    def test_price_per_product_is_unit_price_times_count(self):
        line = self.submitted(unit_price="0.04", times_per_product=3, declared_price="99")["lines"][0]
        self.assertEqual((line["unit_price"], line["times_per_product"], line["declared_price"]), ("0.0400", 3, "0.1200"))

    def test_plain_price_still_works_and_reads_as_once(self):
        line = self.submitted()["lines"][0]
        self.assertEqual((line["unit_price"], line["times_per_product"], line["declared_price"]), ("2.3450", 1, "2.3450"))
        self.assertFalse(WageSchemeLinePiecePrice.objects.exists())

    def test_count_without_unit_price_is_rejected(self):
        payload = self.scheme_payload()
        payload["lines"][0]["times_per_product"] = 3
        self.assertEqual(self.client.post(API, payload, format="json").status_code, 400)

    def test_editing_replaces_the_old_count(self):
        self.submitted(unit_price="0.04", times_per_product=3)
        self.assertEqual(self.act(self.user, "return", {"comment": "太低"}).status_code, 200)
        lines = self.scheme_payload()["lines"]
        lines[0].update(unit_price="0.05", times_per_product=2)
        etag = self.client.get(f"{API}{self.pk}/")["ETag"]
        edited = self.client.patch(f"{API}{self.pk}/", {"lines": lines}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["data"]["lines"][0]["declared_price"], "0.1000")
        self.assertEqual(WageSchemeLinePiecePrice.objects.get().times_per_product, 2)

    def test_context_offers_the_saved_price(self):
        self.operation.unit_price, self.operation.times_per_product = Decimal("0.04"), 3
        self.operation.save()
        data = self.client.get("/api/v1/workshop-reporting/context/").data["data"]
        row = next(item for item in data["operations"] if item["id"] == str(self.operation.pk))
        self.assertEqual((row["unit_price"], row["times_per_product"]), ("0.0400", 3))


class WageFinalApprovalTests(WageApprovalCase):
    def test_without_an_appointed_person_one_approval_is_enough(self):
        self.submitted()
        self.assertEqual(self.act(self.user, "approve").data["data"]["status"], "APPROVED")

    def test_both_approve_in_order_before_it_takes_effect(self):
        self.appoint()
        self.submitted()
        self.demote(self.boss_user)
        early = self.act(self.boss_user, "approve")
        self.assertEqual(early.status_code, 403, early.data)
        manager = self.factory_manager()
        first = self.act(manager, "approve")
        self.assertEqual(first.data["data"]["status"], "PENDING_FINAL")
        self.assertIsNone(first.data["data"]["approved_at"])
        self.assertFalse(first.data["data"]["can_decide"])
        price = self.client.get("/api/v1/workshop-reporting/plan-wage-statuses/", {
            "schedule_product_ids": str(self.schedule_product.pk), "plan_category": "METAL",
            "production_date": timezone.localdate().isoformat()})
        self.assertFalse(price.data["data"][0]["can_report"])
        self.assertEqual(price.data["data"][0]["status"], "PENDING_FINAL")
        for action in ("approve", "return"):
            self.assertEqual(self.act(manager, action, {"comment": "代批"}).status_code, 403)
        last = self.act(self.boss_user, "approve")
        self.assertEqual(last.data["data"]["status"], "APPROVED", last.data)
        self.assertEqual(last.data["data"]["approved_by"], "测试总经理")
        self.assertEqual(list(WageSchemeEvent.objects.filter(scheme_id=self.pk).order_by("scheme_revision").values_list(
            "action", flat=True)), ["CREATED", "SUBMITTED", "FORWARDED", "APPROVED"])

    def test_superuser_may_approve_both_steps_one_at_a_time(self):
        self.appoint()
        self.submitted()
        first = self.act(self.other_user, "approve")
        self.assertEqual(first.data["data"]["status"], "PENDING_FINAL")
        self.assertTrue(first.data["data"]["can_decide"])
        self.assertEqual(self.act(self.other_user, "approve").data["data"]["status"], "APPROVED")

    def test_returned_by_the_last_person_starts_over(self):
        self.appoint()
        self.submitted()
        self.act(self.user, "approve")
        self.assertEqual(self.act(self.boss_user, "return", {"comment": "单价高了"}).data["data"]["status"], "RETURNED")
        self.assertEqual(self.act(self.user, "submit").data["data"]["status"], "PENDING_APPROVAL")

    def test_submitter_can_take_it_back_after_the_first_approval(self):
        self.appoint()
        self.submitted()
        self.act(self.user, "approve")
        self.assertEqual(self.act(self.user, "withdraw").data["data"]["status"], "DRAFT")
        self.assertEqual(self.act(self.boss_user, "approve").status_code, 409)

    def test_waiting_list_shows_only_what_this_person_can_decide(self):
        self.appoint()
        self.submitted()
        manager = self.factory_manager()

        def waiting(user):
            self.client.force_authenticate(user)
            return self.client.get(API, {"status": "TO_APPROVE"}).data["meta"]["total"]

        self.assertEqual([waiting(user) for user in (manager, self.boss_user, self.other_user)], [1, 0, 1])
        self.act(manager, "approve")
        self.assertEqual([waiting(user) for user in (manager, self.boss_user, self.other_user)], [0, 1, 1])

    def test_removing_the_appointment_does_not_strand_a_scheme(self):
        self.appoint()
        self.submitted()
        self.act(self.user, "approve")
        WageFinalApprover.objects.all().delete()
        self.assertEqual(self.act(self.other_user, "approve").data["data"]["status"], "APPROVED")

    def test_command_appoints_exactly_one_active_person(self):
        call_command("set_wage_final_approver", "测试总经理", stdout=StringIO())
        self.assertEqual(WageFinalApprover.objects.get().employee, self.boss)
        with self.assertRaises(CommandError):
            call_command("set_wage_final_approver", "没有这个人", stdout=StringIO())
        call_command("set_wage_final_approver", clear=True, stdout=StringIO())
        self.assertFalse(WageFinalApprover.objects.exists())


class WageForwardedNoticeTests(WageApprovalCase):
    def notices(self):
        return NotificationRecipient.objects.filter(event__event_code="WAGE_SCHEME_FORWARDED")

    def test_only_the_appointed_person_is_told_and_the_card_opens_the_approval_page(self):
        self.appoint()
        self.submitted(unit_price="0.04", times_per_product=3)
        self.act(self.user, "approve")
        recipient = self.notices().get()
        self.assertEqual(recipient.employee, self.boss)
        self.assertIn("做一件 0.12 元，订单 100 件", recipient.event.rendered_body)
        inbox = self.inbox(self.boss_user)
        self.assertTrue(inbox["target_accessible"], inbox)
        self.assertEqual(inbox["target"]["params"], {"schemeId": self.pk})
        url = self.deliver(recipient)
        self.assertEqual(url, f"https://erp.example.test/workshop/wage-approval/{self.pk}?notification={recipient.pk}")

    def inbox(self, user):
        self.client.force_authenticate(user)
        rows = self.client.get("/api/v1/notifications/inbox/").data["data"]
        return next(row for row in rows if row["event_code"] == "WAGE_SCHEME_FORWARDED")

    def deliver(self, recipient):
        config = SimpleNamespace(corp_id="corp", agent_id="1", enabled=True, erp_origin="https://erp.example.test")
        WeComConfig.objects.all().delete()
        WeComBinding.objects.create(employee=self.boss, corp_id="corp", user_id="boss", source="MANUAL")
        delivery = NotificationDelivery.objects.get(recipient=recipient, channel="WECOM")
        with (patch("apps.wecom.notification_services.WeComConfig.objects.first", return_value=config),
              patch("apps.wecom.notification_services.configuration_complete", return_value=True),
              patch("apps.wecom.notification_services.connection", SimpleNamespace(in_atomic_block=False)),
              patch("apps.wecom.notification_services.WeComClient") as client):
            client.return_value.send_text_notice.return_value = {"msgid": "1"}
            done = process_delivery(delivery)
        self.assertEqual(done.status, "ACCEPTED", done.error_code)
        return client.return_value.send_text_notice.call_args.kwargs["url"]

    def test_old_notice_stops_opening_after_it_is_withdrawn(self):
        self.appoint()
        self.submitted()
        self.act(self.user, "approve")
        self.act(self.user, "withdraw")
        self.assertFalse(self.inbox(self.boss_user)["target_accessible"])
