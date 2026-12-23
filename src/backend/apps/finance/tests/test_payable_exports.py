"""付款申请单、往来对账单导出 Excel。"""
import io
from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.finance.payable_workbooks import rmb_upper
from apps.finance.models import FinanceAccount
from . import test_supplier_ledger as ledger_fixtures
from . import test_supplier_payment_applications as application_fixtures
from .test_supplier_ledger import SupplierLedgerFixture

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class RmbUpperTests(SimpleTestCase):
    def test_amounts_follow_the_cheque_writing_rules(self):
        for amount, text in (
            ("0.05", "伍分"), ("0.50", "伍角整"), ("1.00", "壹元整"), ("10.00", "壹拾元整"),
            ("100.05", "壹佰元零伍分"), ("107.18", "壹佰零柒元壹角捌分"), ("23998.20", "贰万叁仟玖佰玖拾捌元贰角整"),
            ("10010.00", "壹万零壹拾元整"), ("100500.00", "壹拾万零伍佰元整"), ("1000000.00", "壹佰万元整"),
            ("100000001.00", "壹亿零壹元整"), ("120030004000.00", "壹仟贰佰亿叁仟万肆仟元整"),
        ):
            with self.subTest(amount=amount):
                self.assertEqual(rmb_upper(Decimal(amount)), text)


class ExportFixture:
    def open_sheet(self, url, **query):
        response = self.client.get(url, query)
        self.assertEqual(response.status_code, 200, getattr(response, "data", ""))
        self.assertEqual(response["Content-Type"], XLSX)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn("filename*=UTF-8''", response["Content-Disposition"])
        return load_workbook(io.BytesIO(response.content)).active

    @staticmethod
    def beside(sheet, label):
        """标签右边第一个有值的单元格。"""
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value == label:
                    return next(c.value for c in row[cell.column:] if c.value is not None)
        raise AssertionError(f"没有找到“{label}”")

    @staticmethod
    def table(sheet, first_header):
        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        start = next(i for i, row in enumerate(rows) if row[0] == first_header)
        end = next(i for i, row in enumerate(rows) if i > start and row[0] == "合计")
        headers = rows[start]
        return [dict(zip(headers, row)) for row in rows[start + 1:end]], dict(zip(headers, rows[end]))


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class PaymentApplicationExportTests(ExportFixture, SupplierLedgerFixture, APITestCase):
    applications = "/api/v1/finance/supplier-payment-applications/"
    payments = "/api/v1/finance/supplier-payments/"
    apply = application_fixtures.SupplierPaymentApplicationTests.apply
    register = application_fixtures.SupplierPaymentApplicationTests.register
    confirmed = application_fixtures.SupplierPaymentApplicationTests.confirmed

    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierpayment", "add_supplierpaymentapplication", "withdraw_supplierpaymentapplication",
                   "view_purchasepayable", "change_purchasepayable", "confirm_purchasepayable", "add_supplierpayment")
        self.account = FinanceAccount.objects.create(
            account_type="银行", code="EXPORT-TEST", category="基本户", name="测试付款账户", account_number="000010",
            currency=self.currency, created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def make_application(self):
        first, second = self.confirmed(1), self.confirmed(2, day=date(2026, 11, 1))
        created = self.apply([(first, "800.00"), (second, "107.18")])
        self.assertEqual(created.status_code, 201, created.data)
        return first, second, created

    def test_application_sheet_has_party_amounts_and_every_line(self):
        first, second, created = self.make_application()
        document = created.data["data"]
        sheet = self.open_sheet(f"{self.applications}{document['id']}/export/")

        self.assertEqual(sheet["A1"].value, "付款申请单")
        for label, value in (
            ("申请单号", document["number"]), ("申请日期", "2026-11-06"), ("供应商", "原供应商名"),
            ("收款抬头", "原供应商收款抬头"), ("经办人", self.employee.display_name), ("付款说明", "材料货款"),
            ("申请金额", 907.18), ("大写金额", "玖佰零柒元壹角捌分"), ("已付金额", 0), ("申请剩余金额", 907.18),
        ):
            with self.subTest(label=label):
                self.assertEqual(self.beside(sheet, label), value)
        rows, total = self.table(sheet, "序号")
        self.assertEqual([(row["采购应付单号"], row["货款月份"], row["本次申请金额"]) for row in rows],
                         [(first.number, "2026-10", 800), (second.number, "2026-11", 107.18)])
        self.assertEqual(total["本次申请金额"], 907.18)

    def test_paid_amount_is_shown_so_the_sheet_is_not_paid_twice(self):
        _, _, created = self.make_application()
        document = created.data["data"]
        paid = self.register("300.00", application=document["id"])
        self.assertEqual(paid.status_code, 201, paid.data)
        sheet = self.open_sheet(f"{self.applications}{document['id']}/export/")
        self.assertEqual((self.beside(sheet, "已付金额"), self.beside(sheet, "申请剩余金额")), (300, 607.18))

    def test_withdrawn_application_is_marked_on_the_sheet(self):
        _, _, created = self.make_application()
        url = f"{self.applications}{created.data['data']['id']}/"
        current = self.client.get(url)
        withdrawn = self.client.post(url + "withdraw/", {"reason": "暂缓付款"}, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        sheet = self.open_sheet(url + "export/")
        self.assertEqual(sheet["A1"].value, "付款申请单（已撤回）")
        self.assertEqual(self.beside(sheet, "撤回原因"), "暂缓付款")
        self.assertEqual(self.beside(sheet, "申请剩余金额"), 0)

    def test_text_that_looks_like_a_formula_stays_text(self):
        payable = self.confirmed(1)
        created = self.client.post(self.applications, {
            "supplier_id": str(self.supplier.pk), "applied_on": "2026-11-06", "payee": "=1+1", "note": "@SUM(A1)",
            "lines": [{"payable_id": str(payable.pk), "amount": "1.00"}],
        }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(created.status_code, 201, created.data)
        sheet = self.open_sheet(f"{self.applications}{created.data['data']['id']}/export/")
        cells = {cell.value: cell.data_type for row in sheet.iter_rows() for cell in row if cell.value}
        self.assertEqual((cells["=1+1"], cells["@SUM(A1)"]), ("s", "s"))

    def test_only_people_who_can_view_payments_can_export(self):
        _, _, created = self.make_application()
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.get(f"{self.applications}{created.data['data']['id']}/export/").status_code, 403)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(f"{self.applications}{uuid4()}/export/").status_code, 404)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class LedgerExportTests(ExportFixture, SupplierLedgerFixture, APITestCase):
    export = SupplierLedgerFixture.root + "entries/export/"
    make_manual_line = ledger_fixtures.SupplierLedgerTests.make_manual_line

    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierledger")

    def test_statement_matches_the_page_and_is_not_cut_by_paging(self):
        self.make_manual_line(date(2026, 11, 30), Decimal("70.00"))
        for index in range(120):
            self.make_manual_line(date(2026, 12, 1), Decimal("1.01"))
        self.receive(1, day=date(2026, 12, 2), count=1)
        query = {"month": "2026-12", "supplier_id": self.supplier.pk}
        summary = self.get_data(**query)["data"][0]
        page = self.get_data("entries/", **query, page_size=100)
        sheet = self.open_sheet(self.export, **query)

        self.assertEqual(sheet["A1"].value, "往来对账单")
        self.assertEqual((self.beside(sheet, "往来单位"), self.beside(sheet, "对账月份")), ("原供应商名（GYS98001）", "2026年12月"))
        for label, field in (("期初未付", "opening_amount"), ("本月应付", "current_amount"), ("本月实付", "paid_amount"),
                             ("本月抵账", "offset_amount"), ("期末未付", "closing_amount"), ("未抵预付款", "unused_prepayment"),
                             ("本月开票", "invoiced_amount"), ("截止目前欠票", "pending_invoice_amount")):
            with self.subTest(label=label):
                self.assertEqual(self.beside(sheet, label), float(summary[field]))
        rows, total = self.table(sheet, "业务日期")
        self.assertEqual((len(rows), page["meta"]["total"]), (121, 121))
        self.assertEqual([row["业务单号"] for row in rows[:100]], [row["number"] for row in page["data"]])
        self.assertEqual(total["本笔应付"], 121.2)
        waiting = next(row for row in rows if row["类型"] == "采购应付")
        self.assertEqual((waiting["本笔应付"], waiting["材料名称"], waiting["规格"], waiting["结算数量"]),
                         (None, "钢管 1", "φ25 × 1.2 mm", 125))

    def test_factory_statement_uses_factory_columns(self):
        factory = application_fixtures.OutsourcingFactory.objects.create(
            factory_number="FACEXP", name="导出测试加工厂", payment_cycle="MONTHLY",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        self.make_manual_line(date(2026, 12, 1), Decimal("88.00"), factory=factory)
        sheet = self.open_sheet(self.export, month="2026-12", factory_id=factory.pk)
        rows, total = self.table(sheet, "业务日期")
        self.assertEqual((rows[0]["项目／部件"], total["本笔应付"]), ("加工件", 88))
        self.assertIn("外发单号", rows[0])
        self.assertNotIn("入库单号", rows[0])

    def test_month_without_entries_still_shows_the_balance(self):
        self.make_manual_line(date(2026, 11, 30), Decimal("70.00"))
        sheet = self.open_sheet(self.export, month="2026-12", supplier_id=self.supplier.pk)
        rows, total = self.table(sheet, "业务日期")
        self.assertEqual((rows, total["本笔应付"]), ([], 0))
        self.assertEqual((self.beside(sheet, "期初未付"), self.beside(sheet, "期末未付")), (70, 70))

    def test_export_checks_party_month_and_permission(self):
        self.assertEqual(self.client.get(self.export, {"month": "2026-12"}).status_code, 400)
        self.assertEqual(self.client.get(self.export, {"month": "2026-12", "supplier_id": uuid4()}).status_code, 404)
        self.make_manual_line(date(2026, 12, 1), Decimal("70.00"))
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.get(self.export, {"month": "2026-12", "supplier_id": self.supplier.pk}).status_code, 403)
