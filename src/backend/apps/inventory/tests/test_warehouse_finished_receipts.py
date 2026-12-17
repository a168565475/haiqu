"""仓库实收和装配申请共用订单数量，报工及工资仍由车间维护。"""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.organizations.models import EmployeeOrganizationAssignment, EmployeeRoleAssignment, OrganizationUnit
from apps.workshop_reporting.models import WorkReport, WorkReportLine, WorkshopPlanExecution

from ..models import AssemblyReceiptSource, FinishedGoodsReceipt, WarehouseLocation
from .assembly_reporting_fixture import seed_reported_assembly
from .test_assembly_receipts import AssemblyFixture
from .test_pending_receipt_deletion import DeletePermissionFixture


ROOT = '/api/v1/assembly-finished-receipts/'
DIRECT = 'inventory.direct_finishedgoodsreceipt'
CONFIRM = 'inventory.confirm_finishedgoodsreceipt'


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class WarehouseFinishedReceiptTests(AssemblyFixture, ScopedActorMixin, DeletePermissionFixture, APITestCase):
    def setUp(self):
        self.prepare(quantity=100, tolerance='10')
        self.report = WorkReport.objects.get(scheme=self.assembly_scheme)
        self.report.lines.update(quantity=80, amount=80)
        self.report.total_amount = 80
        self.report.save(update_fields=['total_amount'])
        WarehouseLocation.objects.filter(pk=self.location_id).update(capacity_box_slots=11)
        self.scoped_actor()
        self.assign_role(self.scope_employee, 'WAREHOUSE_KEEPER')
        self.grant('inventory.view_finishedgoodsreceipt')

    def allow_direct(self):
        self.grant(CONFIRM)
        self.grant(DIRECT)

    def warehouse_preview(self):
        response = self.client.get(ROOT + 'warehouse-preview/', {
            'schedule_product_id': self.plan.pk, 'include_task': True,
        })
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['ETag'], response.data['data']['etag'])
        return response.data['data']

    def batch(self, quantity=100):
        return {'request_id': str(uuid4()), 'schedule_product_id': str(self.plan.pk),
                'receipt_date': str(timezone.localdate()), 'lines': [{
                    'schedule_product_id': str(self.plan.pk), 'received_quantity': quantity,
                    'location_id': self.location_id, 'quantity_per_box': 10,
                }]}

    def receive(self, data, etag, status=201):
        response = self.client.post(ROOT + 'warehouse-batch/', data, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def test_no_schedule_grant_can_receive_above_report_and_ship_without_creating_wages(self):
        self.allow_direct()
        self.assertEqual(self.client.get('/api/v1/production-schedules/').status_code, 403)
        self.assertEqual(self.client.get(ROOT + 'preview/', {'schedule_product_id': self.plan.pk}).status_code, 403)
        candidates = self.client.get(ROOT + 'warehouse-candidates/', {'q': self.task.task_number, 'page_by': 'task'})
        self.assertEqual(candidates.status_code, 200, candidates.data)
        candidate, = candidates.data['data']['items']
        self.assertEqual(candidate['id'], str(self.plan.pk))
        preview = self.warehouse_preview()
        self.assertEqual(preview['remaining_receivable'], 110)
        self.receive(self.batch(111), preview['etag'], 400)
        body = self.batch(105)
        result = self.receive(body, preview['etag'])['data']
        item, = result['items']
        self.assertEqual(item['status'], 'CONFIRMED')
        receipt = FinishedGoodsReceipt.objects.get(pk=item['id'])
        self.assertTrue(receipt.assembly_source.snapshot['warehouse_direct'])
        self.assertEqual((receipt.submitted_by_employee, receipt.confirmed_by_employee),
                         (self.scope_employee, self.scope_employee))
        self.assertEqual((receipt.remaining_quantity, receipt.box_count, receipt.tail_quantity,
                          receipt.remaining_box_slots), (105, 10, 5, 11))
        self.assertEqual((receipt.actual_color, str(receipt.location_id)),
                         (self.line.color_name_snapshot, str(self.location_id)))
        self.assertFalse(WorkshopPlanExecution.objects.filter(schedule_product=self.plan).exists())
        self.assertEqual(list(WorkReportLine.objects.values_list('quantity', 'amount')), [(80, 80)])
        self.assertEqual(WorkReport.objects.get().total_amount, 80)
        records = '/api/v1/finished-goods-records/'
        row, = self.client.get(records, {'warehouse_history': True, 'source': 'WAREHOUSE_DIRECT'}).data['data']['items']
        self.assertEqual((row['id'], row['source_type_display']), (item['id'], '仓库直入'))
        self.assertEqual(self.client.get(records, {'warehouse_history': True, 'source': 'ASSEMBLY'}).data['data']['total'], 0)
        self.assertEqual(self.client.get(records, {'source': 'ASSEMBLY'}).data['data']['total'], 1)

        self.grant('inventory.add_finishedgoodsoutbound')
        department, _ = OrganizationUnit.objects.get_or_create(
            unit_code='DEPT_WAREHOUSE', defaults={'unit_name': '测试仓库部门'})
        EmployeeOrganizationAssignment.objects.create(employee=self.scope_employee, organization_unit=department,
                                                       effective_from=timezone.now() - timedelta(days=1))
        shipped = self.client.post('/api/v1/finished-goods-inventory/outbounds/', {
            'responsible_employee_id': str(self.scope_employee.pk), 'shipment_date': str(timezone.localdate()),
            'items': [{'receipt_id': item['id'], 'expected_remaining_quantity': 105,
                       'outbound_quantity': 35, 'quantity_per_box': 10}],
        }, format='json')
        self.assertEqual(shipped.status_code, 201, shipped.data)
        replay = self.receive(body, preview['etag'], 200)['data']
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['items'], result['items'])
        self.assertEqual(FinishedGoodsReceipt.objects.count(), 1)
        receipt.refresh_from_db()
        self.assertEqual((receipt.remaining_quantity, receipt.remaining_box_slots), (70, 7))
        self.assertEqual(self.warehouse_preview()['remaining_receivable'], 5)
        self.receive(self.batch(1), preview['etag'], 412)

    def test_assembly_pending_blocks_same_product_and_warehouse_only_confirms_original(self):
        self.allow_direct()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.preview()['remaining_receivable'], 80)
        self.assertEqual(self.post(self.payload(received_quantity=81)).status_code, 400)
        pending = self.post(self.payload(received_quantity=30, quantity_per_box=10))
        self.assertEqual(pending.status_code, 201, pending.data)
        self.client.force_authenticate(self.scope_user)
        preview = self.warehouse_preview()
        self.assertTrue(preview['pending_receipt'])
        self.assertEqual(preview['remaining_receivable'], 0)
        self.receive(self.batch(30), preview['etag'], 409)
        self.assertEqual(FinishedGoodsReceipt.objects.get().remaining_quantity, 0)
        records = self.client.get('/api/v1/finished-goods-records/', {
            'production_task_id': preview['production_task_id'], 'status': 'PENDING',
        })
        self.assertEqual(records.status_code, 200, records.data)
        row, = records.data['data']['items']
        self.assertEqual(str(row['id']), pending.data['data']['id'])
        confirmed = self.client.post(f"{ROOT}{row['id']}/confirm/", {
            'location_id': self.location_id, 'quantity_per_box': 10,
        }, format='json', HTTP_IF_MATCH=row['etag'])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(self.warehouse_preview()['remaining_receivable'], 80)
        self.assertEqual(FinishedGoodsReceipt.objects.get().remaining_quantity, 30)

    def test_partial_reporting_after_warehouse_receipt_never_books_stock_again(self):
        self.allow_direct()
        self.receive(self.batch(100), self.warehouse_preview()['etag'])
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label='workshop_reporting'))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        report_line = self.report.lines.get()
        url = f'/api/v1/workshop-reporting/work-reports/{self.report.pk}/'
        original = self.client.get(url)
        self.assertEqual(original.status_code, 200, original.data)
        changed = self.client.patch(url, {
            'production_date': str(timezone.localdate()), 'schedule_product_id': str(self.plan.pk),
            'scheme_id': str(self.assembly_scheme.pk), 'scheme_revision': self.assembly_scheme.revision,
            'lines': [{'scheme_line_id': str(report_line.scheme_line_id), 'quantity': '90',
                       'workshop_employee_id': str(report_line.workshop_employee_id), 'production_line': 1}],
        }, format='json', HTTP_IF_MATCH=original['ETag'])
        self.assertEqual(changed.status_code, 200, changed.data)
        self.report.refresh_from_db()
        self.assertEqual((self.report.lines.get().quantity, self.report.total_amount), (90, 90))
        self.assertEqual(FinishedGoodsReceipt.objects.get().remaining_quantity, 100)
        self.assertEqual(self.preview()['remaining_receivable'], 0)

    def test_receipt_needs_both_permissions_and_replay_belongs_to_original_employee(self):
        confirm = self.grant(CONFIRM)
        self.assertEqual(self.client.get(ROOT + 'warehouse-candidates/').status_code, 403)
        self.receive(self.batch(), '"old"', 403)
        self.scope_employee.role_assignments.filter(role_profile=confirm.role).delete()
        self.grant(DIRECT)
        self.receive(self.batch(), '"old"', 403)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        self.grant(CONFIRM)
        preview, body = self.warehouse_preview(), self.batch()
        self.receive(body, preview['etag'])
        changed = dict(body, lines=[dict(body['lines'][0], received_quantity=90)])
        self.receive(changed, preview['etag'], 409)
        for assignment in self.scope_employee.role_assignments.all():
            EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=assignment.role_profile,
                                                  effective_from=timezone.now())
        self.client.force_authenticate(self.user)
        self.warehouse_preview()
        other = self.client.post(ROOT + 'warehouse-batch/', body, format='json', HTTP_IF_MATCH=preview['etag'])
        self.assertIn(other.status_code, (403, 404, 409), other.data)
        self.assertEqual(FinishedGoodsReceipt.objects.get().remaining_quantity, 100)

    def test_multi_color_capacity_failure_rolls_back_even_the_first_line(self):
        second = type(self.line).objects.get(pk=self.line.pk)
        second.pk, second.line_number, second.color_name_snapshot = uuid4(), 2, '沙色'
        second.save(force_insert=True)
        plan = seed_reported_assembly(second, self.employee, quantity=0).schedule_product
        self.allow_direct()
        preview = self.warehouse_preview()
        other, = preview['other_products']
        self.assertEqual((other['schedule_product_id'], other['remaining_receivable']), (str(plan.pk), 110))
        body = self.batch(60)
        body['lines'].append(dict(body['lines'][0], schedule_product_id=str(plan.pk)))
        self.receive(body, preview['etag'], 400)
        self.assertFalse(FinishedGoodsReceipt.objects.exists())
        self.assertFalse(AssemblyReceiptSource.objects.exists())
        body['lines'][1]['received_quantity'] = 50
        self.receive(body, preview['etag'])
        self.assertCountEqual(FinishedGoodsReceipt.objects.values_list('actual_color', 'remaining_quantity'),
                              [(self.line.color_name_snapshot, 60), ('沙色', 50)])
