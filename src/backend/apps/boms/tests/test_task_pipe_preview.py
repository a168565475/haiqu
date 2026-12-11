from copy import copy
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone
from apps.organizations.models import Employee

from ..models import BomLine, BomStatus
from ..services import create_bom
from . import test_material_flow_bom as fixtures


class TaskPipePreviewTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    setUp = fixtures.MaterialFlowBomTests.setUp
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material

    def add_product_line(self, number, color, task=None):
        product = copy(self.product_line)
        product.pk = None
        product.production_task = task or self.task
        product.line_number = number
        product.color_name_snapshot = color
        product.save(force_insert=True)
        return product

    def blank_bom(self, product):
        return create_bom(product_line=product, creation_method="BLANK", actor_employee=self.employee)

    def pipe_line(self, bom, part, base, extra, *, length="3.05", raw=None, total=None):
        section = bom.sections.get(title="管材类")
        if base is not None and extra is not None:
            total = base + extra
        saved = {} if total is None else dict(cutting_length_mm=500, pieces_per_product=1, pieces_per_bar=6,
            raw_bar_length_m=length, suggested_bar_count=total, suggested_purchase_meters=total * Decimal(length))
        return BomLine.objects.create(section=section, line_number=section.lines.count() + 1, part_name=part,
            material="铁", specification="25×1", **saved,
            raw_values={"source_inventory_material_id": str(self.pipe.pk), "source_raw_bar_length_m": length,
                        "base_purchase_bar_count": base, "purchase_allowance_bar_count": extra, **(raw or {})})

    def preview(self, bom):
        response = self.client.get(f"/api/v1/boms/{bom.pk}/task-pipe-preview/")
        self.assertEqual(response.status_code, 200)
        return response.data["data"]

    def test_current_bom_per_color_from_either_entry_and_saved_allowances(self):
        self.pipe_line(self.bom, "旧版背管", 999, 5)
        revised = self.blank_bom(self.product_line)
        revised.status = BomStatus.VERIFIED
        revised.save(update_fields=["status"])
        self.pipe_line(revised, "背管", 50, 5)
        second = self.blank_bom(self.add_product_line(2, "银灰"))
        line = self.pipe_line(second, "靠背支架", 50, 5)
        self.pipe_line(second, "新管", 10, 5, length="6")
        self.pipe_line(second, "外供", 20, 5, raw={"purchase_required": False})
        self.add_product_line(3, "待建")
        archived = self.blank_bom(self.add_product_line(4, "已撤"))
        self.pipe_line(archived, "已撤管", 200, 5)
        archived.archived_at = timezone.now()
        archived.save(update_fields=["archived_at"])
        other_task = copy(self.task)
        other_task.pk = None
        other_task.task_number = "HT-PIPE-OTHER"
        other_task.contract_number = other_task.task_number
        other_task.save(force_insert=True)
        self.pipe_line(self.blank_bom(self.add_product_line(1, "另一单", other_task)), "另一单", 1000, 5)
        other_section = second.sections.create(section_type="ACCESSORY", title="五金类", line_number=2)
        BomLine.objects.create(section=other_section, line_number=1, part_name="配件",
                               raw_values={"base_purchase_bar_count": 500})

        data = self.preview(second)
        self.assertEqual(self.preview(self.bom), data)
        self.assertEqual((data["product_count"], data["draft_count"], data["verified_count"]), (4, 1, 1))
        self.assertEqual((data["totals"]["base_bars"], data["totals"]["allowance_bars"], data["totals"]["total_bars"]), (110, 15, 125))
        self.assertEqual(len(data["groups"]), 2)
        repeated = next(group for group in data["groups"] if group["total_bars"] == 110)
        self.assertEqual([(item["bom_number"], item["part_names"], item["allowance_bars"]) for item in repeated["boms"]],
                         [(revised.bom_number, ["背管"], 5), (second.bom_number, ["靠背支架"], 5)])
        self.assertEqual(repeated["boms"][1]["color"], "银灰")
        line.raw_values["purchase_allowance_bar_count"] = 0
        line.suggested_bar_count = 50
        line.save(update_fields=["raw_values", "suggested_bar_count"])
        self.assertEqual(self.preview(second)["totals"]["total_bars"], 120)

    def test_legacy_and_unidentified_pipes_show_known_totals_without_guessing(self):
        self.pipe_line(self.bom, "旧管", None, None, total=22)
        for name in ("未选管一", "未选管二"):
            self.pipe_line(self.bom, name, None, None, raw={"source_inventory_material_id": ""})
        data = self.preview(self.bom)
        self.assertEqual(len(data["groups"]), 3)
        self.assertEqual(sum(group["identity_pending"] for group in data["groups"]), 2)
        self.assertEqual(data["totals"], {"base_bars": None, "allowance_bars": None, "total_bars": None,
                                        "known_total_bars": 22, "pending_lines": 2})

    def test_view_permission_and_task_scope(self):
        url = f"/api/v1/boms/{self.bom.pk}/task-pipe-preview/"
        view = Permission.objects.get(content_type__app_label="boms", codename="view_bom")
        self.user.user_permissions.set([view])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.user.user_permissions.clear()
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(url).status_code, 403)
        outside = type(self.user).objects.create_user(username="pipe_view_other")
        Employee.objects.create(user=outside, employee_code="PIPE_VIEW_OTHER", display_name="其他任务经办人")
        outside.user_permissions.add(view)
        self.client.force_authenticate(outside)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_empty_draft_is_counted_with_no_pipe_demand(self):
        data = self.preview(self.bom)
        self.assertEqual((data["draft_count"], data["verified_count"], data["groups"]), (1, 0, []))
        self.assertEqual(data["totals"]["total_bars"], 0)

    def test_one_color_using_the_same_pipe_in_two_parts_has_one_subtotal(self):
        self.pipe_line(self.bom, "背管", 12, 5)
        self.pipe_line(self.bom, "扶手", 18, 0)
        data = self.preview(self.bom)
        group, = data["groups"]
        subtotal, = group["boms"]
        self.assertEqual(subtotal["part_names"], ["背管", "扶手"])
        self.assertEqual((subtotal["base_bars"], subtotal["allowance_bars"], subtotal["total_bars"]), (30, 5, 35))
