from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.api.concurrency import etag_for_instance
from apps.finance.models import FinanceAccount, OpeningBalancePayable, PayableAdjustment, SupplierOffset
from apps.organizations.models import Employee
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier, SupplierType
from apps.reference_data.models import Currency


class ApClosureUnit1Tests(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_superuser("ap_u1_admin", "ap_u1@example.com", "pass123456")
        self.employee = Employee.objects.create(
            user=self.user, employee_code="EMP-APU1", display_name="财务测试员", status="ACTIVE",
        )
        self.client.force_authenticate(self.user)
        self.cny, _ = Currency.objects.get_or_create(code="CNY", defaults={"name": "人民币", "symbol": "¥"})
        self.account = FinanceAccount.objects.create(
            account_type="对公银行", code="ZH-U1-001", category="基本户", name="测试对公户",
            account_number="6222000011112222", currency=self.cny,
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        self.supplier = Supplier.objects.create(
            supplier_number="GYS99001", supplier_name="测试材料商甲", supplier_type=SupplierType.MATERIAL,
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )
        self.factory = OutsourcingFactory.objects.create(
            factory_number="JG-U1-01", name="测试加工厂乙", payment_cycle="MONTHLY",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def _account_etag(self):
        return etag_for_instance(self.account)

    def test_opening_manual_adjustment_auto_offset_and_payment_status_closure(self):
        # 1. 创建供应商期初欠款 1000 元
        opening_resp = self.client.post("/api/v1/finance/opening-payables/", {
            "supplier_id": str(self.supplier.pk),
            "direction": "PAYABLE",
            "cut_off_date": "2026-11-30",
            "amount": "1000.00",
            "source_code": "A001",
            "note": "2026年底切账期初",
        }, format="json")
        self.assertEqual(opening_resp.status_code, 201, opening_resp.data)
        opening_id = opening_resp.data["data"]["id"]
        self.assertEqual(opening_resp.data["data"]["payment_status"], "WAITING_PAYMENT")

        # 2. 财务手录一笔应付 500 元并一步确认 (confirm=True)
        manual_resp = self.client.post("/api/v1/finance/manual-payables/", {
            "request_key": str(uuid4()),
            "supplier_id": str(self.supplier.pk),
            "business_date": "2026-12-15",
            "document_number": "SH-001",
            "confirm": True,
            "lines": [{
                "line_number": 1, "item_name": "钢管", "quantity": "10", "unit": "支",
                "unit_price": "50.00", "amount": "500.00",
            }],
        }, format="json")
        self.assertEqual(manual_resp.status_code, 201, manual_resp.data)
        manual_id = manual_resp.data["data"]["id"]
        self.assertEqual(manual_resp.data["data"]["status"], "CONFIRMED")
        self.assertEqual(manual_resp.data["data"]["payment_status"], "WAITING_PAYMENT")

        # 3. 记一笔负额质量扣款调账 -100 元
        adj_resp = self.client.post("/api/v1/finance/payable-adjustments/", {
            "supplier_id": str(self.supplier.pk),
            "business_date": "2026-12-16",
            "amount": "-100.00",
            "reason_kind": "DEDUCTION",
            "reason": "12月质量扣款",
        }, format="json")
        self.assertEqual(adj_resp.status_code, 201, adj_resp.data)
        self.assertEqual(PayableAdjustment.objects.count(), 1)

        # 4. 往来汇总应包含期初(1000) + 手录(500) + 调账(-100) = 1400
        ledger_resp = self.client.get("/api/v1/finance/supplier-ledger/", {
            "month": "2026-12", "supplier_id": str(self.supplier.pk),
        })
        self.assertEqual(ledger_resp.status_code, 200, ledger_resp.data)
        summary = ledger_resp.data["data"][0]
        self.assertEqual(Decimal(summary["opening_amount"]), Decimal("1000.00"))
        self.assertEqual(Decimal(summary["current_amount"]), Decimal("400.00"))
        self.assertEqual(Decimal(summary["closing_amount"]), Decimal("1400.00"))

        # 5. 付款申请可选到期初(1000)与手录(500)
        elig_resp = self.client.get("/api/v1/finance/supplier-payment-applications/eligible-payables/", {
            "supplier_id": str(self.supplier.pk),
        })
        self.assertEqual(elig_resp.status_code, 200, elig_resp.data)
        elig_ids = {p["id"]: p["payable_kind"] for m in elig_resp.data["data"] for p in m["payables"]}
        self.assertEqual(elig_ids.get(opening_id), "OPENING")
        self.assertEqual(elig_ids.get(manual_id), "MANUAL")

        # 6. 建付款申请：选手录 500 + 期初 600 = 1100
        with patch("apps.finance.supplier_payment_application_serializers.timezone", wraps=timezone) as clock:
            clock.localdate.return_value = date(2026, 12, 31)
            app_resp = self.client.post("/api/v1/finance/supplier-payment-applications/", {
                "supplier_id": str(self.supplier.pk),
                "applied_on": "2026-12-31",
                "payee": "测试材料商甲",
                "lines": [
                    {"payable_id": manual_id, "amount": "500.00"},
                    {"payable_id": opening_id, "amount": "600.00"},
                ],
            }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(app_resp.status_code, 201, app_resp.data)
        app_id = app_resp.data["data"]["id"]

        # 7. 出纳登记实付 1100 并开启 auto_offset=True -> 自动生成抵账并扣减欠款
        etag = self._account_etag()
        with patch("apps.finance.supplier_settlement_serializers.timezone", wraps=timezone) as clock:
            clock.localdate.return_value = date(2026, 12, 31)
            pay_resp = self.client.post("/api/v1/finance/supplier-payments/", {
                "supplier_id": str(self.supplier.pk),
                "application_id": app_id,
                "auto_offset": True,
                "account_id": str(self.account.pk),
                "nature": "GOODS",
                "paid_on": "2026-12-31",
                "payee": "测试材料商甲",
                "amount": "1100.00",
                "voucher": "BANK-U1-001",
            }, format="json", HTTP_IF_MATCH=etag, HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(pay_resp.status_code, 201, pay_resp.data)
        self.assertEqual(SupplierOffset.objects.count(), 1)

        # 8. 验证支付状态：手录 500 -> PAID；期初 1000(已付600) -> PARTIALLY_PAID；往来期末余额 = 1400 - 1100 = 300
        manual_after = self.client.get(f"/api/v1/finance/manual-payables/{manual_id}/")
        self.assertEqual(manual_after.data["data"]["payment_status"], "PAID")
        self.assertEqual(Decimal(manual_after.data["data"]["paid_amount"]), Decimal("500.00"))
        self.assertEqual(Decimal(manual_after.data["data"]["remaining_amount"]), Decimal("0.00"))

        opening_after = self.client.get(f"/api/v1/finance/opening-payables/{opening_id}/")
        self.assertEqual(opening_after.data["data"]["payment_status"], "PARTIALLY_PAID")
        self.assertEqual(Decimal(opening_after.data["data"]["paid_amount"]), Decimal("600.00"))
        self.assertEqual(Decimal(opening_after.data["data"]["remaining_amount"]), Decimal("400.00"))

        ledger_after = self.client.get("/api/v1/finance/supplier-ledger/", {
            "month": "2026-12", "supplier_id": str(self.supplier.pk),
        })
        self.assertEqual(Decimal(ledger_after.data["data"][0]["offset_amount"]), Decimal("1100.00"))
        self.assertEqual(Decimal(ledger_after.data["data"][0]["closing_amount"]), Decimal("300.00"))

    def test_factory_opening_prepayment_and_manual_payable_flow(self):
        # 加工厂期初预付 480 元 -> 计入未抵预付款
        pre_resp = self.client.post("/api/v1/finance/opening-payables/", {
            "factory_id": str(self.factory.pk),
            "direction": "PREPAYMENT",
            "cut_off_date": "2026-12-31",
            "amount": "480.00",
            "source_code": "A042",
        }, format="json")
        self.assertEqual(pre_resp.status_code, 201, pre_resp.data)
        self.assertEqual(OpeningBalancePayable.objects.count(), 1)

        ledger = self.client.get("/api/v1/finance/supplier-ledger/", {
            "month": "2026-12", "factory_id": str(self.factory.pk),
        })
        self.assertEqual(ledger.status_code, 200, ledger.data)
        self.assertEqual(Decimal(ledger.data["data"][0]["unused_prepayment"]), Decimal("480.00"))
