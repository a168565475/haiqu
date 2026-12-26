from unittest import mock

from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings

from apps.material_issues.pipe_requirements import sync_pipe_requirement
from apps.reference_data.models import ProductColor

from ..models import Bom, BomLine, BomStatus
from ..services import confirm_bom_product, create_bom
from . import test_material_flow_bom as fixtures, test_pipe_purchase_allowance as allowance


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TaskPipeAllowanceTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    setUp = fixtures.MaterialFlowBomTests.setUp
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material
    get = fixtures.MaterialFlowBomTests.get
    pipe_payload = fixtures.MaterialFlowBomTests.pipe_payload
    save = fixtures.MaterialFlowBomTests.save
    create_pipe = allowance.PipePurchaseAllowanceApiTests.create_pipe
    next_color = allowance.PipePurchaseAllowanceApiTests.next_color
    CUTS = {"unit_consumption": "3", "tube_cut_piece_count": "10"}

    def verify(self, bom, shade):
        self.bom = bom
        color, _ = ProductColor.objects.get_or_create(color_card="PIPE", color_code=shade, color_name=shade)
        confirm_bom_product(bom=bom, product=self.product, product_color=color, color_code=shade,
                            actor_employee=self.employee)
        response = self.client.post(f"/api/v1/boms/{bom.pk}/verify/",
            {"quantity_confirmation_reason": "按颜色核对"}, format="json", HTTP_IF_MATCH=self.get()["ETag"])
        self.assertEqual(response.status_code, 200, response.data)

    def two_boms(self, **first_pipe):
        first = self.bom
        first_line = self.create_pipe(**self.CUTS, **first_pipe)
        second = self.next_color()
        self.bom = second
        second_line = self.create_pipe(**self.CUTS)
        return first, first_line, second, second_line

    def preview(self, bom=None):
        response = self.client.get(f"/api/v1/boms/{(bom or self.bom).pk}/task-pipe-preview/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def submit(self, bars, *, data=None, bom=None):
        data = data or self.preview(bom)
        return self.client.post(f"/api/v1/boms/{(bom or self.bom).pk}/task-pipe-allowance/", {
            "revision": data["revision"],
            "allowances": [{"id": data["groups"][0]["id"], "allowance_bars": bars}],
        }, format="json")

    def bars(self, *lines):
        result = []
        for line in lines:
            line.refresh_from_db()
            result.append((line.raw_values["purchase_allowance_bar_count"], line.suggested_bar_count))
        return result

    def test_whole_order_allowance_goes_to_the_last_product_and_replaces_old_allowances(self):
        first, first_line, second, second_line = self.two_boms(
            purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM", purchase_allowance_custom_bar_count=3)
        group, = self.preview()["groups"]
        self.assertEqual([row["bom_number"] for row in group["boms"]], [first.bom_number, second.bom_number])
        self.assertEqual((group["base_bars"], group["locked_reason"]), (600, ""))
        # 从任何一款进入都写到同一处。
        response = self.submit(10, bom=first)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.bars(first_line, second_line), [(0, 300), (10, 310)])
        group, = response.data["data"]["groups"]
        self.assertEqual((group["allowance_bars"], group["total_bars"]), (10, 610))
        # 再填一次是替换，不叠加。填 0 后重新保存 BOM 也不会补回自动余量。
        self.assertEqual(self.submit(0).status_code, 200)
        self.assertEqual(self.bars(first_line, second_line), [(0, 300), (0, 300)])
        self.assertEqual(self.save(self.get().data["data"]["sections"]).status_code, 200)
        self.assertEqual(BomLine.objects.get(section__bom=second).suggested_bar_count, 300)

    def test_same_pipe_in_two_parts_of_the_last_product_is_added_once(self):
        self.two_boms()
        rows = [self.pipe_payload(part_name=name, **self.CUTS) for name in ("左框", "右框")]
        self.assertEqual(self.save([{"section_type": "PROFILE", "title": "管材类", "lines": rows}]).status_code, 200)
        self.assertEqual(self.submit(10).status_code, 200)
        counts = BomLine.objects.filter(section__bom=self.bom).order_by("line_number").values_list("suggested_bar_count", flat=True)
        self.assertEqual(list(counts), [310, 300])

    def test_last_product_without_this_pipe_is_skipped(self):
        first, first_line, second, second_line = self.two_boms()
        self.bom = self.next_color_after(second)
        self.create_pipe(source_raw_bar_length_m="5.100")
        self.assertEqual(self.submit(10).status_code, 200)
        self.assertEqual(self.bars(first_line, second_line), [(0, 300), (10, 310)])

    def next_color_after(self, bom):
        from copy import copy
        product = copy(bom.product_line)
        product.pk = None
        product.line_number += 1
        product.save(force_insert=True)
        return create_bom(product_line=product, creation_method="BLANK", actor_employee=self.employee)

    def test_verified_bom_is_rechecked_and_stays_verified(self):
        first, first_line, second, second_line = self.two_boms()
        self.verify(first, "红")
        self.verify(second, "蓝")
        before = {pk: updated for pk, updated in Bom.objects.values_list("pk", "updated_at")}
        response = self.submit(20)
        self.assertEqual(response.status_code, 200, response.data)
        second.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((second.status, second.confirmation_reason), (BomStatus.VERIFIED, "按颜色核对"))
        self.assertEqual(self.bars(first_line, second_line), [(0, 300), (20, 320)])
        # 没有变化的 BOM 不重新确认，也不改更新时间。
        self.assertEqual(first.updated_at, before[first.pk])
        from apps.audit.models import AuditLog
        actions = set(AuditLog.objects.filter(object_type="BOM", object_id=str(second.pk)).values_list("action", flat=True))
        self.assertLessEqual({"UPDATE", "VERIFY"}, actions)
        # 留一条修改记录，原因系统自己写；没变的那款没有。
        data = self.client.get(f"/api/v1/boms/{second.pk}/changes/").data["data"]
        self.assertEqual([(row["reason"], row["changes"][0]["before"], row["changes"][0]["after"]) for row in data],
                         [("调整整单管材余量", "余量 8 根", "余量 20 根")])
        self.assertEqual(self.client.get(f"/api/v1/boms/{first.pk}/changes/").data["data"], [])

    def test_verified_bom_needs_the_verify_permission(self):
        first, first_line, second, second_line = self.two_boms()
        self.verify(second, "蓝")
        data = self.preview()
        self.user.user_permissions.remove(Permission.objects.get(content_type__app_label="boms", codename="verify_bom"))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        self.assertEqual(self.submit(20, data=data).status_code, 403)
        self.assertEqual(self.bars(second_line), [(3, 303)])

    def test_verified_bom_only_checks_its_pipes(self):
        first, first_line, second, second_line = self.two_boms()
        self.verify(first, "红")
        self.verify(second, "蓝")
        from rest_framework.exceptions import ValidationError
        with mock.patch("apps.boms.services.validate_hardware_weights", side_effect=ValidationError({"sections": "五金待补"})):
            self.assertEqual(self.submit(20).status_code, 200)
        self.assertEqual(self.bars(first_line, second_line), [(0, 300), (20, 320)])
        # 数量变了，采购通知要换成新的一条。
        from apps.wecom.models import NotificationEvent
        from ..notification_events import EVENT_CODE, bom_event_is_current
        events = NotificationEvent.objects.filter(event_code=EVENT_CODE, object_id=str(self.task.pk)).order_by("created_at")
        self.assertEqual([bom_event_is_current(event) for event in events], [False, True], events.values("status"))

    def test_failed_pipe_check_changes_nothing(self):
        first, first_line, second, second_line = self.two_boms(
            purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM", purchase_allowance_custom_bar_count=3)
        self.verify(second, "蓝")
        second_line.refresh_from_db()
        second_line.raw_values["import_material_matching_deferred"] = True
        second_line.save(update_fields=["raw_values"])
        second.refresh_from_db()
        confirmed_at = second.confirmed_at
        before = self.bars(first_line, second_line)
        response = self.submit(20)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(second.bom_number, str(response.data))
        self.assertIn("尚未核对", str(response.data))
        self.assertEqual(self.bars(first_line, second_line), before)
        second.refresh_from_db()
        self.assertEqual((second.status, second.confirmed_at), (BomStatus.VERIFIED, confirmed_at))

    def test_changed_bom_since_opening_is_refused(self):
        self.two_boms()
        data = self.preview()
        self.assertEqual(self.submit(5, data=data).status_code, 200)
        self.assertEqual(self.submit(6, data=data).status_code, 409)

    def test_issued_pipe_is_locked(self):
        first, first_line, second, second_line = self.two_boms()
        self.verify(first, "红")
        requirement = sync_pipe_requirement(first_line.pk)
        requirement.internal_issued_quantity = 10
        requirement.save()
        group, = self.preview()["groups"]
        self.assertIn("已发料", group["locked_reason"])
        self.assertEqual(self.submit(5).status_code, 409)

    def test_purchased_pipe_is_locked(self):
        from apps.procurement.models import PurchaseGroup, PurchaseGroupLine
        first, first_line, second, second_line = self.two_boms()
        group = PurchaseGroup.objects.create(group_number="PG-LOCK", production_task=self.task,
            production_task_number_snapshot=self.task.task_number, sales_order_number_snapshot="",
            customer_name_snapshot="", source_revision="x")
        PurchaseGroupLine.objects.create(purchase_group=group, line_number=1, source_snapshot={
            "source_contributions": [{"product_line_id": str(first.product_line_id),
                                      "component_identity": str(first_line.component_identity)}]})
        row, = self.preview()["groups"]
        self.assertIn("已下采购", row["locked_reason"])
        self.assertEqual(self.submit(5).status_code, 409)
        from django.utils import timezone
        group.archived_at = timezone.now()
        group.save()
        self.assertEqual(self.submit(5).status_code, 200)

    def test_incomplete_pipe_is_locked_and_bad_counts_are_rejected(self):
        self.create_pipe(tube_cut_piece_count="")
        group, = self.preview()["groups"]
        self.assertIn("补齐", group["locked_reason"])
        self.assertEqual(self.submit(5).status_code, 409)
        self.create_pipe(**self.CUTS)
        for bad in (-1, "1.5", "", None, 10**15):
            with self.subTest(bad=bad):
                self.assertEqual(self.submit(bad).status_code, 400)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class BomTaskNumberListTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    setUp = fixtures.MaterialFlowBomTests.setUp
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material

    def add_task(self, number):
        from copy import copy
        task = copy(self.task)
        task.pk = None
        task.task_number = task.contract_number = number
        task.save(force_insert=True)
        product = copy(self.product_line)
        product.pk = None
        product.production_task = task
        product.save(force_insert=True)
        return create_bom(product_line=product, creation_method="BLANK", actor_employee=self.employee)

    def numbers(self, **params):
        response = self.client.get("/api/v1/boms/", params)
        self.assertEqual(response.status_code, 200, response.data)
        return [row["production_task_number"] for row in response.data["data"]]

    def test_search_only_matches_task_number_and_orders_naturally(self):
        for number in ("HT90001-2", "HT90001-10", "HT90002", "HT90001"):
            self.add_task(number)
        ordered = ["HT90001", "HT90001-2", "HT90001-10", "HT90002"]
        self.assertEqual(self.numbers(task_number="ht9000", ordering="task_number"), ordered)
        self.assertEqual(self.numbers(task_number="HT9000", ordering="-task_number"), ordered[::-1])
        bom = Bom.objects.filter(production_task__task_number="HT90002").get()
        self.assertEqual(self.numbers(task_number=bom.bom_number), [])
        self.assertEqual(self.client.get("/api/v1/boms/", {"ordering": "bom_number"}).status_code, 400)
