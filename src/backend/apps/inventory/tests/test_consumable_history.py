from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import Workbook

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
        inbound = book.active
        inbound.title = "耗材工具入库"
        inbound.append(["返回目录\n货物名称", "规格型号", "颜色", "PO号", "供应商", "单位", "数量", "单价", "入库日期", "入库人", "备注"])
        inbound.append(["手套", "M 码", "", "", "甲", "双", 60, None, date(2025, 4, 11), "历史经办人", "旧台账"])
        inbound.append(["手套", "M 码", "", "", "乙", "双", 40, 1.27, date(2025, 4, 13), "当前仓管", None])
        outbound = book.create_sheet("耗材工具出库")
        outbound.append(["返回目录", "货物名称", "规格型号", "颜色", "PO号", "供应商", "单位", "出库数量", "出库日期", "领用人", "出库人"])
        outbound.append(["", "手套", "M 码", "白", None, None, None, issued, date(2025, 4, 15), "小王", "历史经办人"])
        book.save(self.file)
        book.close()

    def run_import(self, *options):
        import json
        output = StringIO()
        call_command("import_consumable_ledger", str(self.file), *options, stdout=output)
        return json.loads(output.getvalue())

    def test_preserves_raw_history_and_replays_once(self):
        self.workbook()
        preview = self.run_import()
        self.assertEqual((preview["inbound_to_add"], preview["outbound_to_add"]), (2, 1))
        self.assertFalse(Consumable.objects.exists())
        options = ["--apply", "--expected-sha256", preview["source_sha256"][0], "--audit-employee-code", self.employee.employee_code]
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

    def test_rejects_a_batch_that_would_go_below_zero(self):
        self.workbook(issued=101)
        with self.assertRaisesMessage(CommandError, "不足以覆盖出库"):
            self.run_import()
        self.assertFalse(ConsumableMovement.objects.exists())
