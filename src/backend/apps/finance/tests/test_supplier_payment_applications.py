from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.core.api.concurrency import etag_for_instance
from apps.finance.models import FinanceAccount
from apps.finance.outsource_payable_models import OutsourcePayable
from apps.finance.outsource_payable_services import confirm_payable, sync_source, update_pricing
from apps.finance.supplier_payment_application_holds import unmatched_paid_amount
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.outsourcing.models import OutsourcingFactory
from . import test_supplier_ledger as ledger_fixtures
from . import test_supplier_settlements as settlement_fixtures
from .test_supplier_ledger import SupplierLedgerFixture


class FactoryPaidHoldTests(SimpleTestCase):
    def test_two_applications_sharing_an_original_use_remaining_alternative_before_reserving_other_debts(self):
        payments = {"申请一": Decimal("70"), "申请二": Decimal("50")}
        lines = [("申请一", "应付一", 50), ("申请一", "应付二", 70), ("申请二", "应付一", 50)]
        self.assertEqual(unmatched_paid_amount(payments, {"应付一": 50, "应付二": 70}, lines), 0)
        self.assertEqual(unmatched_paid_amount(payments, {"应付一": 50, "应付二": Decimal("35.49")}, lines), Decimal("34.51"))


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ALLOWED_HOSTS=["testserver"])
class SupplierPaymentApplicationTests(SupplierLedgerFixture, APITestCase):
    applications = "/api/v1/finance/supplier-payment-applications/"
    payments = "/api/v1/finance/supplier-payments/"
    confirmed = settlement_fixtures.SupplierSettlementTests.confirmed
    offset = settlement_fixtures.SupplierSettlementTests.offset
    correction = settlement_fixtures.SupplierSettlementTests.correction

    def setUp(self):
        super().setUp()
        self.grant("finance", "view_supplierpayment", "add_supplierpaymentapplication", "withdraw_supplierpaymentapplication",
                   "view_purchasepayable", "change_purchasepayable", "confirm_purchasepayable", "add_supplierpayment")
        self.account = FinanceAccount.objects.create(
            account_type="银行", code="APPLY-TEST", category="基本户", name="测试付款账户", account_number="000010",
            currency=self.currency, created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def apply(self, lines, *, key=None):
        return self.client.post(self.applications, {
            "supplier_id": str(self.supplier.pk), "applied_on": "2026-11-06",
            "payee": "原供应商收款抬头", "note": "材料货款",
            "lines": [{"payable_id": str(payable.pk), "amount": amount} for payable, amount in lines],
        }, format="json", HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))

    def register(self, amount, *, application=None, day="2026-12-03", key=None, replaces=None, factory=None, nature="GOODS"):
        options = self.client.get(self.payments + "payment-options/").data["data"]
        account = next(row for row in options["accounts"] if row["id"] == str(self.account.pk))
        data = {
            "supplier_id": str(self.supplier.pk), "account_id": account["id"], "nature": nature,
            "paid_on": day, "payee": "原供应商收款抬头", "amount": amount, "voucher": "TEST-RECEIPT",
        }
        if factory:
            del data["supplier_id"]
            data["factory_id"] = str(factory.pk)
        if application:
            data["application_id"] = application
        if replaces:
            data["replaces_id"] = replaces
        with patch("apps.finance.supplier_settlement_serializers.timezone", wraps=timezone) as clock:
            clock.localdate.return_value = date(2026, 12, 31)
            return self.client.post(self.payments, data, format="json", HTTP_IF_MATCH=account["etag"],
                                    HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))

    def eligible(self):
        response = self.client.get(self.applications + "eligible-payables/", {"supplier_id": self.supplier.pk})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def factory(self):
        return OutsourcingFactory.objects.create(
            pk=self.supplier.pk, factory_number="FACU3A", name=self.supplier.supplier_name, payment_cycle="MONTHLY",
            created_by_employee=self.employee, updated_by_employee=self.employee,
        )

    def factory_source(self, factory, quantity, original=None):
        handover_id = original.source_id if original else uuid4()
        row = dict(source_line_id=original.source_line_id if original else uuid4(), source_number="U3-JJ",
                   order_id=original.order_id if original else uuid4(), order_number="U3-WF",
                   production_task_id=original.production_task_id if original else uuid4(),
                   production_task_number="U3-SC", product_name="椅套", craft_name="丝印",
                   factory_id=factory.pk, factory_name=factory.name, part_name="靠背", unit="片", quantity=quantity,
                   business_date=date(2026, 12, 1), reference_unit_price=Decimal("2"), price_unit="PIECE",
                   unit_area_sqm=None, source_snapshot={})
        sync_source(source_kind="DIRECT", source_id=handover_id, rows=[row], actor_employee=self.employee)
        return OutsourcePayable.objects.filter(source_id=handover_id).order_by("-revision").first()

    def source_request(self, item):
        return SimpleNamespace(employee=self.employee, META={}, headers={"If-Match": etag_for_instance(item)})

    def apply_to_party(self, party, source, amount):
        return self.client.post(self.applications, {
            **party, "applied_on": timezone.localdate().isoformat(), "payee": "加工厂",
            "lines": [{"payable_id": str(source.pk), "amount": amount}],
        }, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()))

    def test_factory_application_uses_confirmed_net_and_the_actual_handover_month(self):
        factory = self.factory()
        party = {"factory_id": str(factory.pk)}
        payable = self.factory_source(factory, 100)
        eligible = self.applications + "eligible-payables/"
        priced = update_pricing(self.source_request(payable), payable.pk, dict(
            unit_price=Decimal("2"), coverage_reference="账簿0801/行6", coverage_quantity=Decimal("4"), coverage_amount=Decimal("8"),
        ))
        self.assertFalse(self.client.get(self.payments + "due-payables/", {**party, "month": "2027-01"}).data["data"])
        confirm_payable(self.source_request(priced), priced.pk)
        candidate, = self.client.get(eligible, party).data["data"]
        self.assertEqual((candidate["month"], candidate["requestable_amount"]), ("2026-12", "192.00"))
        due, = self.client.get(self.payments + "due-payable-details/", {**party, "month": "2027-01"}).data["data"]
        self.assertEqual((due["id"], due["payable_kind"], due["inbound_date"], due["due_month"]),
                         (str(payable.pk), "OUTSOURCE", "2026-12-01", "2027-01"))
        purchase = self.confirmed(12, count=1)
        self.assertEqual(self.apply_to_party({**party, "supplier_id": self.supplier.pk}, payable, "1").status_code, 400)
        self.assertEqual(self.apply_to_party(party, purchase, "1").status_code, 409)
        self.assertEqual(self.apply_to_party(party, payable, "192.01").status_code, 409)
        created = self.apply_to_party(party, payable, "100")
        self.assertEqual(created.status_code, 201, created.data)
        document = created.data["data"]
        self.assertEqual((document["party_type"], document["factory_id"], document["supplier_id"]), ("FACTORY", str(factory.pk), None))
        line, = document["lines"]
        self.assertEqual((line["payable_id"], line["payable_kind"], line["confirmed_amount"]), (str(payable.pk), "OUTSOURCE", "192.00"))
        due_rows = self.client.get(self.payments + "due-payables/", {"month": "2027-02"}).data["data"]
        factory_due, = [row for row in due_rows if row["factory_id"] == str(factory.pk)]
        self.assertEqual((factory_due["overdue_amount"], factory_due["due_total"]), ("92.00", "92.00"))
        self.assertFalse(self.client.get(self.applications, {"month": timezone.localdate().strftime("%Y-%m"), "supplier_id": self.supplier.pk}).data["data"])
        self.assertEqual(self.client.get(self.applications, {**party, "month": timezone.localdate().strftime("%Y-%m")}).data["data"][0]["id"], document["id"])
        withdrawn = self.client.post(f"{self.applications}{document['id']}/withdraw/", {"reason": "暂缓"},
                                     format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertEqual(self.client.get(eligible, party).data["data"][0]["requestable_amount"], "192.00")

    def test_negative_adjustment_limits_new_and_existing_applications_with_unallocated_payment(self):
        factory = self.factory()
        party = {"factory_id": str(factory.pk)}

        def claim(quantity):
            row = self.factory_source(factory, quantity)
            priced = update_pricing(self.source_request(row), row.pk, {"unit_price": Decimal("1")})
            confirm_payable(self.source_request(priced), row.pk)
            posted = self.apply_to_party(party, row, str(quantity))
            self.assertEqual(posted.status_code, 201, posted.data)
            return row, posted.data["data"]["id"]

        first, first_claim = claim(100)
        _, other_claim = claim(70)
        payment = self.register("80", application=first_claim, factory=factory)
        self.assertEqual(payment.status_code, 201, payment.data)
        sync_source(source_kind="DIRECT", source_id=first.source_id, rows=[], actor_employee=self.employee)
        reversal = first.adjustments.get()
        confirm_payable(self.source_request(reversal), reversal.pk)
        self.assertEqual(self.register("0.01", application=first_claim, factory=factory).status_code, 409)
        self.assertEqual(self.register("0.01", application=other_claim, factory=factory).status_code, 409)

    def test_factory_prepayment_due_and_source_permissions(self):
        self.grant("finance", "view_supplierledger", "add_supplieroffset")
        factory = self.factory()
        row = self.factory_source(factory, 100)
        priced = update_pricing(self.source_request(row), row.pk, {"unit_price": Decimal("1")})
        with patch("apps.finance.outsource_payable_services.timezone", wraps=timezone) as clock:
            clock.now.return_value = datetime(2026, 12, 2, 10, tzinfo=timezone.get_current_timezone())
            confirm_payable(self.source_request(priced), row.pk)
        manual = ledger_fixtures.SupplierLedgerTests.make_manual_line(self, date(2026, 12, 1), 50, factory=factory)
        payment = self.register("40", factory=factory, nature="PREPAYMENT")
        self.assertEqual(payment.status_code, 201, payment.data)
        payment_id = payment.data["data"]["id"]
        self.assertIsNone(payment.data["data"]["application_id"])

        def balances():
            summary, = self.get_data(month="2026-12", factory_id=factory.pk)["data"]
            due, = self.client.get(self.payments + "due-payables/", {"month": "2027-01", "factory_id": factory.pk}).data["data"]
            return summary["closing_amount"], summary["paid_amount"], summary["unused_prepayment"], due["due_total"]

        self.assertEqual(balances(), ("150.00", "40.00", "40.00", "100.00"))
        candidates = self.get_data("offset-payables/", payment_id=payment_id)["data"]
        self.assertEqual({item["id"]: item["payable_kind"] for item in candidates},
                         {str(row.pk): "OUTSOURCE", str(manual.payable_id): "MANUAL"})
        self.assertEqual(self.offset(payment_id, [(manual.payable, "51")]).status_code, 409)
        offset = self.offset(payment_id, [(row, "25")])
        self.assertEqual(offset.status_code, 201, offset.data)
        self.assertEqual(balances(), ("125.00", "40.00", "15.00", "75.00"))
        source_url = f"/api/v1/finance/outsource-payables/{row.pk}/"
        self.assertEqual(self.client.get(source_url).status_code, 403)
        entries = self.get_data("entries/", month="2026-12", factory_id=factory.pk)["data"]
        self.assertTrue(all(entry["outsource_payable_id"] is None for entry in entries))
        self.grant("finance", "view_outsourcepayable")
        detail = self.client.get(source_url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["data"]["remaining_amount"], "75.00")

    def test_paid_hold_moves_only_the_unmatched_part_to_other_factory_payables(self):
        factory = self.factory()
        party = {"factory_id": str(factory.pk)}
        rows = []
        for quantity in (100, 70, 60):
            row = self.factory_source(factory, quantity)
            priced = update_pricing(self.source_request(row), row.pk, {"unit_price": Decimal("1")})
            confirm_payable(self.source_request(priced), row.pk)
            rows.append(row)
        first, next_fee, last_fee = rows
        claim = self.apply_to_party(party, first, "100")
        self.assertEqual(claim.status_code, 201, claim.data)
        payment = self.register("80", application=claim.data["data"]["id"], factory=factory)
        self.assertEqual(payment.status_code, 201, payment.data)
        due_url = self.payments + "due-payable-details/"

        def due():
            return {r["id"]: r["requestable_amount"] for r in self.client.get(due_url, {**party, "month": "2027-01"}).data["data"]}

        self.assertEqual(due(), {str(next_fee.pk): "70.00", str(last_fee.pk): "60.00"})
        partial = self.factory_source(factory, 30, original=first)
        confirm_payable(self.source_request(partial), partial.pk)
        self.assertEqual(due(), {str(next_fee.pk): "20.00", str(last_fee.pk): "60.00"})
        sync_source(source_kind="DIRECT", source_id=first.source_id, rows=[], actor_employee=self.employee)
        reversal = first.adjustments.get(status="WAITING_FINANCE_CONFIRM")
        confirm_payable(self.source_request(reversal), reversal.pk)
        self.assertEqual(due(), {str(last_fee.pk): "50.00"})
        self.assertEqual(self.apply_to_party(party, next_fee, "0.01").status_code, 409)
        self.assertEqual(self.apply_to_party(party, last_fee, "50.01").status_code, 409)
        created = self.apply_to_party(party, last_fee, "50")
        self.assertEqual(created.status_code, 201, created.data)
        actual = self.register("50", application=created.data["data"]["id"], factory=factory)
        self.assertEqual(actual.status_code, 201, actual.data)

    def test_inbound_months_and_original_payable_occupation(self):
        august = self.confirmed(1, day=date(2026, 8, 12), count=1)
        september = self.confirmed(2, day=date(2026, 9, 1), count=1)
        pending, _, _ = self.receive(3)
        foreign = self.confirmed(4, currency="USD")
        self.assertEqual([row["month"] for row in self.eligible()], ["2026-08", "2026-09"])
        self.assertEqual(self.apply([(pending, "1.00")]).status_code, 409)
        self.assertEqual(self.apply([(foreign, "1.00")]).status_code, 409)
        self.assertEqual(self.apply([(august, "1.001")]).status_code, 400)
        self.assertEqual(self.apply([(august, "1.00"), (august, "1.00")]).status_code, 400)
        key = uuid4()
        created = self.apply([(august, "200.00"), (september, "500.00")], key=key)
        self.assertEqual(created.status_code, 201, created.data)
        application = created.data["data"]
        self.assertEqual((application["amount"], application["paid_amount"], application["remaining_amount"]),
                         ("700.00", "0.00", "700.00"))
        self.assertEqual([row["month"] for row in application["lines"]], ["2026-08", "2026-09"])
        self.assertEqual(self.apply([(august, "200.00"), (september, "500.00")], key=key).data["data"]["id"], application["id"])
        self.assertEqual(self.apply([(august, "201.00")], key=key).status_code, 409)
        self.assertEqual(self.apply([(august, "300.01")]).status_code, 409)
        self.assertEqual(self.apply([(september, "0.01")]).status_code, 409)
        self.assertEqual([row["requestable_amount"] for row in self.eligible()], ["300.00", "0.00"])
        self.assertEqual(self.client.get(self.applications, {"month": "2026-11"}).data["meta"]["total"], 1)
        self.assertEqual(self.client.get(self.applications, {"month": "2026-08"}).data["data"], [])

    def test_payment_is_shared_and_only_assigned_offset_reduces_debt(self):
        first = self.confirmed(1, count=1)
        other = self.confirmed(2, count=1)
        created = self.apply([(first, "300.00")])
        self.assertEqual(created.status_code, 201, created.data)
        app_id = created.data["data"]["id"]
        key = uuid4()
        posted = self.register("120.00", application=app_id, key=key)
        self.assertEqual(posted.status_code, 201, posted.data)
        payment_id = posted.data["data"]["id"]
        self.assertEqual(self.register("120.00", application=app_id, key=key).data["data"]["id"], payment_id)
        self.assertEqual(self.register("180.01", application=app_id).status_code, 409)
        self.assertEqual(self.eligible()[0]["payables"][0]["occupied_amount"], "300.00")
        self.assertEqual(self.client.get(self.payments, {"month": "2026-11"}).data["data"], [])
        self.assertEqual([row["id"] for row in self.client.get(self.payments, {"month": "2026-12"}).data["data"]], [payment_id])
        detail = self.client.get(self.applications + app_id + "/").data["data"]
        self.assertEqual((detail["paid_amount"], detail["remaining_amount"]), ("120.00", "180.00"))
        self.assertEqual(detail["payments"][0]["id"], payment_id)

        self.grant("finance", "view_supplierledger", "add_supplieroffset")
        summary = self.get_data(month="2026-12")["data"][0]
        self.assertEqual((summary["paid_amount"], summary["closing_amount"]), ("120.00", "1000.00"))
        ledger_payment = self.get_data("entries/", month="2026-12", supplier_id=self.supplier.pk)["data"][0]
        self.assertEqual(ledger_payment["document_id"], payment_id)
        options = self.get_data("offset-payables/", payment_id=payment_id)["data"]
        self.assertEqual([row["id"] for row in options], [str(first.pk)])
        self.assertEqual(self.offset(payment_id, [(other, "1.00")]).status_code, 409)
        allocated = self.offset(payment_id, [(first, "120.00")])
        self.assertEqual(allocated.status_code, 201, allocated.data)
        row = next(item for item in self.eligible()[0]["payables"] if item["id"] == str(first.pk))
        self.assertEqual((row["current_balance"], row["occupied_amount"], row["requestable_amount"]),
                         ("380.00", "180.00", "200.00"))
        summary = self.get_data(month="2026-12")["data"][0]
        self.assertEqual((summary["paid_amount"], summary["offset_amount"], summary["closing_amount"]), ("120.00", "120.00", "880.00"))
        direct = self.register("10.00")
        self.assertEqual(direct.status_code, 201, direct.data)
        self.assertIsNone(direct.data["data"]["application_id"])

    def test_withdrawal_releases_unexecuted_amount_and_keeps_payment_history(self):
        payable = self.confirmed(1, count=1)
        created = self.apply([(payable, "400.00")])
        app_id = created.data["data"]["id"]
        detail_url = self.applications + app_id + "/"
        payment_id = self.register("150.00", application=app_id).data["data"]["id"]
        fresh = self.client.get(detail_url)
        self.assertEqual(self.client.post(detail_url + "withdraw/", {"reason": "撤回余款"}, format="json",
                                          HTTP_IF_MATCH=created["ETag"]).status_code, 412)
        pending = self.client.post(detail_url + "withdraw/", {"reason": "撤回余款"}, format="json", HTTP_IF_MATCH=fresh["ETag"])
        self.assertEqual(pending.status_code, 409, pending.data)
        self.grant("finance", "view_supplierledger", "add_supplieroffset", "void_supplieroffset", "void_supplierpayment")
        result = self.offset(payment_id, [(payable, "150.00")])
        self.assertEqual(result.status_code, 201, result.data)
        withdrawn = self.client.post(detail_url + "withdraw/", {"reason": "撤回余款"}, format="json",
                                     HTTP_IF_MATCH=self.client.get(detail_url)["ETag"])
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertEqual((withdrawn.data["data"]["amount"], withdrawn.data["data"]["paid_amount"],
                          withdrawn.data["data"]["remaining_amount"]), ("400.00", "150.00", "0.00"))
        self.assertEqual(self.eligible()[0]["requestable_amount"], "350.00")
        self.assertEqual(self.register("0.01", application=app_id).status_code, 409)
        offset_id = result.data["data"]["id"]
        self.assertEqual(self.correction(f"offsets/{offset_id}/").status_code, 200)
        self.assertEqual(self.eligible()[0]["requestable_amount"], "350.00")
        self.assertEqual(self.correction(f"payments/{payment_id}/").status_code, 200)
        history = self.client.get(self.payments, {"month": "2026-12"}).data["data"]
        self.assertEqual([(row["id"], row["status"]) for row in history], [(payment_id, "VOID")])
        self.assertEqual(self.eligible()[0]["requestable_amount"], "500.00")
        corrected = self.register("100.00", replaces=payment_id)
        self.assertEqual(corrected.status_code, 201, corrected.data)
        self.assertEqual(corrected.data["data"]["application_id"], app_id)
        allocated = self.offset(corrected.data["data"]["id"], [(payable, "100.00")])
        self.assertEqual(allocated.status_code, 201, allocated.data)
        self.assertEqual(self.eligible()[0]["requestable_amount"], "400.00")

    def test_independent_offset_does_not_make_the_same_usable_balance_available_to_two_applications(self):
        payable = self.confirmed(1, count=1)
        first = self.apply([(payable, "200.00")]).data["data"]["id"]
        second = self.apply([(payable, "300.00")]).data["data"]["id"]
        direct = self.register("250.00").data["data"]["id"]
        self.grant("finance", "view_supplierledger", "add_supplieroffset")
        result = self.offset(direct, [(payable, "250.00")])
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.register("200.00", application=first).status_code, 409)
        available = self.register("50.00", application=second)
        self.assertEqual(available.status_code, 201, available.data)
        self.assertEqual(self.register("0.01", application=second).status_code, 409)

    def test_independent_offset_preserves_the_amount_needed_for_already_registered_application_payment(self):
        payable = self.confirmed(1, count=1)
        application = self.apply([(payable, "300.00")]).data["data"]["id"]
        linked = self.register("300.00", application=application).data["data"]["id"]
        direct = self.register("300.00").data["data"]["id"]
        self.grant("finance", "view_supplierledger", "add_supplieroffset")
        options = self.get_data("offset-payables/", payment_id=direct)["data"]
        self.assertEqual([row["available_amount"] for row in options], ["200.00"])
        self.assertEqual(self.offset(direct, [(payable, "200.01")]).status_code, 409)
        self.assertEqual(self.offset(direct, [(payable, "200.00")]).status_code, 201)
        self.assertEqual(self.offset(linked, [(payable, "300.00")]).status_code, 201)
        self.assertEqual(self.eligible(), [])

    def test_independent_menu_view_and_business_actions(self):
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.get(self.payments).status_code, 403)
        self.assertEqual(self.client.get(self.applications).status_code, 403)
        role = RoleProfile.objects.create(role_code="SUPPLIER_PAYMENT_CASHIER", display_name="付款出纳",
                                          auth_group=Group.objects.create(name="supplier-payment-cashier"))
        EmployeeRoleAssignment.objects.create(employee=self.cashier.employee_profile, role_profile=role, effective_from=timezone.now())
        for code in ("view_supplierpayment", "add_supplierpayment"):
            permission = Permission.objects.get(content_type__app_label="finance", codename=code)
            RoleActionGrant.objects.create(role=role, permission=permission, scope="MODULE")
            role.auth_group.permissions.add(permission)
        self.assertEqual(self.client.get(self.payments).status_code, 200)
        self.assertEqual(self.client.get(self.applications).status_code, 200)
        self.assertEqual(self.client.get(self.payments + "payment-options/").status_code, 200)
        self.assertEqual(self.client.post(self.applications, {}).status_code, 403)
        self.assertEqual(self.client.get(self.applications + "eligible-payables/", {"supplier_id": self.supplier.pk}).status_code, 403)
        self.assertEqual(self.client.get(self.root).status_code, 403)
