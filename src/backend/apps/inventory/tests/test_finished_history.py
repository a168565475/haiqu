import hashlib
import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.wecom.models import NotificationEvent

from ..finished_history import AUDIT_TYPE, MATERIAL, PLAN, calculate_ledger, process_ledger, read_options
from ..models import (FinishedGoodsOutbound, FinishedGoodsOutboundLine, FinishedGoodsReceipt,
                      LegacyFinishedOrder, WarehouseLocation, WarehouseZone)
from ..selectors import finished_goods_stock, finished_goods_outbounds, finished_task_stock_page
from ..services import create_finished_goods_outbound
from .test_assembly_receipts import AssemblyFixture
from .test_finished_history_calculation import board, calculate, plan_row


class FinishedHistoryTests(AssemblyFixture, APITestCase):
    def setUp(self):
        self.prepare(quantity=100)
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.task.task_number = "HTT9001"
        self.task.save(update_fields=["task_number"])
        WarehouseZone.objects.create(warehouse_id=self.warehouse_id, zone_name="四楼")
        self.ledger = calculate(board("T90", floor="一楼", shipments=[(45003, 3), (45001, 1), (45002, 2)]),
                                board("T90", floor="一楼", quantity=6), board("T9001", shipments=[(None, 2)], pack=None))

    def test_preview_apply_retry_and_normal_outbound(self):
        preview = process_ledger(self.ledger)
        self.assertEqual(preview["在办单"]["T9001"]["挂任务批次"], 1)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        self.assertFalse(WarehouseLocation.objects.filter(location_number="未分库位").exists())
        events = NotificationEvent.objects.count()
        with (patch("apps.inventory.notification_events.finished_outbound_confirmed") as shipped,
              patch("apps.inventory.notification_events.assembly_receipt_confirmed") as received):
            process_ledger(self.ledger, audit_actor=self.employee)
            self.assertTrue(process_ledger(self.ledger, audit_actor=self.employee)["already_imported"])
            shipped.assert_not_called()
            received.assert_not_called()
        self.assertEqual(NotificationEvent.objects.count(), events)
        self.assertEqual(AuditLog.objects.filter(object_type=AUDIT_TYPE).count(), 2)
        self.assertEqual(LegacyFinishedOrder.objects.get().order_number, "T90")
        self.assertEqual(FinishedGoodsReceipt.objects.count(), 2)
        old = finished_goods_stock().get(source_type="OFF_TASK")
        task = finished_goods_stock().get(source_type="PRODUCTION_ORDER")
        self.assertEqual(task.production_task_product_id, self.line.pk)
        self.assertTrue(task.assembly_source.snapshot["warehouse_direct"])
        self.assertEqual(task.outbound_lines.get().quantity_per_box, 1)
        self.assertIsNone(task.outbound_lines.get().outbound.shipment_date)
        self.assertEqual(task.location.location_number, "未分库位")
        self.assertEqual((old.remaining_quantity, old.remaining_box_slots), (10, 2))
        self.assertEqual(str(old.location_id), str(self.location_id))
        self.assertEqual(timezone.localtime(old.received_at).hour, 12)
        self.assertEqual(timezone.localdate(old.received_at), old.off_task_source.receipt_date)
        self.assertEqual(finished_task_stock_page(keyword="T90", offset=0, limit=10)[0], 2)
        self.assertEqual(finished_goods_outbounds().count(), 4)
        self.assertEqual(list(old.outbound_lines.order_by("outbound__outbound_at").values_list(
            "before_quantity", "after_quantity")), [(16, 15), (15, 13), (13, 10)])

        def ship(quantity):
            return create_finished_goods_outbound(
                items=[dict(receipt_id=old.pk, outbound_quantity=quantity, quantity_per_box=5,
                            expected_remaining_quantity=old.remaining_quantity)],
                receiver_name="", used_for_order_number="T90", remark="", actor_employee=self.employee,
                request=SimpleNamespace(user=self.user, employee=self.employee, META={}),
            )

        ship(4)
        old.refresh_from_db()
        self.assertEqual(old.remaining_quantity, 6)
        with self.assertRaises(ValidationError):
            ship(7)
        old.refresh_from_db()
        self.assertEqual(old.remaining_quantity, 6)

    def test_failure_rolls_back_sources_inventory_locations_and_orders(self):
        with patch("apps.core.audit.write_audit_log", side_effect=RuntimeError("中途失败")):
            with self.assertRaises(RuntimeError):
                process_ledger(self.ledger, audit_actor=self.employee)
        for model in (FinishedGoodsReceipt, FinishedGoodsOutboundLine, FinishedGoodsOutbound, LegacyFinishedOrder):
            self.assertFalse(model.objects.exists())
        self.assertFalse(WarehouseLocation.objects.filter(location_number="未分库位").exists())
        self.assertFalse(WarehouseZone.objects.filter(zone_name="楼层待查").exists())

    def test_over_limit_is_not_off_task_and_capacity_is_respected(self):
        ledger = calculate(board(quantity=111), board("T90", floor="一楼", quantity=11))
        result = process_ledger(ledger, audit_actor=self.employee)
        self.assertEqual(result["页面补录行"], 1)
        self.assertEqual(result["可导"]["入库"], 11)
        old = FinishedGoodsReceipt.objects.get()
        self.assertEqual(old.location.location_number, "未分库位")
        self.assertIn("原库位", old.remark)
        self.assertEqual(LegacyFinishedOrder.objects.get().order_number, "T90")

    def test_colors_command_checks_both_fingerprints_and_audits_matching(self):
        self.line.color_name_snapshot = "朱红"
        self.line.save(update_fields=["color_name_snapshot"])
        type(self.line).objects.create(
            production_task=self.task, line_number=2, product_name_snapshot="测试椅", color_name_snapshot="草绿",
            quantity=5, unit=self.line.unit, currency=self.line.currency, unit_price=1, total_amount=5, exchange_rate=1,
        )
        self.assertEqual(process_ledger(self.ledger)["在办单"]["T9001"]["挂任务批次"], 0)
        data = '{"T9001":{"红":"朱红"}}'.encode()
        digest = hashlib.sha256(data).hexdigest()

        def run(*args):
            output = StringIO()
            with (patch("apps.inventory.management.commands.import_finished_ledger.read_finished_ledger",
                        return_value=self.ledger), patch.object(Path, "read_bytes", return_value=data)):
                call_command("import_finished_ledger", "ledger.xlsx", "--colors", "colors.json", *args, stdout=output)
            return json.loads(output.getvalue())

        preview = run()
        self.assertEqual(preview["colors_sha256"], digest)
        self.assertEqual(preview["在办单"]["T9001"]["挂任务批次"], 1)
        apply = ["--apply", "--audit-employee-code", self.employee.employee_code]
        for sha, extra in [(self.ledger.sha256, []), (self.ledger.sha256, ["--expected-colors-sha256", "wrong"]),
                           ("wrong", ["--expected-colors-sha256", digest])]:
            with self.assertRaises(CommandError):
                run(*apply, "--expected-sha256", sha, *extra)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        run(*apply, "--expected-sha256", self.ledger.sha256, "--expected-colors-sha256", digest)
        receipt = FinishedGoodsReceipt.objects.get(production_task_product=self.line)
        self.assertEqual(receipt.actual_color, "红")
        audit = AuditLog.objects.get(object_type=AUDIT_TYPE, object_id=self.task.pk).after_data
        self.assertEqual((audit["colors"], audit["colors_sha256"]), ({"红": "朱红"}, digest))
        with self.assertRaisesRegex(ValueError, "颜色对照"):
            process_ledger(self.ledger, audit_actor=self.employee)

    def test_named_history_keeps_task_untouched_and_includes_shipments(self):
        self.task.status = "PAUSED"
        self.task.save(update_fields=["status", "updated_at"])
        before = self.task.updated_at
        ledger = calculate(board(quantity=150, shipments=[(45001, 40), (45003, 110)]))
        options = read_options(as_history="T9001")
        self.assertEqual(process_ledger(ledger)["页面补录行"], 1)
        preview = process_ledger(ledger, options=options)
        self.assertEqual(preview["在办单"]["T9001"]["处理方式"], "按旧货导")
        self.assertEqual(preview["可导"]["出库"], 150)
        process_ledger(ledger, audit_actor=self.employee, options=options)
        receipt = FinishedGoodsReceipt.objects.get()
        self.assertEqual((receipt.source_type, receipt.production_task_product_id), ("OFF_TASK", None))
        self.assertEqual((receipt.task_number_snapshot, receipt.source_document_number), ("HTT9001", "HTT9001"))
        self.assertEqual((receipt.received_quantity, receipt.remaining_quantity, receipt.outbound_lines.count()),
                         (150, 0, 2))
        self.assertFalse(LegacyFinishedOrder.objects.exists())
        self.task.refresh_from_db()
        self.assertEqual((self.task.updated_at, self.task.status), (before, "PAUSED"))
        audit = AuditLog.objects.get(object_type=AUDIT_TYPE, object_id=self.task.pk).after_data
        self.assertTrue(audit["as_history"])
        self.assertEqual(audit["history_task_number"], "HTT9001")
        self.assertTrue(process_ledger(ledger, audit_actor=self.employee, options=options)["already_imported"])
        with self.assertRaisesRegex(ValueError, "按旧货导名单"):
            process_ledger(ledger, audit_actor=self.employee)

    def test_plan_only_order_is_not_listed_or_saved_as_legacy(self):
        ledger = calculate_ledger([(2, board("T90"))], plans=[(4, [None, "T9001", None, 100])])
        preview = process_ledger(ledger)
        self.assertEqual(preview["在办单"], {})
        self.assertEqual(preview["旧单资料"], 1)

    def fill_command(self, ledger, *args, flag="--fill-produced"):
        output = StringIO()
        with patch("apps.inventory.management.commands.import_finished_ledger.read_finished_ledger",
                   return_value=ledger):
            call_command("import_finished_ledger", "ledger.xlsx", flag, *args, stdout=output)
        return json.loads(output.getvalue())

    def test_fill_names_checks_import_and_only_fills_empty_legacy_names_once(self):
        ledger = calculate_ledger(
            [(2, board("T9001")), (3, board("T9101")), (4, board("T9102")), (5, board("T9103"))],
            [(4, [None, "T9001", "任务款", 10]), (5, [None, "T9101", "（测试甲）", 5]),
             (6, [None, "T9104", "测试乙", 10])],
            [(3, ["T9102", "测试丙", 3])], sha256="b" * 64,
        )

        def run(*args):
            return self.fill_command(ledger, *args, flag="--fill-names")

        with self.assertRaisesRegex(CommandError, "审计"):
            run()
        process_ledger(ledger, audit_actor=self.employee)
        rows = LegacyFinishedOrder.objects
        self.assertEqual(dict(rows.values_list("order_number", "product_name")),
                         {"T9101": "测试甲", "T9102": "测试丙", "T9103": "", "T9104": "测试乙"})
        rows.update(product_name="", note="保留备注", closed=True)
        rows.filter(order_number="T9101").update(product_name="人工确认")
        rows.create(order_number="T9001")  # 导入审计指向任务，当时没有导入这条旧单。
        fields = ("pk", "order_quantity", "produced", "ship_date", "closed", "note", "updated_at")
        before = list(rows.order_by("pk").values_list(*fields))
        logs = AuditLog.objects.filter(object_type="LEGACY_FINISHED_ORDER", action="FILL_NAMES")
        for flag in ("--colors", "--as-history", "--expected-colors-sha256", "--report"):
            with self.subTest(flag=flag), self.assertRaisesRegex(CommandError, "不能与"):
                run(flag, "unused")
        with self.assertRaisesRegex(CommandError, "不能与"):
            run("--fill-produced")
        with self.assertRaisesRegex(CommandError, "SHA-256"):
            run("--expected-sha256", "wrong")
        with self.assertRaisesRegex(CommandError, "审计员工"):
            run("--apply", "--expected-sha256", ledger.sha256)
        preview = run()
        self.assertEqual([preview[k] for k in ("mode", "旧单资料", "原表有品名", "原表无品名", "需变更", "已更新")],
                         ["dry-run", 4, 3, 1, 2, 0])
        self.assertEqual(rows.filter(product_name="").count(), 4)
        self.assertFalse(logs.exists())
        args = ["--apply", "--audit-employee-code", self.employee.employee_code, "--expected-sha256"]
        with self.assertRaisesRegex(CommandError, "SHA-256"):
            run(*args, "wrong")
        with patch.object(ledger, "sha256", "c" * 64), self.assertRaisesRegex(CommandError, "指纹"):
            run(*args, ledger.sha256)
        with patch("apps.core.audit.write_audit_log", side_effect=RuntimeError("审计失败")):
            with self.assertRaisesRegex(RuntimeError, "审计失败"):
                run(*args, ledger.sha256)
        self.assertEqual(rows.filter(product_name="").count(), 4)
        self.assertEqual(run(*args, ledger.sha256)["已更新"], 2)
        self.assertEqual(run(*args, ledger.sha256)["已更新"], 0)
        self.assertEqual(list(rows.order_by("pk").values_list(*fields)), before)
        self.assertEqual(dict(rows.values_list("order_number", "product_name")), {
            "T9001": "", "T9101": "人工确认", "T9102": "测试丙", "T9103": "", "T9104": "测试乙",
        })
        self.assertEqual(logs.count(), 2)
        for number, name, sheet, n in [("T9102", "测试丙", MATERIAL, 3), ("T9104", "测试乙", PLAN, 6)]:
            log = logs.get(object_id=rows.get(order_number=number).pk)
            self.assertEqual(log.actor_employee_id, self.employee.pk)
            self.assertEqual(log.before_data, {"product_name": ""})
            self.assertEqual(log.after_data, {"order_number": number, "product_name": name, "sha256": ledger.sha256,
                                              "name_source": {"sheet": sheet, "row": n}})

    def test_fill_names_before_migration_previews_but_refuses_to_write(self):
        ledger = calculate_ledger([(2, board("T9101"))], [(4, [None, "T9101", "测试甲", 10])], sha256="b" * 64)
        process_ledger(ledger, audit_actor=self.employee)
        with patch.object(connection.introspection, "get_table_description", return_value=[SimpleNamespace(name="produced")]):
            preview = self.fill_command(ledger, flag="--fill-names")
            self.assertFalse(preview["已迁移0052"])
            self.assertEqual((preview["需变更"], preview["已更新"]), (1, 0))
            with self.assertRaisesRegex(CommandError, "0052"):
                self.fill_command(ledger, "--apply", "--expected-sha256", ledger.sha256,
                                  "--audit-employee-code", self.employee.employee_code, flag="--fill-names")
        self.assertFalse(AuditLog.objects.filter(action="FILL_NAMES").exists())

    def test_fill_produced_preview_only_updates_imported_flags_and_is_idempotent(self):
        ledger = calculate_ledger(
            [(2, board("T9101", shipments=[(45003, 2)])), (3, board("T9102")), (4, board("T9001"))],
            [(4, plan_row("T9101", "完成")), (5, plan_row("T9102", 0)), (6, plan_row("T9103", 45002))],
            sha256="b" * 64,
        )
        result = process_ledger(ledger, audit_actor=self.employee)
        self.assertEqual(result["已做完旧单"], 2)
        self.assertEqual(dict(LegacyFinishedOrder.objects.values_list("order_number", "produced")),
                         {"T9101": True, "T9102": False, "T9103": True})
        # 模拟旧版导入后刚执行 0051，保留员工后续手工维护的资料。
        LegacyFinishedOrder.objects.update(produced=False, note="张三", closed=True, order_quantity=33)
        LegacyFinishedOrder.objects.create(order_number="T9200")
        fields = ("pk", "order_number", "order_quantity", "note", "ship_date", "closed", "updated_at")
        original = list(LegacyFinishedOrder.objects.order_by("pk").values_list(*fields))
        stock = list(FinishedGoodsReceipt.objects.values_list("pk", "remaining_quantity"))
        outbound = list(FinishedGoodsOutboundLine.objects.values_list("pk", "outbound_quantity"))
        logs = AuditLog.objects.filter(object_type="LEGACY_FINISHED_ORDER", action="FILL_PRODUCED")
        preview = self.fill_command(ledger)
        self.assertEqual([preview[k] for k in ("旧单资料", "已做完旧单", "未做完旧单", "需变更", "已更新")],
                         [3, 2, 1, 2, 0])
        self.assertFalse(LegacyFinishedOrder.objects.filter(produced=True).exists())
        self.assertFalse(logs.exists())
        args = ["--apply", "--expected-sha256", ledger.sha256, "--audit-employee-code", self.employee.employee_code]
        self.assertEqual(self.fill_command(ledger, *args)["已更新"], 2)
        self.assertEqual(self.fill_command(ledger, *args)["已更新"], 0)
        self.assertEqual(dict(LegacyFinishedOrder.objects.values_list("order_number", "produced")),
                         {"T9101": True, "T9102": False, "T9103": True, "T9200": False})
        self.assertEqual(list(LegacyFinishedOrder.objects.order_by("pk").values_list(*fields)), original)
        self.assertEqual(list(FinishedGoodsReceipt.objects.values_list("pk", "remaining_quantity")), stock)
        self.assertEqual(list(FinishedGoodsOutboundLine.objects.values_list("pk", "outbound_quantity")), outbound)
        self.assertEqual(logs.count(), 2)
        for log in logs:
            self.assertEqual(log.actor_employee_id, self.employee.pk)
            self.assertEqual(log.before_data, {"produced": False})
            self.assertEqual(log.after_data["sha256"], ledger.sha256)
            self.assertIs(log.after_data["produced"], True)

    def test_fill_produced_rejects_mixed_options_missing_audit_and_wrong_fingerprint(self):
        for flag in ("--colors", "--as-history", "--expected-colors-sha256", "--report"):
            with self.subTest(flag=flag), self.assertRaisesRegex(CommandError, "不能与"):
                self.fill_command(self.ledger, flag, "unused")
        with self.assertRaisesRegex(CommandError, "审计"):
            self.fill_command(self.ledger)
        process_ledger(self.ledger, audit_actor=self.employee)
        LegacyFinishedOrder.objects.update(produced=False)
        with self.assertRaisesRegex(CommandError, "SHA-256"):
            self.fill_command(self.ledger, "--apply", "--expected-sha256", "wrong",
                              "--audit-employee-code", self.employee.employee_code)
        with self.assertRaisesRegex(CommandError, "审计员工"):
            self.fill_command(self.ledger, "--apply", "--expected-sha256", self.ledger.sha256)
        self.ledger.sha256 = "c" * 64
        with self.assertRaisesRegex(CommandError, "指纹"):
            self.fill_command(self.ledger, "--apply", "--expected-sha256", self.ledger.sha256,
                              "--audit-employee-code", self.employee.employee_code)
        self.assertFalse(LegacyFinishedOrder.objects.filter(produced=True).exists())
        self.assertFalse(AuditLog.objects.filter(action="FILL_PRODUCED").exists())
