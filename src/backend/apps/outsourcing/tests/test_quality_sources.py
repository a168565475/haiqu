import uuid
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import PublicStockMovement
from ..models import TubeOutsourcingLine, TubePlanReceipt
from ..plan_models import SewingGroupRecord
from ..quality_models import OutsourcingQualityReceipt
from .test_cutting_tube_orders import CuttingFinalReceiptFixture
from .test_plan_orders_api import PlanApiFixture
from .test_plan_record_corrections import CorrectionApiMixin
from .test_sewing_group import SewingGroupFixture
from .test_tube_orders_api import BASE


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class QualityPlanSourceTests(CorrectionApiMixin, PlanApiFixture, APITestCase):
    def test_receipt_replay_correction_and_void_follow_same_source(self):
        order = self.plan()
        payload = self.receipt_payload(order, '100')
        saved = self.write_plan(order, 'receipt', payload)
        self.write_plan(order, 'receipt', payload)
        source = TubePlanReceipt.objects.get(order_id=order['id'])
        inspection = OutsourcingQualityReceipt.objects.get(source_id=source.pk, source_kind='PLAN')
        row = inspection.lines.get()
        self.assertEqual(saved['receipt_records'][0]['quality_status'], 'PENDING')
        self.assertEqual((inspection.status, row.received_quantity, row.source_line_id),
                         ('PENDING', 100, source.lines.get().pk))
        self.assertEqual((row.product_line_id, row.factory_id), (self.product_line.pk, self.factory.pk))
        self.assertEqual(PublicStockMovement.objects.filter(source_id=source.pk).count(), 1)
        changed = self.correct(saved, self.correction_payload(saved, 'RECEIPT', quantity=90))
        row.refresh_from_db()
        self.assertEqual(row.received_quantity, 90)
        self.correct(changed, self.correction_payload(changed, 'RECEIPT', operation='DELETE'))
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, 'VOID')

    def test_pre_activation_receipt_is_not_backfilled_by_a_later_correction(self):
        order = self.plan()
        with patch('apps.outsourcing.quality_sources.quality_schema_ready', return_value=False):
            saved = self.write_plan(order, 'receipt', self.receipt_payload(order, '20'))
        self.correct(saved, self.correction_payload(saved, 'RECEIPT', quantity=18))
        self.assertFalse(OutsourcingQualityReceipt.objects.exists())
        self.assertEqual(TubePlanReceipt.objects.get().lines.get().received_quantity, 18)

    def test_warehouse_correction_after_reversing_a_quality_transfer(self):
        order = self.plan()
        saved = self.write_plan(order, 'receipt', self.receipt_payload(order, '20'))
        inspection = OutsourcingQualityReceipt.objects.get()
        url = f'/api/v1/outsourcing-quality-receipts/{inspection.pk}/'
        line = inspection.lines.get()
        submit = {'lines': [{'id': str(line.pk), 'accepted_quantity': 19, 'defective_quantity': 1,
                             'defect_reason': '掉漆', 'target_zone_id': str(self.make_zone('DEFECTIVE', 'DEFECTIVE').pk)}]}
        result = self.client.post(url + 'confirm/', submit, format='json', HTTP_IF_MATCH=self.client.get(url)['ETag'])
        self.assertEqual(result.status_code, 200, result.data)
        payload = self.correction_payload(saved, 'RECEIPT', quantity=17)
        blocked = self.correct(saved, payload, expected=409)
        self.assertIn('撤回检验', blocked.data['error']['message'])
        self.assertEqual(TubePlanReceipt.objects.get().lines.get().received_quantity, 20)
        reopened = self.client.post(url + 'reopen/', {}, format='json', HTTP_IF_MATCH=result['ETag'])
        self.assertEqual(reopened.status_code, 200, reopened.data)
        updated = self.correct(saved, payload)
        self.assertEqual((updated['receipt_records'][0]['quality_status'], inspection.lines.get().received_quantity),
                         ('PENDING', 17))


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True)
class QualityFinalTubeSourceTests(CuttingFinalReceiptFixture, APITestCase):
    def test_nonzero_final_receipt_keeps_actual_quantity(self):
        order = self.dispatched()
        saved = self.receive_final(order, self.receipt_payload(order, '18')).data['data']
        self.assertEqual(saved['quality_status'], 'PENDING')
        receipt = OutsourcingQualityReceipt.objects.get(source_kind='TUBE', order_id=order['id'])
        self.assertEqual(receipt.lines.get().received_quantity, 18)

    def test_zero_closure_has_no_quality_queue(self):
        order = self.dispatched()
        self.receive_final(order, self.receipt_payload(order, '0', '整批未回'))
        self.assertFalse(OutsourcingQualityReceipt.objects.exists())


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class QualitySewingGroupTests(SewingGroupFixture, APITestCase):
    def test_combined_receipt_queues_each_product_without_charging_group_again(self):
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        group = response.data['data']
        rows = []
        for member, quantity in zip(group['sewing_products'], [3, 5], strict=True):
            line = TubeOutsourcingLine.objects.get(order_id=member['id'])
            rows.append({'plan_id': member['id'], 'lines': [{'order_line_id': str(line.pk),
                         'received_quantity': quantity, 'zone_id': str(self.semi_zone.pk)}]})
        saved = self.client.post(BASE + group['id'] + '/plan-receipt/', {
            'products': rows, 'warehouse_id': str(self.semi_zone.warehouse_id), 'receipt_date': str(timezone.localdate()),
            'client_request_id': str(uuid.uuid4())}, format='json', HTTP_IF_MATCH=group['etag'])
        self.assertEqual(saved.status_code, 200, saved.data)
        child_ids = TubePlanReceipt.objects.values_list('pk', flat=True)
        self.assertCountEqual(OutsourcingQualityReceipt.objects.values_list('source_id', flat=True), child_ids)
        self.assertEqual(len(child_ids), 2)
        self.assertFalse(OutsourcingQualityReceipt.objects.filter(source_id=SewingGroupRecord.objects.get().pk).exists())
