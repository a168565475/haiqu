from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.finance.outsource_payable_models import OutsourcePayable
from ..quality_models import OutsourcingQualityReceipt
from .test_plan_orders_api import PlanApiFixture
from .test_plan_record_corrections import CorrectionApiMixin


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PayableQualitySourceTests(CorrectionApiMixin, PlanApiFixture, APITestCase):
    def inspect(self, inspection, accepted, defective=0):
        url = f'/api/v1/outsourcing-quality-receipts/{inspection.pk}/'
        row = {'id': str(inspection.lines.get().pk), 'accepted_quantity': accepted,
               'defective_quantity': defective}
        if defective:
            row.update(defect_reason='掉漆', target_zone_id=str(self.bad_zone.pk))
        result = self.client.post(url + 'confirm/', {'lines': [row]}, format='json',
                                  HTTP_IF_MATCH=self.client.get(url)['ETag'])
        self.assertEqual(result.status_code, 200, result.data)
        return url, result['ETag']

    def test_pre_activation_warehouse_receipt_is_not_backfilled_on_quality_or_date_correction(self):
        plan = self.plan()
        saved = self.write_plan(plan, 'receipt', self.receipt_payload(plan))
        inspection = OutsourcingQualityReceipt.objects.get()
        OutsourcingQualityReceipt.objects.filter(pk=inspection.pk).update(created_at=timezone.now() - timedelta(days=30))
        self.inspect(inspection, 100)
        self.correct(saved, self.correction_payload(saved, 'RECEIPT', quantity=100))
        self.assertFalse(OutsourcePayable.objects.exists())

    def test_partial_quality_uses_frozen_spray_area_and_reopening_cancels_pending_fee(self):
        self.bad_zone = self.make_zone('OUT-AP-QC', 'DEFECTIVE')
        self.metal_bom_line.raw_values = {**self.metal_bom_line.raw_values, 'coating_unit_area_sqm': '0.25'}
        self.metal_bom_line.save(update_fields=['raw_values'])
        today = timezone.localdate()
        context = self.plan_context('METAL')
        plan = self.post_order({'is_plan': True, 'client_request_id': str(uuid4()),
            'source_revision': context['source_revision'], 'schedule_product_id': str(self.schedule_product.pk),
            'source_kind': 'METAL', 'planned_dispatch_date': str(today), 'expected_return_date': str(today),
            'lines': [{'component_identity': self.component, 'quantity': 100, 'factory_id': str(self.factory.pk),
                       'price_unit': 'SQUARE_METER', 'unit_price': '8'}]}).data['data']
        previous_month = today.replace(day=1) - timedelta(days=1)
        self.write_plan(plan, 'receipt', {**self.receipt_payload(plan), 'receipt_date': str(previous_month)})
        inspection = OutsourcingQualityReceipt.objects.get()
        self.assertFalse(OutsourcePayable.objects.exists())
        self.metal_bom_line.raw_values = {**self.metal_bom_line.raw_values, 'coating_unit_area_sqm': '0.90'}
        self.metal_bom_line.save(update_fields=['raw_values'])
        url, etag = self.inspect(inspection, 80, 20)
        fee = OutsourcePayable.objects.get(source_kind='QUALITY', source_line_id=inspection.lines.get().pk)
        self.assertEqual((fee.quantity, fee.settlement_quantity, fee.unit_area_sqm, fee.reference_unit_price),
                         (80, 20, Decimal('.25'), 8))
        self.assertEqual((fee.factory_id, fee.source_id, fee.business_month),
                         (self.factory.pk, inspection.pk, previous_month.replace(day=1)))
        result = self.client.post(url + 'reopen/', {}, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 200, result.data)
        fee.refresh_from_db()
        self.assertEqual(fee.status, 'VOID')
        self.inspect(inspection, 0, 100)
        self.assertFalse(OutsourcePayable.objects.exclude(status='VOID').exists())

    def test_warehouse_date_correction_updates_open_fee_and_quantity_change_requires_new_inspection(self):
        plan = self.plan()
        saved = self.write_plan(plan, 'receipt', self.receipt_payload(plan))
        inspection = OutsourcingQualityReceipt.objects.get()
        self.inspect(inspection, 100)
        fee = OutsourcePayable.objects.get()
        update = self.correction_payload(saved, 'RECEIPT', quantity=100)
        saved = self.correct(saved, update)
        fee.refresh_from_db()
        self.assertEqual(str(fee.business_date), update['business_date'])
        self.correct(saved, self.correction_payload(saved, 'RECEIPT', quantity=90))
        fee.refresh_from_db()
        self.assertEqual(fee.status, 'VOID')
        self.inspect(inspection, 90)
        fee.refresh_from_db()
        self.assertEqual((fee.status, fee.quantity), ('WAITING_PRICE', 90))
        self.assertEqual(OutsourcePayable.objects.count(), 1)
