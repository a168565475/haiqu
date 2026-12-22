from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import etag_for_instance
from apps.finance.exceptions import FinanceConflict
from apps.finance.outsource_payable_models import OutsourcePayable
from apps.finance.outsource_payable_services import confirm_payable, sync_source, update_pricing
from apps.organizations.models import Employee
from apps.outsourcing.models import OutsourcingFactory


class OutsourcePayableTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='外发核价')
        self.actor = Employee.objects.create(user=user, employee_code='OUT-AP', display_name='外发核价')
        self.factory = OutsourcingFactory.objects.create(factory_number='FACAP', name='丝印厂', payment_cycle='MONTHLY',
            created_by_employee=self.actor, updated_by_employee=self.actor)
        self.head = uuid4()
        self.row = dict(source_line_id=uuid4(), source_number='QC01', order_id=uuid4(), order_number='WF01',
            production_task_id=uuid4(), production_task_number='HT01', product_name='椅子', craft_name='丝印',
            factory_id=self.factory.pk, factory_name=self.factory.name, part_name='靠背', unit='片', quantity=96,
            business_date=date(2026, 12, 31), reference_unit_price=Decimal('2'), price_unit='PIECE',
            unit_area_sqm=None, source_snapshot={})

    def sync(self, **changes):
        self.row.update(changes)
        sync_source(source_kind='QUALITY', source_id=self.head, rows=[self.row], actor_employee=self.actor)
        return OutsourcePayable.objects.filter(source_line_id=self.row['source_line_id']).order_by('-revision').first()

    def request(self, row):
        return SimpleNamespace(employee=self.actor, META={}, headers={'If-Match': etag_for_instance(row)})

    def price(self, row, **fields):
        return update_pricing(self.request(row), row.pk, fields)

    def confirm(self, row):
        return confirm_payable(self.request(row), row.pk)

    def test_partial_return_date_and_repeat_are_frozen(self):
        original = self.sync()
        self.assertEqual(self.sync().pk, original.pk)
        self.assertEqual((original.business_month, original.due_month), (date(2026, 12, 1), date(2027, 1, 1)))
        priced = self.price(original, unit_price=Decimal('2'))
        confirmed = self.confirm(priced)
        self.assertEqual(confirmed.amount, 192)
        updated = self.sync(quantity=95)
        self.assertEqual((updated.adjustment_of_id, updated.quantity, updated.amount), (confirmed.pk, -1, -2))
        self.assertEqual(self.sync().pk, updated.pk)
        self.confirm(updated)
        self.assertEqual(self.sync().status, 'WAITING_PAYMENT')
        confirmed.refresh_from_db()
        self.assertEqual((confirmed.quantity, confirmed.amount), (96, 192))

    def test_cross_month_reverses_old_month_and_opens_actual_month(self):
        original = self.confirm(self.price(self.sync(), unit_price=Decimal('2')))
        self.factory.payment_cycle = 'THREE_MONTHS'
        self.factory.save(update_fields=['payment_cycle'])
        self.sync(business_date=date(2027, 1, 2))
        adjustments = original.adjustments.exclude(status='VOID').order_by('business_month')
        self.assertEqual(list(adjustments.values_list('business_month','quantity')),
                         [(date(2026, 12, 1), -96), (date(2027, 1, 1), 96)])
        self.assertEqual(adjustments[0].amount, -192)
        self.assertEqual(adjustments[1].due_month, date(2027, 2, 1))
        new = self.price(adjustments[1], unit_price=Decimal('2'))
        with self.assertRaises(FinanceConflict):
            self.confirm(new)
        self.confirm(adjustments[0])
        self.assertEqual(self.confirm(new).amount, 192)
        self.assertEqual(original.business_month, date(2026,12,1))

    def test_area_missing_reference_factory_and_all_defective(self):
        self.assertIsNone(self.sync(quantity=0))
        pending = self.sync(quantity=80, price_unit='SQUARE_METER', factory_id=None, factory_name='',
                            unit_area_sqm=None, reference_unit_price=None)
        with self.assertRaises(FinanceConflict):
            self.confirm(pending)
        priced = self.price(pending, factory_id=self.factory.pk, unit_area_sqm=Decimal('0.25'), unit_price=Decimal(8))
        self.assertEqual((priced.amount, self.confirm(priced).amount), (160,160))

    def test_existing_book_must_match_covered_quantity_and_cannot_be_claimed_twice(self):
        original = self.sync(quantity=100)
        cover = dict(unit_price=Decimal('0.50'), coverage_reference='旧册12月/第1行',
                     coverage_quantity=Decimal(40), coverage_amount=Decimal(19))
        priced = self.price(original, **cover)
        self.assertEqual((priced.status, priced.coverage_difference, priced.amount), ('WAITING_PRICE', -1, None))
        with self.assertRaises(FinanceConflict):
            self.confirm(priced)
        priced = self.price(priced, **{**cover,'coverage_amount':Decimal(20)})
        self.assertEqual(self.confirm(priced).amount, 30)
        self.row['source_line_id'] = uuid4()
        self.head = uuid4()
        with self.assertRaises(FinanceConflict):
            self.price(self.sync(), **cover)

    @override_settings(FINANCE_PAYABLE_CUT_OFF_DATE=date(2026, 12, 31))
    def test_work_returned_by_cut_off_day_is_already_in_opening_balance(self):
        old = self.price(self.sync(), unit_price=Decimal('2'))
        with self.assertRaises(FinanceConflict) as refused:
            self.confirm(old)
        self.assertEqual(refused.exception.api_error_code, 'COVERED_BY_OPENING')
        self.row['source_line_id'], self.head = uuid4(), uuid4()
        new = self.price(self.sync(business_date=date(2027, 1, 1)), unit_price=Decimal('2'))
        self.assertEqual(self.confirm(new).amount, 192)

    def test_oversized_amount_rolls_back_price(self):
        row = self.sync(quantity=Decimal('99999999999999'), price_unit='SQUARE_METER',
                        unit_area_sqm=Decimal('99999999999999'))
        with self.assertRaises(ValidationError):
            self.price(row, unit_price=Decimal('99999999999999.9999'))
        row.refresh_from_db()
        self.assertEqual(row.status,'WAITING_PRICE')
        self.assertIsNone(row.unit_price)

    def test_reopen_then_recheck_replaces_only_the_pending_difference(self):
        original = self.confirm(self.price(self.sync(quantity=100), unit_price=Decimal('0.5')))
        sync_source(source_kind='QUALITY', source_id=self.head, rows=[], actor_employee=self.actor)
        rollback = original.adjustments.get()
        self.assertEqual((rollback.quantity,rollback.amount),(-100,-50))
        reduced = self.sync(quantity=95)
        self.assertEqual((reduced.pk,reduced.quantity,reduced.amount),(rollback.pk,-5,Decimal('-2.50')))
        self.sync(quantity=100)
        rollback.refresh_from_db()
        self.assertEqual(rollback.status,'VOID')
        self.assertEqual(OutsourcePayable.objects.exclude(status='VOID').count(),1)

    def test_cancelling_partly_covered_posted_source_reverses_the_total_factory_debt(self):
        original = self.confirm(self.price(self.sync(quantity=100), unit_price=Decimal('0.50'),
            coverage_reference='原凭证/04', coverage_quantity=Decimal(40), coverage_amount=Decimal(20)))
        self.assertEqual(original.amount,30)
        sync_source(source_kind='QUALITY', source_id=self.head, rows=[], actor_employee=self.actor)
        reversal = self.confirm(original.adjustments.get())
        self.assertEqual((reversal.quantity, reversal.amount),(-100,-50))
        self.assertEqual(original.coverage_amount + original.amount + reversal.amount, 0)

    def test_source_business_month_before_term_cutover_keeps_due_month_empty(self):
        november = self.sync(business_date=date(2026, 11, 30))
        self.assertEqual(november.business_month, date(2026, 11, 1))
        self.assertEqual((november.payment_term_months, november.due_month), (None, None))
        december = self.sync(business_date=date(2026, 12, 1))
        self.assertEqual((december.payment_term_months, december.due_month), (1, date(2027, 1, 1)))
