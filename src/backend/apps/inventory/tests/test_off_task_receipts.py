"""不在生产任务单里的成品：直接入库、按原单号汇总和出库、填错删除。"""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeOrganizationAssignment, OrganizationUnit
from apps.product_catalog.models import ProductCatalog, ProductCatalogCategory, ProductCatalogColor, ProductCatalogName

from ..models import FinishedGoodsReceipt, WarehouseLocation
from .finished_receipt_fixture import historical_finished_receipt
from .test_assembly_receipts import AssemblyFixture
from .test_pending_receipt_deletion import DeletePermissionFixture

ROOT = '/api/v1/off-task-finished-receipts/'
STOCK = '/api/v1/finished-goods-inventory/'
RECORDS = '/api/v1/finished-goods-records/'


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class OffTaskReceiptTests(AssemblyFixture, ScopedActorMixin, DeletePermissionFixture, APITestCase):
    def setUp(self):
        self.prepare(quantity=100, tolerance='10')
        WarehouseLocation.objects.filter(pk=self.location_id).update(capacity_box_slots=None)
        self.scoped_actor()
        self.assign_role(self.scope_employee, 'WAREHOUSE_KEEPER')
        for name in ('view_finishedgoodsreceipt', 'confirm_finishedgoodsreceipt', 'direct_finishedgoodsreceipt',
                     'delete_finishedgoodsreceipt', 'add_finishedgoodsoutbound', 'view_finishedgoodsoutbound'):
            self.grant('inventory.' + name)
        department, _ = OrganizationUnit.objects.get_or_create(
            unit_code='DEPT_WAREHOUSE', defaults={'unit_name': '测试仓库部门'})
        EmployeeOrganizationAssignment.objects.create(employee=self.scope_employee, organization_unit=department,
                                                      effective_from=timezone.now() - timedelta(days=1))

    def row(self, **changes):
        return {'order_number': 'old-001', 'product_name': '沙滩椅', 'specification': '60*50', 'actual_color': '藏青',
                'unit_id': str(self.line.unit_id), 'received_quantity': 25, 'quantity_per_box': 10,
                'location_id': str(self.location_id), **changes}

    def body(self, *rows, **changes):
        return {'request_id': str(uuid4()), 'receipt_date': str(timezone.localdate() - timedelta(days=3)),
                'lines': list(rows) or [self.row()], **changes}

    def receive(self, body, status=201):
        response = self.client.post(ROOT, body, format='json')
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def stock(self, **params):
        return self.client.get(STOCK, {'page_by': 'task', 'exclude_sample': True, **params}).data

    def ship(self, receipts, quantity=5):
        return self.client.post(STOCK + 'outbounds/', {
            'responsible_employee_id': str(self.scope_employee.pk), 'shipment_date': str(timezone.localdate()),
            'items': [{'receipt_id': str(row.pk), 'expected_remaining_quantity': row.remaining_quantity,
                       'outbound_quantity': quantity, 'quantity_per_box': 5} for row in receipts]}, format='json')

    def test_receives_several_rows_into_stock_grouped_by_old_order(self):
        result = self.receive(self.body(self.row(), self.row(actual_color='深灰', received_quantity=5),
                                        self.row(order_number='OLD-002', quantity_per_box=None)))['data']
        self.assertEqual([item['status'] for item in result['items']], ['CONFIRMED'] * 3)
        receipt = FinishedGoodsReceipt.objects.get(pk=result['items'][0]['id'])
        self.assertIsNone(receipt.production_task_product_id)
        self.assertEqual((receipt.source_type, receipt.task_number_snapshot, receipt.remaining_quantity,
                          receipt.box_count, receipt.tail_quantity, receipt.remaining_box_slots),
                         ('OFF_TASK', 'OLD-001', 25, 2, 5, 3))
        stock = self.stock()
        self.assertEqual(stock['count'], 2)
        first = next(row for row in stock['results'] if row['task_number'] == 'OLD-001')
        self.assertEqual((first['inventory_quantity'], len(first['products']), first['batch_count']), (30, 2, 2))
        self.assertEqual((first['production_task_id'], first['off_task']), (None, True))
        self.assertEqual(self.stock(q='old-002')['count'], 1)

    def test_records_show_source_date_and_one_row_per_old_order(self):
        body = self.body(self.row(), self.row(actual_color='深灰'), self.row(order_number='OLD-002'))
        self.receive(body)
        data = self.client.get(RECORDS, {'source': 'OFF_TASK', 'warehouse_history': True,
                                         'group_by_submission': True}).data['data']
        self.assertEqual(data['total'], 2)
        merged = next(row for row in data['items'] if row.get('batch_items'))
        self.assertEqual((merged['task_number_snapshot'], len(merged['batch_items']), merged['received_quantity']),
                         ('OLD-001', 2, 50))
        self.assertEqual((merged['source_type_display'], merged['receipt_date']), ('不在任务单里', body['receipt_date']))
        self.assertTrue(all(row['can_delete'] for row in merged['batch_items']))

    def test_retry_returns_the_original_and_changed_content_is_refused(self):
        body = self.body(self.row(), self.row(order_number='OLD-002'))
        first = self.receive(body)['data']
        again = self.receive(body, 200)['data']
        self.assertTrue(again['replayed'])
        self.assertEqual([i['id'] for i in again['items']], [i['id'] for i in first['items']])
        self.assertEqual(FinishedGoodsReceipt.objects.count(), 2)
        self.receive({**body, 'lines': [self.row(received_quantity=9)]}, 409)

    def test_number_of_an_open_task_must_use_the_task(self):
        data = self.receive(self.body(self.row(order_number=self.task.task_number.lower())), 400)
        self.assertIn('生产任务单', str(data))
        self.receive(self.body(self.row(), self.row(order_number=self.task.order_number)), 400)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        type(self.task).objects.filter(pk=self.task.pk).update(status='COMPLETED')
        self.receive(self.body(self.row(order_number=self.task.task_number)))

    def test_one_bad_row_saves_nothing_and_blank_required_fields_are_refused(self):
        self.receive(self.body(self.row(), self.row(location_id=str(uuid4()))), 400)
        for change in ({'order_number': '  '}, {'product_name': ' '}, {'received_quantity': 0}, {'quantity_per_box': 0}):
            self.receive(self.body(self.row(**change)), 400)
        self.receive(self.body(receipt_date=str(timezone.localdate() + timedelta(days=1))), 400)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        WarehouseLocation.objects.filter(pk=self.location_id).update(capacity_box_slots=4)
        self.receive(self.body(self.row(), self.row()), 400)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())

    def test_ships_one_old_order_and_never_mixes_with_others(self):
        self.receive(self.body(self.row(), self.row(actual_color='深灰'), self.row(order_number='OLD-002')))
        first, second = FinishedGoodsReceipt.objects.filter(task_number_snapshot='OLD-001').order_by('receipt_number')
        other = FinishedGoodsReceipt.objects.get(task_number_snapshot='OLD-002')
        task = historical_finished_receipt(product_line=self.line, actor=self.employee, location_id=self.location_id)
        self.assertEqual(self.ship([first, other]).status_code, 400)
        self.assertEqual(self.ship([first, task]).status_code, 400)
        shipped = self.ship([first, second])
        self.assertEqual(shipped.status_code, 201, shipped.data)
        self.assertEqual({line['task_number_snapshot'] for line in shipped.data['data']['lines']}, {'OLD-001'})
        first.refresh_from_db()
        self.assertEqual(first.remaining_quantity, 20)
        self.assertEqual(self.client.get(STOCK + 'outbounds/', {'q': 'OLD-001'}).data['data']['total'], 1)

    def delete(self, receipt):
        etag = self.client.get(f'{RECORDS}{receipt.pk}/').data['data']['etag']
        return self.client.delete(f'{ROOT}{receipt.pk}/', HTTP_IF_MATCH=etag)

    def test_wrong_entry_can_be_deleted_until_it_ships(self):
        body = self.body(self.row(), self.row(actual_color='深灰'))
        self.receive(body)
        first, second = FinishedGoodsReceipt.objects.order_by('receipt_number')
        self.assertEqual(self.ship([first]).status_code, 201)
        self.assertFalse(self.client.get(f'{RECORDS}{first.pk}/').data['data']['can_delete'])
        self.assertEqual(self.delete(first).status_code, 409)
        self.assertEqual(self.client.delete(f'{ROOT}{second.pk}/', HTTP_IF_MATCH='"old"').status_code, 412)
        self.assertEqual(self.delete(second).status_code, 204)
        self.assertEqual(FinishedGoodsReceipt.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(object_id=second.pk, action='DELETED').exists())

    def test_fully_deleted_request_cannot_come_back_by_retry(self):
        body = self.body()
        self.receive(body)
        self.assertEqual(self.delete(FinishedGoodsReceipt.objects.get()).status_code, 204)
        self.receive(body, 409)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())

    def test_task_receipts_cannot_be_deleted_here(self):
        receipt = historical_finished_receipt(product_line=self.line, actor=self.employee, location_id=self.location_id)
        self.assertEqual(self.client.delete(f'{ROOT}{receipt.pk}/', HTTP_IF_MATCH='"x"').status_code, 404)

    def test_requires_the_direct_permission(self):
        self.scope_employee.role_assignments.all().delete()
        self.grant('inventory.view_finishedgoodsreceipt')
        self.grant('inventory.confirm_finishedgoodsreceipt')
        self.receive(self.body(), 403)
        self.assertEqual(self.client.get(ROOT + 'options/').status_code, 403)

    def test_options_list_products_and_catalog_choice_fills_codes(self):
        name = ProductCatalogName.objects.create(category=ProductCatalogCategory.objects.create(name='椅子'), name='沙滩椅')
        product = ProductCatalog.objects.create(name=name, product_code='HT-1', item_number='A9', specification='60*50',
                                                unit=self.line.unit.unit_name)
        ProductCatalogColor.objects.create(product=product, value='藏青')
        data = self.client.get(ROOT + 'options/').data['data']
        option = next(row for row in data['products'] if row['id'] == str(product.pk))
        self.assertEqual((option['name'], option['unit_id'], option['colors']), ('沙滩椅', str(self.line.unit_id), ['藏青']))
        self.assertTrue(option['pinyin'])
        self.assertIn(str(self.line.unit_id), {row['id'] for row in data['units']})
        self.receive(self.body(self.row(product_catalog_id=str(product.pk))))
        receipt = FinishedGoodsReceipt.objects.get()
        self.assertEqual((receipt.product_code_snapshot, receipt.item_number_snapshot, receipt.category_snapshot),
                         ('HT-1', 'A9', '椅子'))
