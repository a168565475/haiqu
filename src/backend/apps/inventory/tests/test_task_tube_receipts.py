"""整单管材只填一次，仓库确认时按实际产品来源落账。"""
import uuid
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft, Workshop
from ..models import InternalSemiFinishedReceipt, PublicStockMovement
from ..warehouse_workbench_internal import _receipt_lines
from .test_pending_receipt_deletion import DeletePermissionFixture
from .test_tube_d1_receipts import D1Fixture, URL


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True)
class TaskTubeReceiptTests(ScopedActorMixin, DeletePermissionFixture, D1Fixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.blue = self.make_shared_product()
        self.report((50, 50))
        self.scope = {'production_task_id': str(self.task.pk), 'plan_category': 'METAL'}

    def preview(self):
        response = self.client.get(URL + 'preview/', self.scope)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def payload(self, preview, quantity):
        return {**self.scope, 'request_id': str(uuid.uuid4()), 'receipt_date': str(self.today),
                'lines': [{'bom_line_id': preview['lines'][0]['bom_line_id'], 'quantity': quantity}]}

    def confirm(self, receipt):
        return self.client.post(f'{URL}{receipt.pk}/confirm/', {'zone_id': str(self.semi_zone.pk)}, format='json',
                                HTTP_IF_MATCH=f'"{receipt.source_revision_hash}"')

    def test_one_physical_row_one_pending_document_and_exact_stock_by_source(self):
        preview = self.preview()
        self.assertNotIn('schedule_product_id', preview)
        self.assertEqual(preview['order_quantity'], '200')
        self.assertEqual(preview['product_color'], '')
        row, = preview['lines']
        self.assertEqual([s['scheme_number'] for s in row['metal_processing']['schemes']], [self.scheme.scheme_number])
        self.assertEqual((row['required'], row['metal_processing']['issued'], row['can_receive']), ('400', '200', '150'))
        self.assertEqual([Decimal(op['quantity']) for op in row['metal_processing']['operations']], [150, 150])
        self.d1_post(self.payload(preview, '151'), expected=400, etag=preview['etag'])
        data = self.payload(preview, '130')
        created = self.d1_post(data, etag=preview['etag'])
        self.d1_post(data, expected=200, etag=preview['etag'])
        receipt = InternalSemiFinishedReceipt.objects.get()
        self.assertEqual(created.data['data']['receipt_id'], str(receipt.pk))
        self.assertEqual(receipt.status, 'PENDING')
        pending, = self.client.get(URL + 'pending/').data['data']['items']
        self.assertEqual(pending['production_task_id'], str(self.task.pk))
        self.assertNotIn('schedule_product_id', pending)
        self.assertEqual([Decimal(line['input_quantity']) for line in pending['lines']], [130])
        self.assertEqual(dict(receipt.lines.values_list('bom_line_id', 'quantity')),
                         {self.metal_bom_line.pk: 100, self.blue.metal_bom_line.pk: 30})
        stock = PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT')
        self.assertFalse(stock.exists())
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '20')
        self.assertEqual(self.blue.d1_preview()['lines'][0]['can_receive'], '20')
        self.d1_post(self.payload(preview, '1'), expected=412, etag=preview['etag'])
        for status in ['PENDING', 'CONFIRMED']:
            receipt.refresh_from_db()
            self.assertEqual(receipt.status, status)
            detail = self.client.get(f'{URL}{receipt.pk}/').data['data']
            self.assertEqual([Decimal(r['quantity']) for r in detail['lines']], [130])
            if status == 'CONFIRMED':
                self.assertEqual(Decimal(detail['source_detail']['received_after']), 130)
                self.assertEqual(Decimal(detail['source_detail']['required']), 400)
            self.assertEqual([Decimal(r['required']) for r in _receipt_lines(receipt, 'semi')], [130])
            page = self.client.get(URL, {'product_line_id': self.blue.product_line.pk}).data['data']
            self.assertEqual(page['total'], 1)
            self.assertEqual(Decimal(page['items'][0]['quantity']), 30)
            response = self.confirm(receipt)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['data']['replayed'], status == 'CONFIRMED')
        self.assertEqual(dict(stock.values_list('product_line_id', 'quantity')),
                         {self.product_line.pk: 100, self.blue.product_line.pk: 30})
        self.assertEqual(stock.count(), 2)
        self.assertEqual(stock.first().balance.quantity, 130)
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '20')

    def test_partial_receipts_keep_whole_group_progress_even_when_only_one_product_contributes(self):
        for before, quantity in [(0, 100), (100, 30)]:
            preview = self.preview()
            self.d1_post(self.payload(preview, quantity), etag=preview['etag'])
            receipt = InternalSemiFinishedReceipt.objects.get(status='PENDING')
            self.assertEqual(receipt.lines.count(), 1)
            response = self.confirm(receipt)
            self.assertEqual(response.status_code, 200, response.data)
            detail = self.client.get(f'{URL}{receipt.pk}/').data['data']
            progress = detail['lines'][0]['progress']
            self.assertEqual([Decimal(progress[key]) for key in
                              ('required', 'received_before', 'received_after', 'input_quantity')],
                             [400, before, before + quantity, quantity])
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '20')

    def test_powder_group_dispatch_spends_shared_output_before_another_product_can_receive(self):
        products = []
        for item in (self, self.blue):
            context = PlanApiFixture.plan_context(item)
            products.append({'schedule_product_id': str(item.schedule_product.pk), 'source_kind': 'METAL',
                'source_revision': context['source_revision'], 'lines': [{'component_identity': item.component,
                    'quantity': '200', 'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]})
        plan = self.post_order({'client_request_id': str(uuid.uuid4()), 'is_plan': True, 'products': products,
            'planned_dispatch_date': str(self.today), 'expected_return_date': str(self.today)}).data['data']
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '150')
        members = {row['product_line_id']: row['id'] for row in plan['sewing_products']}
        entries = []
        for item, count in [(self, 10), (self.blue, 90)]:
            entries.append({'plan_id': members[str(item.product_line.pk)], 'batches': [{'source_kind': 'METAL',
                'lines': [{'component_identity': item.component, 'factory_id': str(self.factory.pk), 'quantity': count}]}]})
        payload = {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(self.today), 'products': entries}
        before = PublicStockMovement.objects.count()
        PlanApiFixture.write_plan(self, plan, 'dispatch', payload)
        PlanApiFixture.write_plan(self, plan, 'dispatch', payload)
        self.assertEqual(PublicStockMovement.objects.count(), before)
        preview = self.preview()
        row, = preview['lines']
        self.assertEqual((row['metal_processing']['dispatched'], row['can_receive']), ('100', '50'))
        self.d1_post(self.payload(preview, 51), etag=preview['etag'], expected=400)
        self.d1_post(self.payload(preview, 50), etag=preview['etag'])
        self.assertEqual(self.confirm(InternalSemiFinishedReceipt.objects.get()).status_code, 200)
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '0')

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                       ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_mixed_schedule_requires_metal_access_and_warehouse_can_confirm_without_plan_access(self):
        sewing = Workshop.objects.get_or_create(name='车缝车间')[0]
        craft = Craft.objects.create(name='同单车缝', workshop=sewing, craft_type='INTERNAL', plan_category='SEWING')
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=craft,
            craft_type_snapshot='INTERNAL', craft_name_snapshot=craft.name, plan_category='SEWING')
        self.scoped_actor()
        self.grant('production_scheduling.view_productionschedule')
        self.grant('inventory.view_internalsemifinishedreceipt', 'WORKSHOP', [self.workshop])
        self.grant('inventory.add_internalsemifinishedreceipt', 'WORKSHOP', [sewing])
        preview = self.preview()
        data = self.payload(preview, '130')
        self.d1_post(data, expected=403, etag=preview['etag'])
        self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
        self.grant('inventory.add_internalsemifinishedreceipt', 'WORKSHOP', [self.workshop])
        self.d1_post(data, etag=preview['etag'])
        self.client.force_authenticate(self.warehouse_with_template())
        response = self.confirm(InternalSemiFinishedReceipt.objects.get())
        self.assertEqual(response.status_code, 200, response.data)

    def test_delete_releases_both_sources_but_not_a_consumed_request_id(self):
        preview = self.preview()
        data = self.payload(preview, 150)
        self.d1_post(data, etag=preview['etag'])
        receipt = InternalSemiFinishedReceipt.objects.get()
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '0')
        response = self.client.delete(f'{URL}{receipt.pk}/', HTTP_IF_MATCH=preview['etag'])
        self.assertEqual(response.status_code, 204)
        self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
        self.assertFalse(receipt.lines.exists())
        self.assertEqual(self.preview()['lines'][0]['can_receive'], '150')
        self.d1_post(data, expected=409, etag=preview['etag'])

    def test_second_source_changes_before_confirmation_rolls_back_whole_receipt(self):
        preview = self.preview()
        self.d1_post(self.payload(preview, '140'), etag=preview['etag'])
        receipt = InternalSemiFinishedReceipt.objects.get()
        self.blue.metal_bom_line.notes = '弯管加工已变更'
        self.blue.metal_bom_line.save(update_fields=['notes'])
        self.assertEqual(self.confirm(receipt).status_code, 412)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, 'PENDING')
        self.assertFalse(receipt.lines.filter(stock_movement__isnull=False).exists())
        self.assertFalse(PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT').exists())

    def test_distinct_processing_and_wrong_scope(self):
        self.blue.metal_bom_line.notes = '弯管'
        self.blue.metal_bom_line.save(update_fields=['notes'])
        preview = self.preview()
        self.assertEqual(len(preview['lines']), 2)
        for params in ({'plan_category': 'CUTTING'}, {'plan_category': 'SEWING'},
                       {'schedule_product_id': str(self.schedule_product.pk)}):
            self.assertEqual(self.client.get(URL + 'preview/', {**self.scope, **params}).status_code, 400)
        self.assertEqual(self.client.get(URL + 'preview/', {**self.scope, 'production_task_id': uuid.uuid4()}).status_code, 404)
        data = self.payload(preview, 10)
        data['lines'][0]['bom_line_id'] = str(self.metal_bom_line.pk)
        self.d1_post(data, expected=400, etag=preview['etag'])
