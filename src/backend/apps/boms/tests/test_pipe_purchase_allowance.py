from decimal import Decimal

from django.db import transaction
from django.test import SimpleTestCase, TestCase, override_settings

from apps.procurement.pipe_purchase import pipe_source_snapshot, purchase_pipe_values
from ..api.serializers import BomLineWriteSerializer
from ..material_flow_calculations import MaterialFlowValueError, pipe_plan
from ..models import BomLine
from ..services import _sync_profile_lines_to_order_quantity, create_bom
from . import test_material_flow_bom as fixtures


class PipePurchaseAllowanceCalculationTests(SimpleTestCase):
    def test_raw_pipe_identity_uses_physical_specification_and_incoming_color(self):
        from ..pipe_purchase_identity import pipe_purchase_identity
        attrs = {"material": "铝", "shape": "方管", "section_size": "32*32", "thickness": "2"}
        selection = {"scope": "BASE", "processing_state": "RAW", "attributes": attrs}
        row = {"material_catalog_id": "back", "material_selection": selection, "source_raw_bar_length_m": "6"}
        key = pipe_purchase_identity(row)
        self.assertIsNotNone(key)
        self.assertEqual(pipe_purchase_identity({**row, "material_catalog_id": "leg", "tube_coating_color": "黑",
            "material_selection": {**selection, "attributes": {**attrs, "section_size": "32×32mm", "thickness": "2.0"}}}), key)
        for changed in ({"hardness": "T6"}, {"source_raw_bar_length_m": "5.8"},
                        {"material_selection": {**selection, "attributes": {**attrs, "color": "黑"}}},
                        {"material_selection": {**selection, "attributes": {**attrs, "thickness": "1.5"}}},
                        {"material_selection": {**selection, "attributes": {**attrs, "length": "5.8"}}}):
            with self.subTest(changed=changed):
                self.assertNotEqual(pipe_purchase_identity({**row, **changed}), key)
        self.assertIsNone(pipe_purchase_identity({**row, "purchase_required": False}))
        self.assertIsNone(pipe_purchase_identity({**row, "material_selection": {**selection, "processing_state": "PROCESSED"}}))

    def plan(self, **changes):
        return pipe_plan(**{
            "cutting_length_mm": 500, "pieces_per_product": 1, "pieces_per_bar": 1,
            "order_quantity": 500, "purchase_allowance_mode": "AUTO", **changes,
        })

    def test_automatic_bucket_boundaries(self):
        for base, rule, allowance in ((1, "PLUS_5", 5), (500, "PLUS_5", 5),
                (501, "PLUS_8", 8), (1000, "PLUS_8", 8), (1001, "PERCENT_1", 10),
                (5000, "PERCENT_1", 50), (5001, "PERCENT_1", 50)):
            with self.subTest(base=base):
                result = self.plan(order_quantity=base)
                self.assertEqual((result["base_purchase_bar_count"], result["purchase_allowance_rule"],
                    result["purchase_allowance_bar_count"], result["suggested_bar_count"]),
                    (base, rule, allowance, base + allowance))

    def test_manual_options_are_available_in_every_bucket(self):
        for base in (1, 501, 1001, 5001):
            for rule, extra in (("NONE", 0), ("PLUS_5", 5), ("PLUS_8", 8),
                    ("PERCENT_0_5", (base + 100) // 200), ("PERCENT_1", (base + 50) // 100)):
                with self.subTest(base=base, rule=rule):
                    result = self.plan(order_quantity=base, purchase_allowance_mode="MANUAL", purchase_allowance_rule=rule)
                    self.assertEqual(result["suggested_bar_count"], base + extra)

    def test_round_base_roots_before_percentage_allowance(self):
        result = self.plan(order_quantity=1000, pieces_per_product=2, pieces_per_bar=6,
                           purchase_allowance_mode="MANUAL", purchase_allowance_rule="PERCENT_1")
        self.assertEqual((result["base_purchase_bar_count"], result["purchase_allowance_bar_count"],
                          result["suggested_bar_count"]), (334, 3, 337))

    def test_percentage_ties_round_up_only_for_new_calculations(self):
        for rule, cases in (("PERCENT_1", [(49, 0), (50, 1), (51, 1), (1250, 13)]),
                            ("PERCENT_0_5", [(99, 0), (100, 1), (101, 1), (500, 3)])):
            for roots, expected in cases:
                with self.subTest(rule=rule, roots=roots):
                    result = self.plan(order_quantity=roots, purchase_allowance_mode="MANUAL", purchase_allowance_rule=rule)
                    self.assertEqual((result["calculation_version"], result["purchase_allowance_bar_count"]), (5, expected))
        old = self.plan(calculation_version=4, order_quantity=1001)
        self.assertEqual((old["calculation_version"], old["purchase_allowance_bar_count"]), (4, 11))

    def test_explicit_new_rule_replaces_source_allowance_without_losing_source(self):
        result = self.plan(source_purchase_allowance_percent="20", purchase_allowance_mode="MANUAL",
                           purchase_allowance_rule="PLUS_8")
        self.assertEqual(result["suggested_bar_count"], 508)
        self.assertEqual(Decimal(result["source_purchase_allowance_percent"]), Decimal("20"))

    def test_legacy_snapshots_do_not_gain_new_keys(self):
        for version, roots in ((2, 505), (3, 500)):
            result = self.plan(calculation_version=version, purchase_allowance_mode=None)
            self.assertEqual(result["suggested_bar_count"], roots)
            self.assertNotIn("base_purchase_bar_count", result)
            self.assertNotIn("purchase_allowance_mode", result)

    def test_version_four_defaults_to_auto_and_invalid_contract_is_rejected(self):
        self.assertEqual(self.plan(calculation_version=4, purchase_allowance_mode=None)["suggested_bar_count"], 505)
        for changes in ({"purchase_allowance_mode": "OTHER"}, {"purchase_allowance_rule": "OTHER"},
                {"purchase_allowance_mode": "MANUAL"}, {"purchase_allowance_mode": "", "purchase_allowance_rule": "PLUS_5"}):
            with self.subTest(changes=changes), self.assertRaises(MaterialFlowValueError):
                self.plan(**changes)

    def test_serializer_rejects_invalid_rule_and_ignores_client_derived_counts(self):
        serializer = BomLineWriteSerializer(data={"part_name": "管材", "purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "NONE",
                                                 "base_purchase_bar_count": 999, "purchase_allowance_bar_count": 999})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertNotIn("base_purchase_bar_count", serializer.validated_data)
        self.assertNotIn("purchase_allowance_bar_count", serializer.validated_data)
        for data in ({"purchase_allowance_mode": "MANUAL"}, {"purchase_allowance_rule": "PLUS_5"},
                     {"purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "OTHER"}):
            serializer = BomLineWriteSerializer(data={"part_name": "管材", **data})
            self.assertFalse(serializer.is_valid())

    def test_custom_allowance_requires_a_signed_integer_within_range(self):
        payload = {"part_name": "管材", "purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "CUSTOM"}
        for count in (None, "", "-", "--5", "1.5", "-1.5", 100000000000000, -100000000000000):
            with self.subTest(count=count):
                serializer = BomLineWriteSerializer(data={**payload, "purchase_allowance_custom_bar_count": count})
                self.assertFalse(serializer.is_valid())
                self.assertIn("purchase_allowance_custom_bar_count", serializer.errors)
        for count in (-1, "-5", 0, 5):
            serializer = BomLineWriteSerializer(data={**payload, "purchase_allowance_custom_bar_count": count})
            self.assertTrue(serializer.is_valid(), serializer.errors)
            self.assertEqual(serializer.validated_data["purchase_allowance_custom_bar_count"], int(count))

    def test_deduction_replaces_automatic_allowance_and_preserves_whole_bar_issue_capacity(self):
        options = dict(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                       pieces_per_bar=6, order_quantity=599)
        result = self.plan(**options, purchase_allowance_custom_bar_count=-5, source_purchase_allowance_percent="10")
        self.assertEqual((result["base_purchase_bar_count"], result["purchase_allowance_bar_count"],
                          result["suggested_bar_count"], result["suggested_purchase_meters"]), (100, -5, 95, "289.75"))
        self.assertEqual((result["demand_pieces"], result["allowance_pieces"]), (599, 600))
        self.assertEqual(self.plan(**options, purchase_allowance_custom_bar_count=-99)["suggested_bar_count"], 1)
        for count in (-100, -101):
            with self.subTest(count=count), self.assertRaisesRegex(MaterialFlowValueError, "至少保留 1 根"):
                self.plan(**options, purchase_allowance_custom_bar_count=count)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class PipePurchaseAllowanceApiTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    setUp = fixtures.MaterialFlowBomTests.setUp
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material
    get = fixtures.MaterialFlowBomTests.get
    pipe_payload = fixtures.MaterialFlowBomTests.pipe_payload
    save = fixtures.MaterialFlowBomTests.save

    def create_pipe(self, **changes):
        response = self.save([{"section_type": "PROFILE", "title": "管材类", "lines": [self.pipe_payload(**changes)]}])
        self.assertEqual(response.status_code, 200, response.data)
        return BomLine.objects.get(section__bom=self.bom)

    def row(self):
        sections = self.get().data["data"]["sections"]
        return sections, next(section for section in sections if section["section_type"] == "PROFILE")["lines"][0]

    def next_color(self, *, copy_from=None):
        from copy import copy
        product = copy(self.product_line)
        product.pk = None
        product.line_number += 1
        product.save(force_insert=True)
        return create_bom(product_line=product, creation_method="COPY" if copy_from else "BLANK",
                          source_bom=copy_from, actor_employee=self.employee)

    def four_products(self):
        from copy import copy

        products = [self.product_line]
        for number in (2, 3, 4):
            product = copy(self.product_line)
            product.pk = None
            product.line_number = number
            product.save(force_insert=True)
            products.append(product)
        return products

    def test_four_products_apply_the_shared_pipe_allowance_once_on_the_last_bom(self):
        from ..task_pipe_preview import task_pipe_preview

        a, b, c, d = self.four_products()
        lines = []
        for position, product in enumerate((a, d, c, b), 1):
            if product != self.product_line:
                self.bom = create_bom(product_line=product, creation_method="BLANK", actor_employee=self.employee)
            lines.append(self.create_pipe(unit_consumption="3", tube_cut_piece_count="10"))
            self.assertEqual(self.get().data["data"]["pipe_allowance_order"], {"position": position, "product_count": 4})

        for line, extra in zip(lines, (0, 0, 0, 12), strict=True):
            line.refresh_from_db()
            snapshot = pipe_source_snapshot(line)
            self.assertEqual((snapshot["base_purchase_bar_count"], snapshot["purchase_allowance_bar_count"],
                              snapshot["suggested_bar_count"]), (300, extra, 300 + extra))
        totals = task_pipe_preview(self.task)["totals"]
        self.assertEqual((totals["base_bars"], totals["allowance_bars"], totals["total_bars"]), (1200, 12, 1212))

    def test_last_draft_recredits_early_edits_and_each_product_contributes_once(self):
        from ..task_pipe_preview import task_pipe_preview
        a, b, c, d = self.four_products()
        first = self.bom
        cuts = {"unit_consumption": "3", "tube_cut_piece_count": "10"}
        self.create_pipe(**cuts, purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM", purchase_allowance_custom_bar_count=3)
        for product in (d, b, c):
            self.bom = create_bom(product_line=product, creation_method="BLANK", actor_employee=self.employee)
            last_line = self.create_pipe(**cuts)
        last = self.bom
        self.assertEqual(last_line.suggested_bar_count, 309)
        sections, _ = self.row()
        self.assertEqual(self.save(sections).status_code, 200)
        prior_etag = self.get()["ETag"]
        self.bom = create_bom(product_line=a, creation_method="COPY", source_bom=first, actor_employee=self.employee)
        self.assertEqual(self.get().data["data"]["pipe_allowance_order"], {"position": 1, "product_count": 4})
        sections, row = self.row()
        row["purchase_allowance_custom_bar_count"] = 20
        self.assertEqual(self.save(sections).status_code, 200)
        self.bom = last
        last_line.refresh_from_db()
        self.assertEqual(last_line.suggested_bar_count, 300)
        self.assertNotEqual(prior_etag, self.get()["ETag"])
        self.assertEqual(task_pipe_preview(self.task)["totals"]["total_bars"], 1220)
        # 确认后，其他颜色改余量不覆盖已确认的采购依据。
        self.assertEqual(fixtures.MaterialFlowBomTests.verify(self).status_code, 200)
        self.bom = a.boms.order_by("-version_number").first()
        sections, row = self.row()
        row["purchase_allowance_custom_bar_count"] = 0
        self.assertEqual(self.save(sections).status_code, 200)
        last_line.refresh_from_db()
        self.assertEqual(pipe_source_snapshot(last_line)["suggested_bar_count"], 300)

    def test_deleting_early_bom_moves_automatic_allowance_to_rebuilt_final_product(self):
        second = self.next_color()
        first = self.bom
        self.create_pipe()
        self.bom = second
        previous_closing = self.create_pipe()
        self.assertEqual(previous_closing.suggested_bar_count, 342)
        self.bom = first
        deleted = self.client.delete(f"/api/v1/boms/{first.pk}/", HTTP_IF_MATCH=self.get()["ETag"])
        self.assertEqual(deleted.status_code, 204, deleted.data)
        previous_closing.refresh_from_db()
        self.assertEqual(previous_closing.suggested_bar_count, 334)
        self.bom = create_bom(product_line=self.product_line, creation_method="BLANK", actor_employee=self.employee)
        self.assertEqual(self.get().data["data"]["pipe_allowance_order"]["position"], 2)
        self.assertEqual(self.create_pipe().suggested_bar_count, 342)

    def test_multiple_parts_of_one_raw_pipe_get_one_allowance_and_no_absent_pipe_is_created(self):
        from ..task_pipe_preview import task_pipe_preview
        second = self.next_color()
        original = self.bom
        rows = [self.pipe_payload(unit_consumption="3", tube_cut_piece_count="10"),
                self.pipe_payload(part_name="独用长料", unit_consumption="2", tube_cut_piece_count="10", source_raw_bar_length_m="5.100")]
        response = self.save([{"section_type": "PROFILE", "title": "管材类", "lines": rows}])
        self.assertEqual(response.status_code, 200, response.data)
        self.bom = second
        rows = [self.pipe_payload(part_name=name, unit_consumption="3", tube_cut_piece_count="10") for name in ("左框", "右框")]
        response = self.save([{"section_type": "PROFILE", "title": "管材类", "lines": rows}])
        self.assertEqual(response.status_code, 200, response.data)
        purchases = list(BomLine.objects.filter(section__bom=second).order_by("line_number").values_list("suggested_bar_count", flat=True))
        self.assertEqual(purchases, [308, 300])
        self.assertEqual(BomLine.objects.filter(section__bom=original, suggested_bar_count=200).count(), 1)
        self.assertEqual(task_pipe_preview(self.task)["totals"]["total_bars"], 1108)

    def test_saved_percentage_reaches_procurement_and_old_bom_keeps_its_snapshot(self):
        from ..material_flow_bom import apply_line_quantities
        line = self.create_pipe(purchase_allowance_mode="MANUAL", purchase_allowance_rule="PERCENT_1")
        self.assertEqual((line.raw_values["pipe_plan_version"], line.suggested_bar_count), (5, 337))
        current = pipe_source_snapshot(line)
        self.assertEqual(current["suggested_bar_count"], 337)
        self.assertEqual(purchase_pipe_values(current, {"actual_purchase_quantity": current["suggested_purchase_weight_kg"]})["actual_bar_count"], 337)

        line.raw_values["pipe_plan_version"] = 4
        apply_line_quantities(line, self.bom.order_quantity)
        line.save()
        line.refresh_from_db()
        old = pipe_source_snapshot(line)
        self.assertEqual((old["suggested_bar_count"], old["calculation_version"]), (338, 4))
        sections, row = self.row()
        self.assertEqual(self.save(sections).status_code, 200)
        line.refresh_from_db()
        self.assertEqual(pipe_source_snapshot(line), old)
        row.update(purchase_allowance_rule="PERCENT_0_5")
        self.assertEqual(self.save(sections).status_code, 200)
        line.refresh_from_db()
        self.assertEqual((line.raw_values["pipe_plan_version"], pipe_source_snapshot(line)["suggested_bar_count"]), (5, 336))

    def test_last_color_credits_preexisting_allowance_and_keeps_user_override(self):
        original = self.create_pipe()
        first_bom = self.bom
        self.bom = self.next_color()
        reused = self.create_pipe(part_name="另一款的座架")
        self.assertEqual((reused.raw_values["purchase_allowance_mode"], reused.suggested_bar_count), ("AUTO", 337))
        self.assertEqual(self.get().data["data"]["previous_pipe_purchases"][0]["bom_number"], first_bom.bom_number)
        sections, row = self.row()
        row.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="NONE")
        self.assertEqual(self.save(sections).status_code, 200)
        reused.refresh_from_db()
        self.assertEqual(reused.suggested_bar_count, 334)
        # 另一种长料只在这一款使用。
        new_pipe = self.create_pipe(source_raw_bar_length_m="3.100")
        self.assertEqual((new_pipe.raw_values["purchase_allowance_mode"], new_pipe.suggested_bar_count), ("AUTO", 339))
        original.refresh_from_db()
        self.assertEqual(original.suggested_bar_count, 339)

    def test_copy_to_another_color_resets_repeated_pipe_but_same_product_revision_keeps_choice(self):
        original = self.create_pipe(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                                    purchase_allowance_custom_bar_count=12)
        other = self.next_color(copy_from=self.bom)
        repeated = BomLine.objects.get(section__bom=other)
        self.assertEqual((repeated.suggested_bar_count, repeated.raw_values["purchase_allowance_mode"]), (334, "AUTO"))
        revision = create_bom(product_line=self.product_line, creation_method="COPY", source_bom=self.bom, actor_employee=self.employee)
        self.assertEqual(BomLine.objects.get(section__bom=revision).suggested_bar_count, original.suggested_bar_count)

    def test_new_pipe_defaults_to_auto_and_derived_counts_cannot_be_spoofed(self):
        line = self.create_pipe(base_purchase_bar_count=1, purchase_allowance_bar_count=999, branch_count="1")
        self.assertEqual((line.branch_count, line.suggested_bar_count, line.total_purchase_quantity), ("339", 339, "1033.95"))
        _, row = self.row()
        self.assertEqual((row["base_purchase_bar_count"], row["purchase_allowance_bar_count"],
                          row["purchase_allowance_mode"], row["purchase_allowance_rule"]), (334, 5, "AUTO", "PLUS_5"))

    def test_manual_zero_survives_save_quantity_sync_and_purchase_snapshot(self):
        line = self.create_pipe(purchase_allowance_mode="MANUAL", purchase_allowance_rule="NONE")
        self.bom.order_quantity = 3000
        self.bom.save(update_fields=["order_quantity"])
        with transaction.atomic():
            _sync_profile_lines_to_order_quantity(self.bom, previous_order_quantity=1000)
        line.refresh_from_db()
        self.assertEqual((line.suggested_bar_count, line.raw_values["purchase_allowance_rule"]), (1000, "NONE"))
        snapshot = pipe_source_snapshot(line)
        self.assertEqual((snapshot["base_purchase_bar_count"], snapshot["purchase_allowance_bar_count"]), (1000, 0))
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError) as missing:
            purchase_pipe_values(snapshot, {})
        self.assertIn("actual_purchase_quantity", missing.exception.detail)
        purchase = purchase_pipe_values(snapshot, {"actual_purchase_quantity": snapshot["suggested_purchase_weight_kg"]})
        self.assertEqual(purchase["actual_bar_count"], 1000)
        self.assertEqual(purchase["calculation_snapshot"], snapshot)
        self.assertEqual(purchase["suggested_bar_count"], 1000)
        sections, row = self.row()
        self.assertEqual(row["purchase_allowance_bar_count"], 0)
        row["notes"] = "保留手选"
        row.pop("purchase_allowance_mode")
        row.pop("purchase_allowance_rule")
        self.assertEqual(self.save(sections).status_code, 200)
        line.refresh_from_db()
        self.assertEqual(line.raw_values["purchase_allowance_mode"], "MANUAL")

    def test_two_colors_purchase_order_uses_saved_allowance_once(self):
        self.check_two_colors_purchase_order(8, "PLUS_8")

    def test_two_colors_purchase_order_keeps_deduction_in_total_and_per_color(self):
        self.check_two_colors_purchase_order(-5, "CUSTOM")

    def check_two_colors_purchase_order(self, last_extra, last_rule):
        from uuid import uuid4
        from django.contrib.auth.models import Permission
        from apps.procurement.models import PurchaseGroup, PurchaseOrder
        from apps.procurement.tests.test_purchase_order_api import PurchaseOrderApiTests
        from apps.reference_data.models import ProductColor
        from ..services import confirm_bom_product

        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="procurement"))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        first, second = self.bom, self.next_color()
        sources = []
        for bom, shade, extra in ((first, "红", 0), (second, "蓝", last_extra)):
            self.bom = bom
            selection = {} if extra else {"purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "NONE"}
            if extra < 0:
                selection = {"purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "CUSTOM",
                             "purchase_allowance_custom_bar_count": extra}
            self.create_pipe(**selection)
            color = ProductColor.objects.create(color_card="PIPE", color_code=shade, color_name=shade)
            confirm_bom_product(bom=bom, product=self.product, product_color=color, color_code=shade,
                                actor_employee=self.employee)
            response = self.client.post(f"/api/v1/boms/{bom.pk}/verify/",
                {"quantity_confirmation_reason": "测试按颜色核对"}, format="json", HTTP_IF_MATCH=self.get()["ETag"])
            self.assertEqual(response.status_code, 200, response.data)

        for bom, extra in ((first, 0), (second, last_extra)):
            source = PurchaseOrderApiTests.get_source(self, self.task, bom)
            self.assertEqual(source.status_code, 200, source.data)
            data = source.data["data"]
            self.assertTrue(data["can_create"], data["blockers"])
            row, = data["lines"]
            self.assertEqual(row["suggested_bar_count"], 334 + extra)
            sources.append({"bom_id": str(bom.pk), "source_revision": data["source_revision"]})

        preview = self.client.get(f"/api/v1/boms/{second.pk}/task-pipe-preview/")
        self.assertEqual(preview.status_code, 200, preview.data)
        group, = preview.data["data"]["groups"]
        total = 668 + last_extra
        self.assertEqual((group["base_bars"], group["allowance_bars"], group["total_bars"]), (668, last_extra, total))
        self.assertEqual([(x["color"], x["allowance_bars"]) for x in group["boms"]], [("红", 0), ("蓝", last_extra)])

        result = self.client.post("/api/v1/purchase-groups/",
            {"production_task_id": str(self.task.pk), "sources": sources}, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        demand = result.data["data"]
        line, = demand["progress"]["lines"]
        snapshot = line["source_snapshot"]
        frozen = PurchaseGroup.objects.get(pk=demand["id"]).lines.get().source_snapshot
        self.assertCountEqual([(x["product_color"], x["source_snapshot"]["calculation_snapshot"]["purchase_allowance_rule"])
                               for x in frozen["source_contributions"]], [("红", "NONE"), ("蓝", last_rule)])
        url = f"/api/v1/purchase-groups/{demand['id']}/"
        weight = snapshot["suggested_purchase_weight_kg"]
        result = self.client.post(url + "batches/", {"request_id": str(uuid4()), "batch_type": "NORMAL",
            "currency_id": str(self.currency.pk), "lines": [{"purchase_group_line_id": line["id"],
            "actual_purchase_quantity": weight}]}, format="json", HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.assertEqual(result.status_code, 201, result.data)
        saved = PurchaseOrder.objects.get(pk=result.data["data"]["id"]).lines.get()
        self.assertEqual((saved.suggested_bar_count, saved.actual_bar_count), (total, total))
        self.assertEqual((saved.calculation_snapshot["base_purchase_bar_count"],
                          saved.calculation_snapshot["purchase_allowance_bar_count"]), (668, last_extra))
        self.assertEqual(saved.actual_purchase_weight_kg, Decimal(weight))
        self.assertEqual(saved.actual_purchase_meters, Decimal("3.05") * total)
        detail = self.client.get(f"/api/v1/purchase-orders/{saved.purchase_order_id}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["data"]["lines"][0]["actual_bar_count"], total)

    def test_deduction_preview_save_readback_and_rejection_of_excessive_deduction(self):
        custom = {"purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "CUSTOM",
                  "purchase_allowance_custom_bar_count": "-5"}
        payload = {"kind": "PIPE", "order_quantity": "1000", "cutting_length_mm": "500",
                   "pieces_per_product": "1", "pieces_per_bar": "10", **custom}
        url = "/api/v1/boms/material-flow-preview/"
        preview = self.client.post(url, payload, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["data"]["suggested_bar_count"], 95)
        line = self.create_pipe(unit_consumption="1", tube_cut_piece_count="10", **custom)
        sections, row = self.row()
        self.assertEqual((row["purchase_allowance_custom_bar_count"], row["purchase_allowance_bar_count"]), (-5, -5))
        plan = pipe_source_snapshot(line)
        self.assertEqual((plan["suggested_bar_count"], plan["suggested_purchase_meters"]), (95, "479.75"))
        self.assertEqual(Decimal(plan["suggested_purchase_weight_kg"]), Decimal(plan["raw_bar_weight_kg"]) * 95)
        for obj in (row, payload):
            obj["purchase_allowance_custom_bar_count"] = -100
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 400)
        self.assertEqual(self.save(sections).status_code, 400)
        line.refresh_from_db()
        self.assertEqual(line.suggested_bar_count, 95)

    def test_deduction_on_revision_preserves_base_issue_limit_and_protects_excess_issues(self):
        from apps.material_issues.pipe_requirements import sync_pipe_requirement

        original = self.create_pipe()
        self.assertEqual(fixtures.MaterialFlowBomTests.verify(self).status_code, 200)
        requirement = sync_pipe_requirement(original.pk)
        self.assertEqual(requirement.required_quantity, 339 * 6)
        self.bom = create_bom(product_line=self.product_line, creation_method="COPY", source_bom=self.bom,
                              actor_employee=self.employee)
        sections, row = self.row()
        row.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                   purchase_allowance_custom_bar_count=-5)
        self.assertEqual(self.save(sections).status_code, 200)
        revised = BomLine.objects.get(section__bom=self.bom)
        self.assertEqual(revised.suggested_bar_count, 329)
        requirement.internal_issued_quantity = 335 * 6
        requirement.save()
        blocked = fixtures.MaterialFlowBomTests.verify(self)
        self.assertEqual(blocked.status_code, 400, blocked.data)
        self.assertIn("已发支数", str(blocked.data))
        requirement.internal_issued_quantity = 334 * 6
        requirement.save()
        verified = fixtures.MaterialFlowBomTests.verify(self, change_reason="少买几根")
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(sync_pipe_requirement(revised.pk).required_quantity, 334 * 6)

    def test_auto_changes_bucket_after_order_quantity_sync(self):
        line = self.create_pipe()
        self.bom.order_quantity = 1501
        self.bom.save(update_fields=["order_quantity"])
        with transaction.atomic():
            _sync_profile_lines_to_order_quantity(self.bom, previous_order_quantity=1000)
        line.refresh_from_db()
        self.assertEqual((line.raw_values["base_purchase_bar_count"], line.raw_values["purchase_allowance_rule"],
                          line.suggested_bar_count), (501, "PLUS_8", 509))

    def test_custom_count_matches_preview_save_and_purchase_after_quantity_sync(self):
        custom = {"purchase_allowance_mode": "MANUAL", "purchase_allowance_rule": "CUSTOM",
                  "purchase_allowance_custom_bar_count": 12}
        preview = self.client.post("/api/v1/boms/material-flow-preview/", {
            "kind": "PIPE", "order_quantity": "1000", "cutting_length_mm": "500",
            "pieces_per_product": "2", "pieces_per_bar": "6", **custom,
        }, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data["data"]["suggested_bar_count"], 346)
        line = self.create_pipe(**custom, source_purchase_allowance_percent="1")
        self.assertEqual(line.suggested_bar_count, 346)
        _, row = self.row()
        self.assertEqual(row["purchase_allowance_custom_bar_count"], 12)

        self.bom.order_quantity = 3000
        self.bom.save(update_fields=["order_quantity"])
        with transaction.atomic():
            _sync_profile_lines_to_order_quantity(self.bom, previous_order_quantity=1000)
        line.refresh_from_db()
        self.assertEqual(line.suggested_bar_count, 1012)
        self.assertEqual(pipe_source_snapshot(line)["purchase_allowance_bar_count"], 12)

        sections, row = self.row()
        row.update(purchase_allowance_mode="AUTO", purchase_allowance_rule="",
                   purchase_allowance_custom_bar_count=None)
        response = self.save(sections)
        self.assertEqual(response.status_code, 200, response.data)
        line.refresh_from_db()
        self.assertEqual(line.suggested_bar_count, 1008)
        self.assertNotIn("purchase_allowance_custom_bar_count", line.raw_values)

    def test_copy_preserves_manual_selection_and_recalculates_for_target_quantity(self):
        original = self.create_pipe(purchase_allowance_mode="MANUAL", purchase_allowance_rule="PERCENT_0_5")
        self.product_line.quantity = 3000
        self.product_line.save(update_fields=["quantity"])
        copied = create_bom(product_line=self.product_line, creation_method="COPY", source_bom=self.bom,
                            actor_employee=self.employee)
        line = BomLine.objects.get(section__bom=copied)
        self.assertEqual((line.raw_values["purchase_allowance_mode"], line.raw_values["purchase_allowance_rule"],
            line.raw_values["base_purchase_bar_count"], line.raw_values["purchase_allowance_bar_count"], line.suggested_bar_count),
            ("MANUAL", "PERCENT_0_5", 1000, 5, 1005))
        original.refresh_from_db()
        self.assertEqual((original.suggested_bar_count, original.raw_values["base_purchase_bar_count"]), (336, 334))

    def test_source_percentage_stays_legacy_until_explicit_selection(self):
        line = self.create_pipe(source_purchase_allowance_percent="1")
        self.assertEqual(line.suggested_bar_count, 337)
        sections, row = self.row()
        self.assertIsNone(row["base_purchase_bar_count"])
        row.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="PLUS_8")
        response = self.save(sections)
        self.assertEqual(response.status_code, 200, response.data)
        line.refresh_from_db()
        self.assertEqual(line.suggested_bar_count, 342)
        self.assertEqual(Decimal(line.raw_values["source_purchase_allowance_percent"]), Decimal("1"))

    def test_invalid_options_and_non_pipe_use_are_atomic(self):
        line = self.create_pipe()
        for mode, rule in (("MANUAL", "BAD"), ("MANUAL", ""), ("BAD", "PLUS_5"), ("", "")):
            sections, row = self.row()
            row.update(purchase_allowance_mode=mode, purchase_allowance_rule=rule)
            self.assertEqual(self.save(sections).status_code, 400)
        response = self.save([{"section_type": "ACCESSORY", "title": "五金件", "lines": [
            {"part_name": "错误分类", "purchase_allowance_mode": "AUTO"}]}])
        self.assertEqual(response.status_code, 400)
        line.refresh_from_db()
        self.assertEqual(line.suggested_bar_count, 339)

    def test_preview_matches_save_and_rejects_non_pipe_allowance(self):
        endpoint = "/api/v1/boms/material-flow-preview/"
        payload = {"kind": "PIPE", "order_quantity": "1000", "cutting_length_mm": "500",
                   "pieces_per_product": "2", "pieces_per_bar": "6", "purchase_allowance_mode": "AUTO"}
        before = BomLine.objects.count()
        response = self.client.post(endpoint, payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["data"]["base_purchase_bar_count"], response.data["data"]["suggested_bar_count"]), (334, 339))
        self.assertEqual(self.client.post(endpoint, {**payload, "kind": "FABRIC", "unit_consumption": "2"}, format="json").status_code, 400)
        self.assertEqual(BomLine.objects.count(), before)
