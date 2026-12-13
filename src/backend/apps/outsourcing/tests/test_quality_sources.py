import uuid
from decimal import Decimal
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import PublicStockMovement, SemiFinishedStockBalance, SemiFinishedStockMovement
from apps.material_issues.tests.test_metal_processing_p4 import OriginalClosureFixture
from ..models import OutsourcingReturnLine, TubeOutsourcingLine, TubePlanReceipt
from ..plan_models import SewingGroupRecord
from ..quality_models import OutsourcingQualityReceipt
from .test_cutting_tube_orders import CuttingFinalReceiptFixture
from .test_material_flow import MaterialFlowFixture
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


class QualityRegularSourceTests(MaterialFlowFixture, APITestCase):
    def test_good_and_defective_locations_are_carried_from_original_receipt(self):
        order_id = self.create()
        _, source = self.dispatch(order_id)
        self.raw_return(order_id, source, 2)
        self.assertFalse(OutsourcingQualityReceipt.objects.exists())
        self.reconcile(order_id, source, 'RAW_INPUT', 65)
        self.return_goods(order_id, source, 380, 5)
        receipt = OutsourcingQualityReceipt.objects.get(source_kind='REGULAR', order_id=order_id)
        detail = self.client.get(f'/api/v1/outsourcing-orders/{order_id}/').data['data']
        self.assertEqual(detail['returns'][0]['quality_status'], 'PENDING')
        good, bad = receipt.lines.order_by('initial_defective_quantity')
        self.assertEqual((good.received_quantity, good.zone_id, good.initial_defective_quantity),
                         (380, self.f.semi_zone.pk, 0))
        self.assertEqual((bad.received_quantity, bad.zone_id, bad.initial_defective_quantity,
                          bad.initial_defect_reason), (5, self.f.defective_zone.pk, 5, '表面不良'))
        self.assertEqual(SemiFinishedStockBalance.objects.get(quality='AVAILABLE').quantity, Decimal('380'))


@override_settings(TUBE_OUTSOURCING_ENABLED=False, PUBLIC_STOCK_FLOW_ENABLED=False, PUBLIC_STOCK_ISSUES_ENABLED=False)
class QualityMetalSourceTests(OriginalClosureFixture, APITestCase):
    def issue_line(self, quantity=210, confirm=True):
        hardware = self.f.hardware
        hardware.raw_values.update(hardware_weight_mode='MANUAL', unit_material_weight_kg='0.00396')
        hardware.save(update_fields=['raw_values'])
        return super().issue_line(quantity, confirm)

    def check_partial_rejection(self, receipt, movement):
        row = receipt.lines.get()
        self.assertEqual((row.source_line_id, row.zone_id, row.received_quantity),
                         (movement.source_line_id, self.f.semi_zone.pk, 3))
        self.assertEqual((movement.balance.zone_id, movement.quantity), (row.zone_id, 3))
        url = f'/api/v1/outsourcing-quality-receipts/{receipt.pk}/'
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        result = self.post(url + 'confirm/', {'lines': [{'id': str(row.pk), 'accepted_quantity': 2,
            'defective_quantity': 1, 'target_zone_id': str(self.f.defective_zone.pk), 'defect_reason': '涂层脱落'}]},
            etag=detail['ETag'])
        self.assertEqual(result.data['data']['status'], 'CHECKED')
        moves = SemiFinishedStockMovement.objects.filter(source_type='OUTSOURCING_QUALITY_TRANSFER', source_id=receipt.pk)
        outgoing, incoming = moves.get(direction='OUT'), moves.get(direction='IN')
        self.assertEqual(moves.count(), 2)
        self.assertEqual((outgoing.balance_id, outgoing.quantity, outgoing.balance.quantity), (movement.balance_id, 1, 2))
        self.assertEqual((incoming.balance.zone_id, incoming.balance.quality, incoming.quantity, incoming.balance.quantity),
                         (self.f.defective_zone.pk, 'DEFECTIVE', 1, 1))
        for transfer in (outgoing, incoming):
            self.assertEqual(transfer.snapshot['original_movement_id'], str(movement.pk))
        for field in ('production_task_id', 'product_line_id', 'bom_line_id', 'completed_craft_id', 'color_snapshot', 'unit_id'):
            self.assertEqual(getattr(incoming.balance, field), getattr(movement.balance, field), field)

    def test_unsprayed_original_is_excluded_but_good_original_is_pending(self):
        handoff = self.create_original_handoff(8)
        self.unsprayed_original(handoff, 2)
        self.assertFalse(OutsourcingQualityReceipt.objects.exists())
        self.good_original(handoff, 3)
        context = self.client.get(f'/api/v1/metal-processing-handoffs/{handoff.pk}/').data['data']['good_return_context']
        self.assertEqual(context['good_returns'][0]['quality_status'], 'PENDING')
        receipt = OutsourcingQualityReceipt.objects.get(source_kind='METAL_ORIGINAL')
        original = OutsourcingReturnLine.objects.get(return_record_id=context['good_returns'][0]['id'])
        self.assertEqual(receipt.source_id, original.return_record_id)
        self.check_partial_rejection(receipt, SemiFinishedStockMovement.objects.get(source_type='OUTSOURCING_RETURN',
            source_id=original.return_record_id, source_line_id=original.pk, direction='IN'))

    def test_reworked_external_good_return_is_its_own_batch(self):
        order = self.create_order(5)
        url = f'/api/v1/metal-processing-external-orders/{order.pk}/'
        self.post(url + 'handoff/', {'request_id': str(uuid.uuid4()), 'handoff_pieces': 5,
                  'handoff_date': str(timezone.localdate())}, etag=self.client.get(url).data['data']['etag'])
        self.post(url + 'returns/', {'request_id': str(uuid.uuid4()), 'good_pieces': 3,
                  'zone_id': str(self.f.semi_zone.pk), 'received_by_employee_id': str(self.f.employee.pk),
                  'return_date': str(timezone.localdate())}, etag=self.client.get(url).data['data']['etag'])
        receipt = OutsourcingQualityReceipt.objects.get(source_kind='METAL_REWORK', order_id=order.pk)
        returned = self.client.get(url).data['data']['good_returns'][0]
        self.assertEqual(returned['quality_status'], 'PENDING')
        row = receipt.lines.get()
        self.assertEqual(row.source_line_id, receipt.source_id)
        self.assertEqual((row.received_quantity, row.factory_id), (3, order.factory_id))
        self.check_partial_rejection(receipt, SemiFinishedStockMovement.objects.get(source_type='METAL_P4_EXTERNAL_RETURN',
            source_id=order.pk, source_line_id=returned['id'], direction='IN'))
