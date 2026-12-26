"""全部最新BOM确认才通知；真实模型/权限/业务服务，企微网络仅验证未调用。"""
from copy import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connections, transaction
from django.test import RequestFactory, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import Bom, BomLine, BomSection
from apps.boms.notification_events import (
    EVENT_CODE, current_task_bom_snapshot, register_task_boms_confirmed, snapshot_version,
)
from apps.boms.services import confirm_bom_product, create_bom, delete_bom, update_bom_lines, verify_bom
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.snapshots import build_material_snapshot
from apps.reference_data.models import ProductionUnit
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import (
    NotificationDelivery, NotificationEvent, NotificationRule, WeComBinding, WeComConfig,
)
from apps.wecom.notification_selectors import inbox_queryset, recipient_payload, unread_count
from apps.wecom.notification_services import process_delivery, register_business_event

from .test_notifications import SETTINGS, create_rule
from .test_production_notifications import receiver, schedule_fixture


def request_for(fixture, bom):
    request = RequestFactory().post("/", HTTP_IF_MATCH=etag_for_instance(bom))
    request.user, request.employee = fixture.user, fixture.employee
    return request


def add_purchasable_line(section, name, *, category="HARDWARE", template="HARDWARE", **fields):
    """确认 BOM 要求每一行采购都能用：关联到物料，填了单位和用量。"""
    unit = ProductionUnit.objects.filter(unit_name="PCS").first() or ProductionUnit.objects.create(unit_code="NOTICE-PCS", unit_name="PCS")
    catalog, _ = MaterialCatalog.objects.get_or_create(category_key=category, template_key=template, name=name)
    catalog.allowed_units.get_or_create(scope="BASE", unit=unit)
    catalog.attribute_values.get_or_create(scope="BASE", field_key="specification", value="通知规格")
    selected = build_material_snapshot(catalog=catalog, scope="BASE", processing_state="RAW",
        attributes={"specification": "通知规格"}, unit_id=unit.pk, required_fields=["specification"])
    return BomLine.objects.create(section=section, line_number=1, part_name=name, specification="通知规格", unit="PCS",
                                  budget_quantity="100", material_catalog=catalog, material_selection_snapshot=selected, **fields)


def prepare_bom(fixture, bom):
    bom.status, bom.line_count, bom.section_count = "PENDING_CONFIRMATION", 1, 1
    bom.save()
    section = BomSection.objects.create(bom=bom, line_number=1, section_type="ACCESSORY", title="五金件")
    add_purchasable_line(section, "通知配件")
    review_bom(fixture, bom)
    bom.refresh_from_db()
    return bom


def review_bom(fixture, bom):
    return confirm_bom_product(bom=bom, product=fixture.product, product_color=fixture.color,
                               color_code=fixture.color.color_code, actor_employee=fixture.employee)


def aggregation_fixture(*, two=True, saved_rule=True):
    f = schedule_fixture()
    f.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="boms"))
    f.boms = [prepare_bom(f, f.bom)]
    if two:
        second_line = copy(f.line)
        second_line.pk, second_line.line_number = uuid4(), 2
        second_line.save(force_insert=True)
        second = Bom.objects.create(bom_number="BOM-NOTIFY-SECOND", product_line=second_line,
            production_task=f.task, version_number=1, creation_method="BLANK", order_quantity=second_line.quantity,
            product_name_snapshot=second_line.product_name_snapshot, created_by_employee=f.employee)
        f.boms.append(prepare_bom(f, second))
    f.member, role = receiver(f.employee, "U06_BOM_PURCHASE", "boms.view_bom")
    f.role = role
    if saved_rule:
        create_rule(EVENT_CODE, f.employee, [role.role_code])
    return f


def task_events():
    """整单通知；每次确认单个 BOM 还会另记一条 BOM_CONFIRMED，不在这里统计。"""
    return NotificationEvent.objects.filter(event_code=EVENT_CODE)


def verify(f, bom):
    bom.refresh_from_db()
    return verify_bom(bom=bom, quantity_confirmation_reason="", change_reason="改用料", actor_employee=f.employee,
                      request=request_for(f, bom))


@override_settings(**SETTINGS)
class TaskBomAggregationTests(APITestCase):
    def test_partial_and_missing_product_never_notify_all_latest_confirmed_once(self):
        f = aggregation_fixture()
        verify(f, f.boms[0])
        self.assertFalse(task_events().exists())
        missing = copy(f.line)
        missing.pk, missing.line_number = uuid4(), 3
        missing.save(force_insert=True)
        verify(f, f.boms[1])
        self.assertFalse(task_events().exists())
        third = Bom.objects.create(bom_number="BOM-NOTIFY-THIRD", product_line=missing,
            production_task=f.task, version_number=1, creation_method="BLANK", order_quantity=missing.quantity,
            created_by_employee=f.employee)
        prepare_bom(f, third)
        verify(f, third)
        event = task_events().get()
        self.assertEqual(event.event_code, EVENT_CODE)
        self.assertEqual(event.object_type, "production_tasks.ProductionTask")
        self.assertEqual(event.object_id, str(f.task.pk))
        self.assertEqual(len(event.context["bom_versions"]), 3)
        self.assertEqual(event.object_version, snapshot_version(event.context["bom_versions"]))
        self.assertEqual(event.recipients.get().employee_id, f.member.pk)
        self.assertEqual(NotificationDelivery.objects.count(), 2)
        self.assertEqual(event.target["route_name"], "boms")
        self.assertEqual(event.target["params"], {})
        self.assertIn("产品项数：3", event.rendered_body.splitlines())
        self.assertIn("确认范围：产品明细最新BOM已全部确认", event.rendered_body.splitlines())

    def test_single_product_api_etag_product_review_and_legacy_rule_are_compatible(self):
        f = aggregation_fixture(two=False)
        legacy = create_rule("BOM_CONFIRMED", f.employee, [f.role.role_code])
        old_body = legacy.body_template
        self.assertFalse(task_events().exists())
        url = f"/api/v1/boms/{f.bom.pk}/verify/"
        self.assertEqual(f.client.post(url, {}, format="json").status_code, 428)
        self.assertEqual(f.client.post(url, {}, format="json", HTTP_IF_MATCH='"stale"').status_code, 412)
        response = f.client.post(url, {}, format="json", HTTP_IF_MATCH=etag_for_instance(f.bom))
        self.assertEqual(response.status_code, 200, response.data)
        event = task_events().get()
        self.assertEqual(event.event_code, EVENT_CODE)
        self.assertEqual(event.context["product_count"], "1")
        legacy.refresh_from_db()
        self.assertEqual(legacy.body_template, old_body)
        # 单个 BOM 确认是另一条通知，按审计记录登记一次，不并入整单通知。
        single = NotificationEvent.objects.get(event_code="BOM_CONFIRMED")
        self.assertEqual(single.object_type, "audit.AuditLog")

    def test_rollback_leaves_last_bom_unconfirmed_and_no_message(self):
        f = aggregation_fixture()
        verify(f, f.boms[0])
        with self.assertRaisesRegex(RuntimeError, "rollback"), transaction.atomic():
            verify(f, f.boms[1])
            self.assertEqual(NotificationDelivery.objects.count(), 2)
            raise RuntimeError("rollback")
        f.boms[1].refresh_from_db()
        self.assertEqual(f.boms[1].status, "PENDING_CONFIRMATION")
        self.assertFalse(task_events().exists())
        self.assertEqual(NotificationEvent.objects.filter(event_code="BOM_CONFIRMED").count(), 1)
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_repeat_combination_does_not_recompute_template_recipients_or_time(self):
        f = aggregation_fixture(two=False)
        verified = verify(f, f.bom)
        original = task_events().get()
        rule = NotificationRule.objects.get(event_code=EVENT_CODE)
        rule.body_template, rule.version = "新模板 {{document_no}} {{product_count}} {{operator}} {{occurred_at}}", 2
        rule.save()
        duplicate = register_task_boms_confirmed(task_id=f.task.pk, actor_employee=f.member, confirmed_at=timezone.now())
        self.assertEqual(duplicate.pk, original.pk)
        self.assertEqual(duplicate.rule_version, 1)
        self.assertEqual(duplicate.context["occurred_at"], verified.confirmed_at.isoformat())
        self.assertEqual(NotificationDelivery.objects.count(), 2)

    def test_new_latest_draft_expires_old_then_new_confirmation_creates_new_combination(self):
        f = aggregation_fixture(two=False)
        verify(f, f.bom)
        original = task_events().get()
        f.bom.refresh_from_db()
        newer = create_bom(product_line=f.line, creation_method="COPY", source_bom=f.bom, actor_employee=f.employee)
        self.assertIsNone(current_task_bom_snapshot(f.task.pk))
        original.refresh_from_db()
        self.assertEqual(original.status, "STALE")
        self.assertFalse(recipient_payload(original.recipients.get(), f.member.user)["target_accessible"])
        self.assertEqual(recipient_payload(original.recipients.get(), f.member.user)["title"], "通知已过期")
        review_bom(f, newer)
        self.assertEqual(task_events().count(), 1)
        verify(f, newer)
        current = task_events().exclude(pk=original.pk).get()
        self.assertNotEqual(current.object_version, original.object_version)
        self.assertEqual(current.context["bom_versions"][0]["bom_id"], str(newer.pk))

    def test_same_bom_draft_and_reconfirmation_changes_confirmation_revision(self):
        f = aggregation_fixture(two=False)
        verify(f, f.bom)
        original = task_events().get()
        f.bom.refresh_from_db()
        update_bom_lines(bom=f.bom, sections=[], actor_employee=f.employee, request=request_for(f, f.bom))
        original.refresh_from_db()
        self.assertEqual(original.status, "STALE")
        # 为重新确认准备有效用料夹具；草稿转换及确认均调用真实服务。
        section = BomSection.objects.create(bom=f.bom, line_number=1, section_type="ACCESSORY", title="五金件")
        add_purchasable_line(section, "重新确认配件")
        Bom.objects.filter(pk=f.bom.pk).update(line_count=1)
        verify(f, f.bom)
        current = task_events().exclude(pk=original.pk).get()
        self.assertEqual(current.context["bom_versions"][0]["version_number"], 1)
        self.assertNotEqual(current.object_version, original.object_version)

    def test_save_and_verify_service_uses_the_same_aggregate_trigger(self):
        f = aggregation_fixture(two=False)
        section = f.bom.sections.get()
        line = section.lines.get()
        sections = [{"id": section.pk, "section_type": "ACCESSORY", "title": section.title,
                     "lines": [{"id": line.pk, "part_name": line.part_name, "category": "五金件",
                                "budget_quantity": line.budget_quantity,
                                "specification": line.specification, "unit": "PCS"}]}]
        result = update_bom_lines(bom=f.bom, sections=sections, intent="verify",
            actor_employee=f.employee, request=request_for(f, f.bom))
        self.assertEqual(result.status, "VERIFIED")
        self.assertEqual(task_events().get().event_code, EVENT_CODE)

    def test_delete_latest_does_not_reactivate_previous_combination(self):
        f = aggregation_fixture(two=False)
        verify(f, f.bom)
        original = task_events().get()
        f.bom.refresh_from_db()
        newer = create_bom(product_line=f.line, creation_method="COPY", source_bom=f.bom, actor_employee=f.employee)
        review_bom(f, newer)
        verify(f, newer)
        current = task_events().exclude(pk=original.pk).get()
        newer.refresh_from_db()
        url = f"/api/v1/boms/{newer.pk}/"
        result = f.client.delete(url, HTTP_IF_MATCH=etag_for_instance(newer))
        self.assertEqual(result.status_code, 204, result.data)
        original.refresh_from_db(); current.refresh_from_db()
        self.assertEqual(original.status, "STALE")
        self.assertEqual(current.status, "STALE")
        self.assertEqual(register_task_boms_confirmed(task_id=f.task.pk, actor_employee=f.employee,
            confirmed_at=timezone.now()).pk, original.pk)
        self.assertEqual(task_events().count(), 2)
        self.assertFalse(recipient_payload(original.recipients.get(), f.member.user)["target_accessible"])

    def test_unsaved_configuration_records_missing_and_never_backfills(self):
        f = aggregation_fixture(two=False, saved_rule=False)
        verify(f, f.bom)
        event = task_events().get()
        self.assertEqual(event.status, "CONFIG_MISSING")
        create_rule(EVENT_CODE, f.employee, [f.role.role_code])
        repeated = register_task_boms_confirmed(task_id=f.task.pk, actor_employee=f.employee, confirmed_at=timezone.now())
        self.assertEqual(repeated.pk, event.pk)
        self.assertFalse(repeated.recipients.exists())

    def test_role_configuration_does_not_grant_bom_scope(self):
        f = aggregation_fixture(two=False)
        from apps.access_control.models import RoleActionGrant
        RoleActionGrant.objects.filter(role=f.role).update(scope="OWN")
        verify(f, f.bom)
        event = task_events().get()
        self.assertEqual(event.status, "NO_RECIPIENT")
        self.assertFalse(event.recipients.exists())

    def test_wrong_manifest_cannot_be_registered_as_complete_task(self):
        f = aggregation_fixture(two=False)
        verified = verify(f, f.bom)
        snapshot = current_task_bom_snapshot(f.task.pk)
        snapshot[0]["bom_id"] = str(uuid4())
        with self.assertRaises(Conflict):
            register_business_event(event_code=EVENT_CODE, idempotency_key="forged-combination",
                object_type="production_tasks.ProductionTask", object_id=f.task.pk,
                object_version=snapshot_version(snapshot), context={"document_no": f.task.task_number,
                    "product_count": 1, "operator": f.employee.display_name,
                    "occurred_at": verified.confirmed_at.isoformat(), "bom_versions": snapshot})
        self.assertEqual(task_events().count(), 1)


@override_settings(**SETTINGS)
class TaskBomAggregationConcurrencyTests(TransactionTestCase):
    def test_concurrent_last_two_confirmations_register_one_complete_combination(self):
        f = aggregation_fixture()
        barrier = Barrier(2)

        def confirm(bom):
            connections.close_all()
            try:
                barrier.wait(timeout=10)
                return verify(f, bom).status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(confirm, f.boms)), ["VERIFIED", "VERIFIED"])
        self.assertEqual(task_events().count(), 1)
        self.assertEqual(len(task_events().get().context["bom_versions"]), 2)
        self.assertEqual(NotificationDelivery.objects.count(), 2)

    def test_expired_event_is_not_sent_to_wecom(self):
        f = aggregation_fixture(two=False)
        verify(f, f.bom)
        # 夹具原 BOM 已被采购引用，使用尚未采购的新版验证永久删除后的通知状态。
        newer = create_bom(product_line=f.line, creation_method="COPY", source_bom=f.bom, actor_employee=f.employee)
        review_bom(f, newer)
        verify(f, newer)
        delivery = NotificationDelivery.objects.get(
            channel="WECOM", recipient__event__event_code=EVENT_CODE, recipient__event__status="CREATED",
        )
        newer.refresh_from_db()
        delete_bom(bom=newer, actor_employee=f.employee, request=request_for(f, newer))
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice") as sender:
            result = process_delivery(delivery)
        self.assertEqual(result.error_code, "EVENT_STALE")
        sender.assert_not_called()


@override_settings(**SETTINGS)
class TaskBomMergeTests(TransactionTestCase):
    """短时间内多次确认只通知最后一次；企微网络仅验证调用次数。"""

    def setUp(self):
        self.f = aggregation_fixture(two=False)
        config = WeComConfig.objects.create(enabled=True, secret_ciphertext=encrypt_secret("bom-merge-test-only"))
        WeComBinding.objects.create(employee=self.f.member, corp_id=config.corp_id, user_id="bom-merge-member",
                                    member_name="BOM合并测试", source="MANUAL", created_by_employee=self.f.member)

    def reconfirm(self):
        """真实流程：改回草稿，再重新确认同一份 BOM。"""
        f = self.f
        f.bom.refresh_from_db()
        update_bom_lines(bom=f.bom, sections=[], actor_employee=f.employee, request=request_for(f, f.bom))
        section = BomSection.objects.create(bom=f.bom, line_number=1, section_type="ACCESSORY", title="五金件")
        add_purchasable_line(section, "重新确认配件")
        Bom.objects.filter(pk=f.bom.pk).update(line_count=1)
        verify(f, f.bom)

    def wecom(self, event):
        return NotificationDelivery.objects.get(channel="WECOM", recipient__event=event)

    def age(self, minutes):
        """让已登记的整单通知变成 minutes 分钟前登记。"""
        for event in task_events():
            task_events().filter(pk=event.pk).update(created_at=event.created_at - timedelta(minutes=minutes))

    def send(self):
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice",
                   return_value={"msgid": "bom-merge"}) as sender:
            call_command("process_notification_deliveries", execute=True, stdout=StringIO())
        return sender.call_count

    def test_confirmation_waits_ten_minutes_before_wecom(self):
        verify(self.f, self.f.bom)
        event = task_events().get()
        self.assertEqual(self.send(), 0)
        self.assertEqual((self.wecom(event).status, self.wecom(event).attempt_count), ("PENDING", 0))
        self.age(9)
        self.assertEqual(self.send(), 0)
        self.age(2)
        self.assertEqual(self.send(), 1)
        self.assertEqual(self.wecom(event).status, "ACCEPTED")

    def test_repeated_confirmations_send_and_list_only_the_last_one(self):
        verify(self.f, self.f.bom)
        self.reconfirm()
        self.reconfirm()
        current = task_events().get(status="CREATED")
        merged = [self.wecom(event) for event in task_events().filter(status="STALE")]
        self.assertEqual([(row.status, row.error_code, row.attempt_count) for row in merged],
                         [("SKIPPED", "EVENT_STALE", 0)] * 2)
        self.assertEqual(list(inbox_queryset(self.f.member.pk).values_list("event_id", flat=True)), [current.pk])
        self.assertEqual(unread_count(self.f.member.pk), 1)
        self.age(11)
        self.assertEqual(self.send(), 1)
        self.assertEqual(self.wecom(current).status, "ACCEPTED")

    def test_change_after_sending_notifies_again_and_keeps_the_sent_record(self):
        verify(self.f, self.f.bom)
        first = task_events().get()
        self.age(11)
        self.assertEqual(self.send(), 1)
        self.reconfirm()
        current = task_events().get(status="CREATED")
        self.assertEqual(self.wecom(first).status, "ACCEPTED")
        self.assertEqual(set(inbox_queryset(self.f.member.pk).values_list("event_id", flat=True)), {first.pk, current.pk})
        self.assertEqual(unread_count(self.f.member.pk), 1)
        self.age(11)
        self.assertEqual(self.send(), 1)

    def test_waiting_bom_notice_does_not_hold_back_other_notices(self):
        verify(self.f, self.f.bom)
        waiting = self.wecom(task_events().get())
        single = create_rule("BOM_CONFIRMED", self.f.employee, [self.f.role.role_code])
        self.assertTrue(single.enabled)
        output = StringIO()
        call_command("process_notification_deliveries", stdout=output)
        self.assertNotIn(str(waiting.pk), output.getvalue())
        with patch("apps.wecom.notification_services.WeComClient.send_text_notice",
                   return_value={"msgid": "bom-targeted"}) as sender:
            call_command("process_notification_deliveries", execute=True, delivery_id=[waiting.pk], stdout=StringIO())
        self.assertEqual(sender.call_count, 1)
