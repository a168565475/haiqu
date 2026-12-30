import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models.signals import post_save
from django.test import TestCase
from openpyxl import Workbook, load_workbook

from apps.audit.models import AuditLog
from apps.inventory.consumable_selectors import consumable_stock
from apps.inventory.models import Consumable, ConsumableMovement

from .test_consumables import create_warehouse_employee


class ConsumableHistoryImportTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.file = Path(self.directory.name) / "factory-ledger.xlsx"
        self.employee = create_warehouse_employee("qa_consumable_history", "当前仓管", "test-history-only")
        self.employee.user.is_superuser = True
        self.employee.user.save(update_fields=["is_superuser"])

    def workbook(self, *, issued=20):
        book = Workbook()
        self.addCleanup(book.close)
        inbound = book.active
        inbound.title = "耗材工具入库"
        inbound.append(["返回目录\n货物名称", "规格型号", "颜色", "PO号", "供应商", "单位", "数量", "单价", "入库日期", "入库人", "备注"])
        inbound.append(["手套", "M 码", "", "", "甲", "双", 60, None, date(2025, 4, 11), "历史经办人", "旧台账"])
        inbound.append(["手套", "M 码", "", "", "乙", "双", 40, 1.27, date(2025, 4, 13), "当前仓管", None])
        outbound = book.create_sheet("耗材工具出库")
        outbound.append(["返回目录", "货物名称", "规格型号", "颜色", "PO号", "供应商", "单位", "出库数量", "出库日期", "领用人", "出库人"])
        outbound.append(["", "手套", "M 码", "白", None, None, None, issued, date(2025, 4, 15), "小王", "历史经办人"])
        book.save(self.file)
        return book

    def run_import(self, *options):
        output = StringIO()
        args = options if "--counts" in options else (str(self.file), *options)
        call_command("import_consumable_ledger", *args, stdout=output)
        return json.loads(output.getvalue())

    def apply_options(self, preview):
        args = ["--apply", "--audit-employee-code", self.employee.employee_code]
        for digest in preview["source_sha256"]:
            args.extend(["--expected-sha256", digest])
        return args

    def manual_receipt(self, item, quantity):
        return item.movements.create(
            client_request_id=uuid4(), direction="IN", quantity=quantity, supplier_name="甲",
            actor_employee=self.employee, actor_name=self.employee.display_name,
        )

    def test_preserves_raw_history_and_replays_once(self):
        self.workbook()
        preview = self.run_import()
        self.assertEqual((preview["inbound_to_add"], preview["outbound_to_add"]), (2, 1))
        self.assertFalse(Consumable.objects.exists())
        options = self.apply_options(preview)
        self.run_import(*options)
        self.assertEqual(self.run_import(*options)["already_imported"], 3)
        stock = consumable_stock().get()
        self.assertEqual((stock.total_in, stock.total_out, stock.available_quantity), (100, 20, 80))
        incoming = stock.movements.get(direction="IN", unit_price__isnull=True)
        self.assertIsNone(incoming.actor_employee_id)
        self.assertEqual((incoming.actor_name, incoming.supplier_name, incoming.source_date),
                         ("历史经办人", "甲", date(2025, 4, 11)))
        self.assertEqual(stock.movements.get(recipient_name="小王").actor_name, "历史经办人")
        audits = AuditLog.objects.filter(action="IMPORT_HISTORY", actor_employee=self.employee)
        self.assertEqual(audits.count(), 3)
        self.assertEqual(audits.get(object_id=incoming.pk).after_data["raw_row"][-1], "旧台账")

    def test_corrections_are_checked_against_original_cells_and_audited(self):
        book = self.workbook()
        inbound, outbound = book.worksheets
        inbound["I2"] = 45000
        inbound["H2"] = "待核价"
        outbound["F2"], outbound["H2"], outbound["I2"], outbound["L2"] = "乙", "三小包", "5月6日", "额外备注"
        book.save(self.file)
        fixes = self.file.with_name("fixes.json")
        corrections = [
            {"row": "IN:2", "field": "unit_price", "from": "待核价", "to": None},
            {"row": "OUT:2", "field": "quantity", "from": "三小包", "to": 3},
            {"row": "OUT:2", "field": "source_date", "from": "5月6日", "to": "2025-05-06"},
        ]
        fixes.write_text(json.dumps(corrections), encoding="utf-8")
        args = ["--fixes", str(fixes)]
        preview = self.run_import(*args)
        self.assertEqual(len(preview["source_sha256"]), 2)
        with self.assertRaises(CommandError):
            self.run_import(*args, *self.apply_options(preview)[:-2])
        self.run_import(*args, *self.apply_options(preview))
        received = ConsumableMovement.objects.get(direction="IN", quantity=60)
        self.assertEqual((received.source_date, received.unit_price), (date(2023, 3, 15), None))
        issued = ConsumableMovement.objects.get(direction="OUT")
        self.assertEqual((issued.source_date, issued.quantity, issued.supplier_name), (date(2025, 5, 6), 3, ""))
        self.assertEqual(issued.source_reference, "工厂耗材台账/耗材工具出库/000002")
        raw = AuditLog.objects.get(action="IMPORT_HISTORY", object_id=issued.pk).after_data["raw_row"]
        self.assertEqual((raw[5], raw[7], raw[8], raw[11]), ("乙", "三小包", "5月6日", "额外备注"))
        outbound["H2"] = "四小包"
        book.save(self.file)
        with self.assertRaises(CommandError):
            self.run_import(*args)

    def test_infers_only_unambiguous_specs_and_splits_non_piece_units(self):
        book = self.workbook()
        inbound, outbound = book.worksheets
        for name, spec in [("A", "S"), ("B", "M"), ("B", ""), ("C", "L"), ("C", "S")]:
            inbound.append([name, spec, "", "T9001", "甲", "个", 5, None, "2025/04/01", "张三"])
        for name, unit in [("A", "只"), ("A", "箱"), ("B", "只"), ("B", "箱"), ("C", "个")]:
            outbound.append(["", name, "", "", "", "", unit, 2, "2025/04/02", "张三", "李四"])
        book.save(self.file)
        preview = self.run_import()
        self.assertEqual((preview["specifications_filled"], preview["split_count"]), (2, 2))
        self.run_import(*self.apply_options(preview))
        balances = {(item.name, item.specification): (item.unit, item.available_quantity) for item in consumable_stock()}
        self.assertEqual(balances["A", "S"], ("个", 3))
        self.assertEqual(balances["A", "S（按箱记）"], ("箱", 0))
        self.assertEqual(balances["B", ""], ("个", 3))
        self.assertEqual(balances["B", "按箱记"], ("箱", 0))
        self.assertEqual(balances["C", ""], ("个", 0))

    def test_negative_balance_gets_only_one_opening_receipt(self):
        book = self.workbook(issued=101.25)
        book.worksheets[1]["I2"] = date(2025, 4, 9)
        book.save(self.file)
        preview = self.run_import()
        self.assertEqual((preview["opening_count"], Decimal(preview["opening_quantity"])), (1, Decimal("1.25")))
        args = self.apply_options(preview)
        self.run_import(*args)
        replay = self.run_import(*args)
        self.assertEqual((replay["inbound_to_add"], replay["outbound_to_add"], replay["already_imported"]), (0, 0, 4))
        opening = ConsumableMovement.objects.get(actor_name="期初补数")
        self.assertEqual((opening.direction, opening.source_date, opening.quantity), ("IN", date(2025, 4, 9), Decimal("1.25")))
        self.assertEqual((opening.supplier_name, opening.unit_price), ("", None))
        self.assertRegex(opening.source_reference, r"^工厂耗材台账/期初补数/\d+$")
        self.assertEqual(consumable_stock().get().available_quantity, 0)

    def test_exact_decimal_cancellation_needs_no_opening(self):
        book = self.workbook(issued=3)
        inbound, outbound = book.worksheets
        inbound["G2"], inbound["G3"] = 3, 1.1
        outbound.append(["", "手套", "M 码", "", "", "", "双", 1.1, "2025-04-16", "张三", "李四"])
        book.save(self.file)
        self.assertEqual(self.run_import()["opening_count"], 0)

    def test_bad_quantity_on_row_50_blocks_whole_import(self):
        book = self.workbook()
        for number in range(4, 51):
            quantity = 1 if number < 50 else "未清点"
            book.active.append(["手套", "M 码", "", "", "乙", "双", quantity, None, "2025-04-20", "张三"])
        book.save(self.file)
        digest = hashlib.sha256(self.file.read_bytes()).hexdigest()
        with self.assertRaisesMessage(CommandError, "IN:50"):
            self.run_import("--apply", "--expected-sha256", digest, "--audit-employee-code", self.employee.employee_code)
        self.assertFalse(Consumable.objects.exists())
        self.assertFalse(ConsumableMovement.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="IMPORT_HISTORY").exists())

    def test_write_failure_rolls_back_prior_movements_and_audits(self):
        self.workbook()
        args = self.apply_options(self.run_import())

        def fail_on_issue(sender, instance, **kwargs):
            if instance.direction == "OUT":
                raise RuntimeError("模拟出库写入失败")

        post_save.connect(fail_on_issue, sender=ConsumableMovement)
        try:
            with self.assertRaisesMessage(RuntimeError, "模拟出库写入失败"):
                self.run_import(*args)
        finally:
            post_save.disconnect(fail_on_issue, sender=ConsumableMovement)
        self.assertFalse(Consumable.objects.exists())
        self.assertFalse(ConsumableMovement.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="IMPORT_HISTORY").exists())

    def test_duplicate_warning_includes_other_names_but_skips_only_by_request(self):
        self.workbook()
        other = Consumable.objects.create(name="其他品名", specification="", unit="双")
        # 上海日期分别是 4 月 14、15 日，与第一行相差 3、4 天。
        for day in (13, 14):
            receipt = self.manual_receipt(other, 60)
            ConsumableMovement.objects.filter(pk=receipt.pk).update(created_at=datetime(2025, 4, day, 18, tzinfo=timezone.utc))
        other.movements.create(
            client_request_id=uuid4(), direction="OUT", quantity=60, recipient_name="张三",
            actor_employee=self.employee, actor_name=self.employee.display_name, source_date=date(2025, 4, 11),
        )
        preview = self.run_import()
        self.assertEqual([entry["row"] for entry in preview["possible_duplicates"]], ["IN:2"])
        self.assertEqual((preview["skipped_rows"], preview["inbound_to_add"]), ([], 2))
        with self.assertRaises(CommandError):
            self.run_import("--skip-rows", "IN:99")
        result = self.run_import("--skip-rows", "IN:2", *self.apply_options(preview))
        self.assertEqual((result["skipped_rows"], result["inbound_to_add"]), (["IN:2"], 1))
        self.assertEqual(consumable_stock().get(name="手套").available_quantity, 20)

    def test_count_sheet_adjusts_both_directions_and_leaves_blanks_and_later_receipts_alone(self):
        book = self.workbook(issued=101)
        for name in ("B", "A", "C"):
            book.active.append([name, "S", "", "", "甲", "个", 5, None, "2025-04-01", "张三"])
        book.save(self.file)
        path = self.file.with_name("counts.xlsx")
        preview = self.run_import("--count-sheet", str(path))
        self.assertFalse(Consumable.objects.exists())
        counts = load_workbook(path)
        self.addCleanup(counts.close)
        sheet = counts.active
        self.assertEqual([row[0] for row in list(sheet.values)[1:]], ["手套", "A", "B", "C"])
        self.assertEqual(tuple(sheet.values)[1], ("手套", "M 码", "双", 0, "是", None))
        self.run_import(*self.apply_options(preview))
        sheet["F2"], sheet["F3"], sheet["F5"] = 3, 0, 5
        counts.save(path)
        args = ["--counts", str(path)]
        check = self.run_import(*args)
        self.assertEqual((check["inbound_to_add"], check["outbound_to_add"]), (1, 1))
        self.assertFalse(ConsumableMovement.objects.filter(actor_name="盘点").exists())
        args.extend(self.apply_options(check))
        self.run_import(*args)
        adjusted = ConsumableMovement.objects.filter(actor_name="盘点", source_reference__contains="盘点")
        self.assertCountEqual(adjusted.values_list("direction", "quantity"), [("IN", 3), ("OUT", 5)])
        self.assertEqual(dict(consumable_stock().values_list("name", "available_quantity")), {"手套": 3, "A": 0, "B": 5, "C": 5})
        for item in Consumable.objects.filter(name__in=["A", "C"]):
            self.manual_receipt(item, 1)
        replay = self.run_import(*args)
        self.assertEqual((replay["inbound_to_add"], replay["outbound_to_add"]), (0, 0))
        self.assertEqual(dict(consumable_stock().values_list("name", "available_quantity")), {"手套": 3, "A": 1, "B": 5, "C": 6})

    def test_apply_requires_matching_digest_and_audit_employee(self):
        self.workbook()
        digest, = self.run_import()["source_sha256"]
        with self.assertRaises(CommandError):
            self.run_import("--apply", "--expected-sha256", digest)
        with self.assertRaises(CommandError):
            self.run_import("--apply", "--expected-sha256", "0" * 64, "--audit-employee-code", self.employee.employee_code)
        self.assertFalse(ConsumableMovement.objects.exists())
