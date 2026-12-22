"""独立外发单与一次性最终回货已退役：入口拒绝、路由移除，服务层与数据库约束兜底。"""
import uuid

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from ..models import TubeOutsourcingLine, TubeOutsourcingOrder
from ..quality_models import OutsourcingQualityReceipt
from ..tube_kinds import STANDALONE_RETIRED_MESSAGE
from ..tube_services import create_tube_order
from .test_plan_orders_api import PlanApiFixture
from .test_tube_orders_api import BASE


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class StandaloneRetirementApiTests(PlanApiFixture, APITestCase):
    def standalone_payload(self):
        context = self.plan_context()
        return {'client_request_id': str(uuid.uuid4()), 'source_revision': context['source_revision'],
            'schedule_product_id': str(self.schedule_product.pk), 'source_kind': 'METAL', 'zone_id': None,
            'planned_dispatch_date': str(timezone.localdate()), 'expected_return_date': str(timezone.localdate()),
            'lines': [{'component_identity': self.component, 'quantity': '20',
                       'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]}

    def counts(self):
        return TubeOutsourcingOrder.objects.count(), TubeOutsourcingLine.objects.count(), AuditLog.objects.count()

    def test_create_without_plan_flag_is_rejected_without_writes(self):
        payload = self.standalone_payload()
        before = self.counts()
        for flag in ({}, {'is_plan': False}):
            with self.subTest(flag=flag):
                response = self.post_order({**payload, **flag, 'client_request_id': str(uuid.uuid4())}, 400)
                self.assertEqual(response.data['error']['field_errors']['is_plan'], [STANDALONE_RETIRED_MESSAGE])
        self.assertEqual(before, self.counts())

    def test_source_context_requires_plan_flag_or_plan_id(self):
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': 'METAL'}
        for extra in ({}, {'is_plan': 'false'}):
            with self.subTest(extra=extra):
                response = self.client.get(BASE + 'source-context/', {**query, **extra}, HTTP_HOST='localhost')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertEqual(response.data['error']['field_errors']['is_plan'], [STANDALONE_RETIRED_MESSAGE])
        self.assertEqual(self.plan_context()['rows'][0]['order_required'], '200')

    def test_final_receipt_and_whole_order_dispatch_routes_are_removed(self):
        order = self.write_plan(self.plan(), 'dispatch', self.dispatch_payload())
        batch_id = order['dispatch_records'][0]['id']
        before = self.counts()
        for target in (order['id'], batch_id):
            for method, path in (('get', 'receipt/'), ('get', f'receipt-by-request/{uuid.uuid4()}/'),
                                 ('post', 'confirm-receipt/'), ('post', 'receipt/'), ('post', 'dispatch/')):
                with self.subTest(target=target, path=path):
                    response = getattr(self.client, method)(BASE + f'{target}/{path}', self.receipt_payload(order),
                        format='json', HTTP_HOST='localhost', HTTP_IF_MATCH=order['etag'])
                    self.assertIn(response.status_code, (404, 405), getattr(response, 'data', response))
        # 旧候选清单路径不再有专用路由，只会落到详情路由并按无效编号拒绝。
        response = self.client.get(BASE + 'receipt-candidates/', HTTP_HOST='localhost')
        self.assertIn(response.status_code, (400, 404, 405), response.data)
        self.assertNotIn('total', response.data.get('data') or {})
        self.assertEqual(before, self.counts())

    def test_receipt_preview_only_serves_plans(self):
        order = self.write_plan(self.plan(), 'dispatch', self.dispatch_payload())
        batch = self.client.get(BASE + f"{order['dispatch_records'][0]['id']}/receipt-preview/", HTTP_HOST='localhost')
        self.assertEqual(batch.status_code, 404, batch.data)
        preview = self.client.get(BASE + f"{order['id']}/receipt-preview/", HTTP_HOST='localhost')
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertNotIn('receipt', preview.data['data'])
        self.assertTrue(preview.data['data']['can_receive'])


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class StandaloneRetirementGuardTests(PlanApiFixture, APITestCase):
    def order_row(self, **extra):
        return TubeOutsourcingOrder(order_number=f'RETIRE-{uuid.uuid4().hex[:8]}', schedule_product=self.schedule_product,
            product_line=self.product_line, bom=self.bom, craft=self.spray, source_kind='METAL',
            planned_dispatch_date=timezone.localdate(), expected_return_date=timezone.localdate(),
            client_request_id=uuid.uuid4(), request_payload_hash='retire-test', source_revision_hash='retire-test',
            created_by_employee=self.employee, updated_by_employee=self.employee, **extra)

    def test_service_refuses_to_create_order_without_plan(self):
        before = TubeOutsourcingOrder.objects.count()
        with self.assertRaises(ValidationError) as caught:
            create_tube_order(data={'source_kind': 'METAL', 'client_request_id': uuid.uuid4()}, request=None, plan=None)
        self.assertEqual(str(caught.exception.detail['is_plan']), STANDALONE_RETIRED_MESSAGE)
        self.assertEqual(TubeOutsourcingOrder.objects.count(), before)

    def test_database_rejects_order_that_is_neither_plan_nor_batch(self):
        with self.assertRaises(IntegrityError) as caught:
            with transaction.atomic():
                self.order_row().save()
        self.assertIn('tube_order_plan_or_batch', str(caught.exception))
        plan = self.order_row(is_plan=True)
        plan.save()
        self.order_row(plan=plan).save()
        self.assertEqual(TubeOutsourcingOrder.objects.filter(plan=plan, is_plan=False).count(), 1)

    def test_quality_queue_rejects_retired_final_receipt_source(self):
        values = dict(source_id=uuid.uuid4(), order_id=uuid.uuid4(), order_number='RETIRE-Q', craft=self.spray,
            craft_name=self.spray.name, receipt_date=timezone.localdate(), received_by=self.employee)
        with self.assertRaises(IntegrityError) as caught:
            with transaction.atomic():
                OutsourcingQualityReceipt.objects.create(source_kind='TUBE', receipt_number='RETIRE-R1', **values)
        self.assertIn('outs_quality_source_kind', str(caught.exception))
        OutsourcingQualityReceipt.objects.create(source_kind='PLAN', receipt_number='RETIRE-R2', **values)
        self.assertEqual(OutsourcingQualityReceipt.objects.filter(source_kind='PLAN').count(), 1)
