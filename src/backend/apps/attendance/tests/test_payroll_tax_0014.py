"""通过工厂工资 API 核对发薪年度、实发金额和人工税额的持久化结果。"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.attendance.models import PayrollBatch, PayrollItem
from apps.attendance.payroll_selectors import default_pay_date
from apps.organizations.models import Employee
from apps.wecom.models import WeComConfig


class PayrollTaxTests(TestCase):
    client_class = APIClient
    corp_id = "payroll-tax-test"

    @classmethod
    def setUpTestData(cls):
        WeComConfig.objects.update_or_create(singleton=1, defaults={"corp_id": cls.corp_id})
        cls.user = get_user_model().objects.create_superuser("payroll-test", "payroll@example.test")
        Employee.objects.create(user=cls.user, employee_code="PAY_ADMIN", display_name="工资管理员")
        cls.employee = Employee.objects.create(
            employee_code="PAY_TEST", display_name="测试员工", hired_at=date(2025, 6, 1),
        )

    def setUp(self):
        self.client.force_authenticate(user=self.user)

    def _item(self, month, *, pay_date=None, status=PayrollBatch.Status.DRAFT, gross=10000, tax=0):
        batch = PayrollBatch.objects.create(
            corp_id=self.corp_id, month=month, pay_date=pay_date or default_pay_date(month), status=status,
        )
        return PayrollItem.objects.create(
            batch=batch, employee=self.employee, employee_name=self.employee.display_name,
            user_id="payroll-test-employee", base_salary=Decimal(gross), gross_salary=Decimal(gross),
            income_tax_amount=Decimal(tax), net_salary=Decimal(gross - tax),
        )

    def _edit(self, item, **changes):
        response = self.client.put(
            f"/api/v1/attendance/payroll/items/{item.pk}/", changes, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        item.refresh_from_db()

    def _status(self, item, status, **changes):
        response = self.client.post(
            "/api/v1/attendance/payroll/status/",
            {"month": item.batch.month, "status": status, **changes}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        item.refresh_from_db()
        self.assertEqual(item.batch.status, status)

    def test_december_salary_starts_new_tax_year_and_only_paid_items_accumulate(self):
        self._item("2025-11", status=PayrollBatch.Status.PAID, gross=90000, tax=5000)
        december = self._item("2025-12", gross=40000)
        self.assertEqual(december.batch.pay_date, date(2026, 1, 25))
        self._status(december, PayrollBatch.Status.PAID)
        self.assertEqual(december.income_tax_amount, Decimal("1050.00"))

        # 两条延迟发放的旧工资虽有本年发薪日，仍未发放。未来发薪日也不能计入。
        self._item("2025-08", pay_date=date(2026, 2, 1), gross=90000)
        self._item("2025-09", pay_date=date(2026, 2, 2), status=PayrollBatch.Status.CONFIRMED, gross=90000)
        self._item("2025-10", pay_date=date(2026, 3, 1), status=PayrollBatch.Status.PAID, gross=90000)
        january = self._item("2026-01")
        self._edit(january, base_salary=10000)
        detail = january.attendance_deduction_detail["tax_detail"]
        self.assertEqual(detail["cum_gross"], 50000)
        self.assertEqual(detail["cum_standard_deduction"], 10000)
        # 累计应税 40000 跨档，累计税额 1480，减去一月实扣 1050。
        self.assertEqual(january.income_tax_amount, Decimal("430.00"))
        self.assertEqual(january.net_salary, Decimal("9570.00"))

    def test_confirm_and_pay_recalculate_without_doubling_same_month_allowance(self):
        self._item("2025-12", status=PayrollBatch.Status.PAID, tax=150)
        current = self._item("2026-01")
        self._status(current, PayrollBatch.Status.CONFIRMED)
        self.assertEqual(current.income_tax_amount, Decimal("150.00"))
        self._status(current, PayrollBatch.Status.PAID, pay_date="2026-01-31")
        self.assertEqual(current.batch.pay_date, date(2026, 1, 31))
        self.assertEqual(current.attendance_deduction_detail["tax_detail"]["cum_standard_deduction"], 5000)
        self.assertEqual(current.income_tax_amount, Decimal("300.00"))
        self.assertEqual(current.net_salary, Decimal("9700.00"))

    def test_manual_tax_survives_salary_changes_until_explicit_reset(self):
        item = self._item("2025-12")
        self._edit(item, income_tax_amount="53.25")
        self._edit(item, base_salary=12000, income_tax_amount="53.25")
        self.assertTrue(item.manual_income_tax)
        self.assertEqual(item.income_tax_amount, Decimal("53.25"))
        self.assertEqual(item.net_salary, Decimal("11946.75"))
        # 页面点重算时会同时回传表格中的旧手工税额。
        self._edit(item, reset_income_tax=True, income_tax_amount="53.25")
        self.assertFalse(item.manual_income_tax)
        self.assertEqual(item.income_tax_amount, Decimal("210.00"))
        self.assertEqual(item.net_salary, Decimal("11790.00"))

    def test_workbench_fine_changes_recalculate_and_persist_draft_gross_tax_and_net(self):
        item = self._item("2025-12", tax=150)
        day = {"user_id": item.user_id, "work_date": "2025-12-12"}
        for change, fine, gross, tax, net in (
            ({"fine_amount": 200}, 200, 9800, 144, 9656),
            ({"fine_amount": 400}, 400, 9600, 138, 9462),
            ({"clear": True}, 0, 10000, 150, 9850),
        ):
            with self.subTest(change=change):
                response = self.client.put(
                    "/api/v1/attendance/matrix/override/", {**day, **change}, format="json",
                )
                self.assertEqual(response.status_code, 200, response.data)
                item.refresh_from_db()
                self.assertEqual(item.fine_amount, Decimal(fine))
                self.assertEqual(item.attendance_deduction_detail["daily_fine_total"], fine)
                self.assertEqual(item.gross_salary, Decimal(gross))
                self.assertEqual(item.income_tax_amount, Decimal(tax))
                self.assertEqual(item.net_salary, Decimal(net))

    def test_personal_insurance_and_special_deductions_reduce_tax_not_company_cost_or_advance(self):
        item = self._item("2025-12")
        self._edit(item, special_additional_deduction=1000, post_tax_deduction=250)
        self.assertEqual(item.income_tax_amount, Decimal("120.00"))
        response = self.client.put(
            "/api/v1/attendance/social-security/",
            {
                "scheme": {
                    "pension_personal": 350, "unemployment_personal": 50, "medical_personal": 100,
                    "pension_company": 1000, "unemployment_company": 75,
                    "injury_company": 25, "medical_company": 200,
                },
                "employee_tiers": [{"employee_id": str(self.employee.pk), "tier": "FULL"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        item.refresh_from_db()
        self.assertEqual(item.gross_salary, Decimal("10000.00"))
        self.assertEqual(item.social_security_amount, Decimal("500.00"))
        self.assertEqual(item.social_security_company, Decimal("1300.00"))
        self.assertEqual(item.attendance_deduction_detail["tax_detail"]["cum_taxable_income"], 3500)
        self.assertEqual(item.income_tax_amount, Decimal("105.00"))
        self.assertEqual(item.net_salary, Decimal("9145.00"))
