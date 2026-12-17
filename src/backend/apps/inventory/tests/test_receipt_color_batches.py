from copy import copy
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.organizations.models import Employee, EmployeeOrganizationAssignment, OrganizationUnit
from .. import warehouse_workbench_internal as board
from ..models import (FinishedGoodsReceipt, FinishedGoodsOutbound, InternalSemiFinishedReceipt, PublicStockMovement,
                      WarehouseZone, WarehouseLocation)
from .finished_receipt_fixture import historical_finished_receipt
from .test_assembly_receipts import AssemblyTaskReceiptFixture
from .test_part_flow_receipts import PartFlowReceiptFixture


def duplicate(source, **values):
    obj = copy(source)
    obj.pk = uuid4()
    for name, value in values.items():
        setattr(obj, name, value)
    obj.save(force_insert=True)
    return obj


class ConfirmBatchMixin:
    def confirm_batch(self, items, status=200):
        result = self.client.post(self.url + 'confirm-batch/', {'items': items},
                                  format='json', HTTP_IF_MATCH=items[0]['etag'])
        self.assertEqual(result.status_code, status, result.data)
        return result.data['data'] if status == 200 else result.data


class SemiColorBatchFixture(PartFlowReceiptFixture):
    def setUp(self):
        super().setUp()
        self.product_line.color_name_snapshot = '藏青'
        self.product_line.save(update_fields=['color_name_snapshot'])
        self.other = duplicate(self.product_line, line_number=2, color_name_snapshot='深灰')
        self.second = duplicate(self.schedule_product, product_line=self.other, line_number=2)
        for plan in (self.schedule_product, self.second):
            plan.product_snapshot = {**plan.product_snapshot, 'color_name': plan.product_line.color_name_snapshot}
            plan.save(update_fields=['product_snapshot'])
        for link in self.schedule_product.crafts.all():
            duplicate(link, schedule_product=self.second)
        bom = duplicate(self.bom, product_line=self.other, bom_number='BOM-COLOR-2', product_color_name_snapshot='深灰')
        fabric = duplicate(self.fabric, section=duplicate(self.fabric.section, bom=bom), component_identity=uuid4(),
                           raw_values={**self.fabric.raw_values, 'fabric_color_name': '深灰'})
        section = duplicate(self.part.section, bom=bom)
        self.other_part = duplicate(self.part, section=section, component_identity=uuid4())
        self.other_piece = duplicate(self.parts[0], section=section, parent_part=self.other_part,
                                     fabric_source_line=fabric, component_identity=uuid4())
        self.zone2 = WarehouseZone.objects.create(warehouse=self.cutting_zone.warehouse, zone_name='二楼')

    def color_payload(self, category='CUTTING'):
        first = self.preview(category)
        response = self.client.get(self.url + 'preview/', {'schedule_product_id': self.second.pk,
                                                           'plan_category': category})
        self.assertEqual(response.status_code, 200, response.data)
        line, second = (self.parts[0], self.other_piece) if category == 'CUTTING' else (self.part, self.other_part)
        return dict(request_id=str(uuid4()), schedule_product_id=str(self.schedule_product.pk),
                    receipt_date=str(timezone.localdate()), plan_category=category, remark='两色交仓',
                    lines=[dict(bom_line_id=str(line.pk), quantity='12')],
                    other_products=[dict(schedule_product_id=str(self.second.pk), etag=response['ETag'],
                                         lines=[dict(bom_line_id=str(second.pk), quantity='15')])]), first['etag']


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True)
class SemiColorBatchTests(ConfirmBatchMixin, SemiColorBatchFixture, APITestCase):
    def send(self, payload, etag, status=201):
        response = self.client.post(self.url + 'batch/', payload, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, status, response.data)
        return response.data.get('data')

    def test_cutting_group_before_paging_and_zones_credit_once(self):
        payload, tag = self.color_payload()
        saved = self.send(payload, tag)
        self.assertTrue(self.send(payload, tag, 200)['replayed'])
        self.assertEqual(InternalSemiFinishedReceipt.objects.count(), 2)
        self.assertFalse(PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT').exists())
        second = saved['items'][1]
        for path, query in [('', {}), ('', {'search': second['receipt_number']}),
                            ('', {'product_line_id': self.other.pk}), ('pending/', {})]:
            rows = self.client.get(self.url + path, {'page_size': 1, **query}).data['data']
            self.assertEqual(rows['total'], 1)
            group, = rows['items']
            self.assertFalse(group['can_delete'])
            self.assertEqual(Decimal(group['quantity']), 27)
            self.assertEqual([r['product_color'] for r in group['batch_items']], ['藏青', '深灰'])
        detail = self.client.get(self.url + second['receipt_id'] + '/').data['data']
        self.assertCountEqual([r['product_color'] for r in detail['lines']], ['藏青', '深灰'])
        request = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        counts, rows = board.receipt_page(request, 'PENDING', 0, 1)
        self.assertEqual(counts['semi'], 1)
        self.assertEqual(len(rows), 1)
        document = board.detail(request, 'inbound', 'semi', second['receipt_id'])
        self.assertEqual([Decimal(r['required']) for r in document['lines']], [12, 15])
        self.assertIn('深灰', document['lines'][1]['name'])
        items = [dict(id=row['id'], etag=row['etag'], zone_id=str(zone.pk))
                 for row, zone in zip(detail['batch_items'], [self.cutting_zone, self.zone2])]
        self.confirm_batch([items[0], dict(items[1], zone_id=str(self.semi_zone.pk))], 400)
        self.confirm_batch([items[0], dict(items[1], etag='"old"')], 412)
        self.assertEqual(InternalSemiFinishedReceipt.objects.filter(status='PENDING').count(), 2)
        self.assertFalse(PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT').exists())
        self.assertFalse(self.confirm_batch(items)['replayed'])
        self.assertTrue(self.confirm_batch(items)['replayed'])
        self.confirm_batch([items[0], dict(items[1], zone_id=str(self.cutting_zone.pk))], 409)
        self.assertCountEqual(PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT')
            .values_list('product_line_id', 'balance__zone_id', 'quantity'), [
                (self.product_line.pk, self.cutting_zone.pk, 12), (self.other.pk, self.zone2.pk, 15)])
        self.assertTrue(self.send(payload, tag, 200)['replayed'])

    def test_confirmed_history_contains_both_colors_by_voucher_and_original_movement(self):
        for category in ('CUTTING', 'SEWING', 'SEWING'):
            saved = self.send(*self.color_payload(category))
            ids = [r['receipt_id'] for r in saved['items']]
            zones = [self.cutting_zone, self.zone2] if category == 'CUTTING' else [self.semi_zone] * 2
            pending = self.client.get(self.url + ids[1] + '/').data['data']
            self.confirm_batch([dict(id=r['id'], etag=r['etag'], zone_id=str(zone.pk))
                                for r, zone in zip(pending['batch_items'], zones)])
            number = saved['items'][1]['receipt_number']
            page = self.client.get(self.url, {'page_size': 1, 'search': number}).data['data']
            self.assertEqual(page['total'], 1)
            row, = page['items']
            self.assertEqual(Decimal(row['quantity']), 27)
            self.assertEqual([r['id'] for r in row['batch_items']], ids)
            movement = PublicStockMovement.objects.get(source_type='INTERNAL_SEMI_RECEIPT', source_id=ids[1])
            for key in (ids[0], ids[1], str(movement.pk)):
                detail = self.client.get(self.url + key + '/').data['data']
                self.assertEqual([r['zone'] for r in detail['batch_items']], [z.zone_name for z in zones])
                self.assertEqual([r['product_color'] for r in detail['lines']], ['藏青', '深灰'])
                self.assertEqual([Decimal(r['quantity']) for r in detail['lines']], [12, 15])
                self.assertTrue(all('progress' in r for r in detail['lines']))
                self.assertNotIn('zones', detail)
        for filters in ({'search': '深灰'}, {'product_line_id': self.other.pk}, {}):
            data = self.client.get(self.url, {'page_size': 1, **filters}).data['data']
            self.assertEqual(data['total'], 3)
            self.assertEqual(len(data['items'][0]['batch_items']), 2)
        req = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        totals, _ = board.receipt_page(req, 'CONFIRMED', 0, 1)
        self.assertEqual(totals['semi'], 3)
        self.assertEqual(len(board.detail(req, 'inbound', 'semi', ids[1])['lines']), 2)

    def test_sewing_two_batches_same_day_separate_and_no_cross_confirmation(self):
        requests = [self.send(*self.color_payload('SEWING')) for _ in range(2)]
        result = self.client.get(self.url, {'page_size': 1}).data['data']
        self.assertEqual(result['total'], 2)
        items = []
        for saved in requests:
            group = self.client.get(self.url + saved['items'][0]['receipt_id'] + '/').data['data']
            self.assertEqual(group['unit'], '个')
            self.assertEqual([line['attributes']['part_name'] for line in group['lines']], ['床面', '床面'])
            items.append([dict(id=r['id'], etag=r['etag'], zone_id=str(self.semi_zone.pk))
                          for r in group['batch_items']])
        self.confirm_batch([items[0][0], items[1][1]], 404)
        self.confirm_batch([items[0][0], items[0][0]], 400)
        self.confirm_batch(items[0])
        self.assertEqual(InternalSemiFinishedReceipt.objects.filter(status='PENDING').count(), 2)
        self.assertEqual(PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT').count(), 2)

    def test_invalid_second_color_and_changed_retry_never_partially_save(self):
        payload, tag = self.color_payload()
        second, = payload['other_products']
        for change, status in [
            ({'etag': '"stale"'}, 412), ({'schedule_product_id': payload['schedule_product_id']}, 400),
            ({'lines': payload['lines']}, 400),
            ({'lines': [dict(second['lines'][0], quantity='99999')]}, 400),
        ]:
            self.send(dict(payload, other_products=[dict(second, **change)]), tag, status)
            self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
        self.send(payload, tag)
        self.send(dict(payload, remark='不同内容'), tag, 409)
        self.assertEqual(InternalSemiFinishedReceipt.objects.count(), 2)

    def test_batch_requires_confirmation_grant(self):
        payload, etag = self.color_payload()
        self.send(payload, etag)
        group = self.client.get(self.url).data['data']['items'][0]
        items = [dict(id=row['id'], etag=row['etag'], zone_id=str(self.cutting_zone.pk))
                 for row in group['batch_items']]
        viewer = get_user_model().objects.create_user(username='semi-batch-viewer')
        employee = Employee.objects.create(user=viewer, employee_code='BATCH-VIEWER', display_name='仅查看')
        self.task.followers.add(employee)
        viewer.user_permissions.add(Permission.objects.get(codename='view_internalsemifinishedreceipt'))
        self.client.force_authenticate(viewer)
        self.assertTrue(viewer.has_perm('inventory.view_internalsemifinishedreceipt'))
        self.assertFalse(viewer.has_perm('inventory.confirm_internalsemifinishedreceipt'))
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.send(dict(payload, request_id=str(uuid4())), etag, 403)
        self.confirm_batch(items, 403)
        self.assertEqual(InternalSemiFinishedReceipt.objects.filter(status='PENDING').count(), 2)


class FinishedColorBatchTests(ConfirmBatchMixin, ScopedActorMixin, AssemblyTaskReceiptFixture, APITestCase):
    url = AssemblyTaskReceiptFixture.base
    records = '/api/v1/finished-goods-records/'
    stock = '/api/v1/finished-goods-inventory/'

    def pending(self, **filters):
        result = self.client.get(self.records, dict(status='PENDING', group_pending=True, page_size=1, **filters))
        self.assertEqual(result.status_code, 200, result.data)
        return result.data['data']

    def create_group(self):
        saved = self.submit_batch(self.batch, self.task_preview()['etag'])
        self.assertEqual(saved.status_code, 201, saved.data)
        group, = self.pending(q=saved.data['data']['items'][1]['receipt_number'])['items']
        self.assertEqual(group['received_quantity'], 7)
        self.assertEqual([r['actual_color'] for r in group['batch_items']], ['炭黑色', '深灰'])
        return [dict(id=r['id'], etag=r['etag'], location_id=str(self.location_id), quantity_per_box=3)
                for r in group['batch_items']]

    def test_locations_capacity_and_stale_versions_all_or_nothing(self):
        items = self.create_group()
        self.assertEqual(self.pending()['total'], 1)
        for query in ({'product_line_id': self.line.pk}, {'schedule_product_id': self.second.pk}):
            group, = self.pending(**query)['items']
            self.assertEqual([row['id'] for row in group['batch_items']], [item['id'] for item in items])
        request = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        counts, rows = board.receipt_page(request, 'PENDING', 0, 1)
        self.assertEqual(counts['finished'], 1)
        self.assertEqual(len(rows), 1)
        document = board.detail(request, 'inbound', 'finished', items[1]['id'])
        self.assertCountEqual([int(r['required']) for r in document['lines']], [3, 4])
        failure = self.confirm_batch(items, 400)
        self.assertIn('本批需 3 个箱位，剩余 2 个', str(failure))
        self.confirm_batch([items[0], dict(items[1], etag='"stale"')], 412)
        self.assertEqual(FinishedGoodsReceipt.objects.filter(status='PENDING', remaining_quantity=0).count(), 2)
        other = WarehouseLocation.objects.create(zone_id=self.zone_id, location_number='A1-1-2', capacity_box_slots=2)
        items[1]['location_id'] = str(other.pk)
        self.confirm_batch([items[0], dict(items[1], quantity_per_box=1)], 400)
        self.assertEqual(FinishedGoodsReceipt.objects.filter(status='PENDING', remaining_quantity=0).count(), 2)
        self.assertFalse(self.confirm_batch(items)['replayed'])
        self.assertTrue(self.confirm_batch(items)['replayed'])
        self.assertEqual(self.pending()['total'], 0)
        self.assertCountEqual(FinishedGoodsReceipt.objects.values_list('actual_color', 'remaining_quantity',
            'location__location_number'), [('炭黑色', 3, 'A1-1-1'), ('深灰', 4, 'A1-1-2')])
        self.confirm_batch([items[0], dict(items[1], quantity_per_box=1)], 409)

    def receive_two_colors(self):
        items = self.create_group()
        zone = WarehouseZone.objects.create(warehouse_id=self.warehouse_id, zone_name='二楼')
        second = WarehouseLocation.objects.create(zone=zone, location_number='B1-1-1', capacity_box_slots=5)
        items[1]['location_id'] = str(second.pk)
        self.confirm_batch(items)
        dept, _ = OrganizationUnit.objects.get_or_create(unit_code='DEPT_WAREHOUSE', defaults={'unit_name': '测试仓库'})
        EmployeeOrganizationAssignment.objects.create(employee=self.employee, organization_unit=dept,
                                                      effective_from=timezone.now() - timedelta(days=1))
        return items, zone

    def stock_page(self, **filters):
        response = self.client.get(self.stock, {'page_by': 'task', 'page_size': 1, 'exclude_sample': True, **filters})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_task_stock_search_grouping_and_zone_restriction(self):
        items, zone = self.receive_two_colors()
        extra = historical_finished_receipt(product_line=self.line, actor=self.employee,
            location_id=items[1]['location_id'], actual_color='炭黑色', quantity=2)
        for filters in ({}, {'q': '深灰'}, {'production_task_id': self.task.pk}):
            page = self.stock_page(**filters)
            self.assertEqual(page['count'], 1)
            row, = page['results']
            self.assertEqual([r['quantity'] for r in row['products']], [5, 4])
            self.assertEqual((row['inventory_quantity'], row['batch_count'], row['occupied_box_slots']), (9, 3, 4))
        self.assertEqual(self.stock_page(q='深灰', zone_id=self.zone_id)['count'], 0)
        self.assertEqual(self.stock_page(zone_id=zone.pk)['results'][0]['inventory_quantity'], 6)
        self.assertEqual(self.stock_page(page=2)['results'], [])
        for route in ('receipts/', 'outbound-batches/'):
            response = self.client.get(self.stock + route, {'production_task_id': self.task.pk, 'zone_id': zone.pk})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertCountEqual([r['id'] for r in response.data['data']], [items[1]['id'], str(extra.pk)])
            self.assertEqual(self.client.get(self.stock + route, {'production_task_id': self.task.pk,
                             'receipt_ids': items[0]['id']}).status_code, 400)
        self.assertEqual(self.client.get(self.stock, {'page_by': 'bad'}).status_code, 400)
        self.assertEqual(self.client.get(self.stock + 'outbound-batches/', {'production_task_id': 'bad'}).status_code, 400)
        self.assertEqual(self.client.get(self.stock + 'outbound-batches/').status_code, 400)
        self.assertEqual(self.client.get(self.stock + 'outbound-batches/', {'receipt_ids': str(extra.pk)}).data['data'][0]['id'], str(extra.pk))

    def test_stock_keeps_same_color_products_and_distinct_units(self):
        self.receive_two_colors()
        unit = type(self.line.unit).objects.create(unit_name='测试件', unit_code='QAITEM')
        other = duplicate(self.line, line_number=3, unit=unit, product_code_snapshot='QA-OTHER')
        historical_finished_receipt(product_line=other, actor=self.employee, location_id=self.location_id,
                                    actual_color='炭黑色', quantity=1)
        row, = self.stock_page(q='QA-OTHER')['results']
        self.assertEqual([item['quantity'] for item in row['products']], [3, 4, 1])
        self.assertEqual([item['actual_color'] for item in row['products']], ['炭黑色', '深灰', '炭黑色'])
        self.assertIsNone(row['inventory_quantity'])
        self.assertEqual(row['quantity_totals'], [{'unit': self.line.unit.unit_name, 'quantity': 7},
                                                  {'unit': unit.unit_name, 'quantity': 1}])

    def test_history_and_atomic_outbound_do_not_change_received_or_reported_quantity(self):
        items, zone = self.receive_two_colors()
        versions = self.task_preview()
        second_no = FinishedGoodsReceipt.objects.get(pk=items[1]['id']).receipt_number
        filters = dict(status='CONFIRMED', group_by_submission=True, warehouse_history=True, page_size=1)
        for query in ({'q': second_no}, {'q': '深灰'}, {'zone_id': zone.pk}, {'product_line_id': self.line.pk}):
            results = self.client.get(self.records, {**filters, **query}).data['data']
            self.assertEqual(results['total'], 1)
            group, = results['items']
            self.assertEqual([r['location_number'] for r in group['batch_items']], ['A1-1-1', 'B1-1-1'])
            self.assertEqual(group['received_quantity'], 7)
        req = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        totals, _ = board.receipt_page(req, 'CONFIRMED', 0, 1)
        self.assertEqual(totals['finished'], 1)
        self.assertEqual(len(board.detail(req, 'inbound', 'finished', items[1]['id'])['lines']), 2)
        url = self.stock + 'outbounds/'
        lines = [dict(receipt_id=row['id'], expected_remaining_quantity=i + 3, quantity_per_box=2,
                      outbound_quantity=i + 1) for i, row in enumerate(items)]
        payload = dict(responsible_employee_id=self.employee.pk, shipment_date=str(timezone.localdate()),
                       loading_fee='12.30', other_fee='2.50', items=lines)
        for change, code in [({'outbound_quantity': 5}, 400), ({'expected_remaining_quantity': 9}, 409)]:
            failed = self.client.post(url, {**payload, 'items': [lines[0], dict(lines[1], **change)]}, format='json')
            self.assertEqual(failed.status_code, code, failed.data)
            self.assertFalse(FinishedGoodsOutbound.objects.exists())
            self.assertEqual(self.stock_page()['results'][0]['inventory_quantity'], 7)
        saved = self.client.post(url, payload, format='json')
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 409)
        self.assertEqual(FinishedGoodsOutbound.objects.count(), 1)
        out, = self.client.get(url, {'q': '深灰'}).data['data']['items']
        self.assertEqual((out['loading_fee'], out['other_fee']), ('12.30', '2.50'))
        self.assertCountEqual([(r['actual_color'], r['outbound_quantity'], r['after_quantity']) for r in out['lines']],
                              [('炭黑色', 1, 2), ('深灰', 2, 2)])
        stocks, = self.stock_page()['results']
        self.assertEqual((stocks['inventory_quantity'], stocks['occupied_box_slots']), (4, 2))
        self.assertEqual(self.client.get(self.records, filters).data['data']['items'][0]['received_quantity'], 7)
        after = self.task_preview()
        self.assertEqual([r['remaining_receivable'] for r in [after, *after['other_products']]],
                         [r['remaining_receivable'] for r in [versions, *versions['other_products']]])

    def test_restricted_warehouse_cannot_ship_unrelated_task(self):
        items, _ = self.receive_two_colors()
        with override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True):
            self.scoped_actor()
            self.grant('inventory.view_finishedgoodsreceipt', 'FOLLOWED')
            self.grant('inventory.add_finishedgoodsoutbound', 'FOLLOWED')
            url = self.stock + 'outbound-batches/'
            self.assertEqual(self.stock_page()['count'], 0)
            self.assertEqual(self.client.get(url, {'production_task_id': self.task.pk}).data['data'], [])
            response = self.client.post(self.stock + 'outbounds/', dict(responsible_employee_id=self.employee.pk,
                shipment_date=str(timezone.localdate()), items=[dict(receipt_id=items[0]['id'],
                expected_remaining_quantity=3, quantity_per_box=1, outbound_quantity=1)]), format='json')
            self.assertEqual(response.status_code, 400, response.data)
            self.assertFalse(FinishedGoodsOutbound.objects.exists())
            self.task.followers.add(self.scope_employee)
            # 跟单仅授予查看库存的范围，不允许由查看权限推导出库权限。
            self.assertEqual(self.stock_page()['results'][0]['inventory_quantity'], 7)
            self.assertEqual(self.client.get(url, {'production_task_id': self.task.pk}).data['data'], [])
            self.grant('inventory.add_finishedgoodsoutbound', 'MODULE')
            self.assertEqual(len(self.client.get(url, {'production_task_id': self.task.pk}).data['data']), 2)
            saved = self.client.post(self.stock + 'outbounds/', dict(responsible_employee_id=self.employee.pk,
                shipment_date=str(timezone.localdate()), items=[dict(receipt_id=items[0]['id'],
                expected_remaining_quantity=3, quantity_per_box=1, outbound_quantity=1)]), format='json')
            self.assertEqual(saved.status_code, 201, saved.data)
            self.assertEqual(self.stock_page()['results'][0]['inventory_quantity'], 6)

    def test_distinct_requests_and_confirm_permission(self):
        items = self.create_group()
        another = dict(self.batch, request_id=str(uuid4()), lines=[dict(row, received_quantity=1) for row in self.batch['lines']])
        saved = self.submit_batch(another, self.task_preview()['etag'])
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(self.pending()['total'], 2)
        self.confirm_batch([items[0], dict(items[1], id=saved.data['data']['items'][1]['id'])], 404)
        self.user.user_permissions.remove(Permission.objects.get(codename='confirm_finishedgoodsreceipt'))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        self.confirm_batch(items, 403)
        self.assertEqual(FinishedGoodsReceipt.objects.filter(status='PENDING').count(), 4)
