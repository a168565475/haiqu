"""仓管直接办理厂内半成品入库，与车间交仓共用同一份产出额度。"""
from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.production_scheduling.models import ProductionScheduleProductCraft

from ..models import InternalSemiFinishedReceipt, PublicStockMovement
from .test_pending_receipt_deletion import DeletePermissionFixture
from .test_receipt_color_batches import SemiColorBatchFixture
from .test_tube_d1_receipts import D1Fixture, URL


DIRECT = 'inventory.direct_internalsemifinishedreceipt'
CONFIRM = 'inventory.confirm_internalsemifinishedreceipt'
VIEW = 'inventory.view_internalsemifinishedreceipt'
SETTINGS = dict(PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                TUBE_OUTSOURCING_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)


class WarehouseSemiActor(ScopedActorMixin, DeletePermissionFixture):
    def as_keeper(self, permissions=(VIEW, CONFIRM, DIRECT)):
        self.scoped_actor()
        self.assign_role(self.scope_employee, 'WAREHOUSE_KEEPER')
        for permission in permissions:
            self.grant(permission)

    def warehouse_preview(self, **scope):
        response = self.client.get(URL + 'direct-preview/', scope)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response['ETag'], response.data['data']['etag'])
        return response.data['data']

    def receive_direct(self, payload, etag, expected=201):
        action = 'direct-batch/' if 'other_products' in payload else 'direct/'
        headers = {'HTTP_IF_MATCH': etag} if etag else {}
        response = self.client.post(URL + action, payload, format='json', **headers)
        self.assertEqual(response.status_code, expected, response.data)
        return response.data.get('data')

    def stock_entries(self):
        return PublicStockMovement.objects.filter(source_type='INTERNAL_SEMI_RECEIPT')


@override_settings(**SETTINGS)
class WarehousePartReceiptsTests(WarehouseSemiActor, SemiColorBatchFixture, APITestCase):
    def test_confirmation_alone_cannot_create_and_direct_does_not_grant_workshop_access(self):
        self.as_keeper([VIEW, CONFIRM])
        scope = dict(schedule_product_id=str(self.schedule_product.pk), plan_category='SEWING')
        payload = dict(**scope, request_id=str(uuid4()), receipt_date=str(self.today),
                       lines=[dict(bom_line_id=str(self.part.pk), quantity=1)], zone_id=str(self.semi_zone.pk))
        self.assertEqual(self.client.get(URL + 'direct-options/').status_code, 403)
        self.assertEqual(self.client.get(URL + 'direct-preview/', scope).status_code, 403)
        self.receive_direct(payload, '"old"', 403)
        self.grant(DIRECT)
        self.assertEqual(self.client.get('/api/v1/production-schedules/').status_code, 403)
        self.assertEqual(self.client.post(URL, payload, format='json', HTTP_IF_MATCH='"old"').status_code, 403)
        self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
        result = self.client.get(URL + 'direct-options/', {'search': self.task.task_number})
        self.assertEqual(result.status_code, 200, result.data)
        task, = result.data['data']
        self.assertEqual(task['id'], str(self.task.pk))
        choices = {choice['plan_category']: choice for choice in task['choices']}
        self.assertEqual(set(choices), {'METAL', 'CUTTING', 'SEWING'})
        for category in ('CUTTING', 'SEWING'):
            self.assertEqual(choices[category]['schedule_id'], str(self.schedule.pk))
            self.assertCountEqual([row['id'] for row in choices[category]['products']],
                                  [str(self.schedule_product.pk), str(self.second.pk)])

    def test_sewing_pending_and_direct_share_remaining_and_post_only_once(self):
        pending, payload = self.submit('SEWING', self.part, 20)
        self.assertEqual(pending.status_code, 201, pending.data)
        self.assertEqual(pending.data['data']['status'], 'PENDING')
        self.as_keeper()
        scope = dict(schedule_product_id=str(self.schedule_product.pk), plan_category='SEWING')
        preview = self.warehouse_preview(**scope)
        line, = preview['lines']
        self.assertEqual((line['bom_line_id'], line['unit'], Decimal(line['can_receive'])),
                         (str(self.part.pk), '个', 80))
        data = {**payload, 'request_id': str(uuid4()), 'lines': [dict(bom_line_id=str(self.part.pk), quantity=81)]}
        tag = preview['etag']
        self.receive_direct(data, tag, 400)
        data['lines'][0]['quantity'] = 80
        self.receive_direct(data, None, 428)
        self.receive_direct({k: v for k, v in data.items() if k != 'zone_id'}, tag, 400)
        self.assertFalse(self.stock_entries().exists())
        result = self.receive_direct(data, tag)
        self.assertEqual(result['status'], 'CONFIRMED')
        replay = self.receive_direct(data, tag, 200)
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['record_ids'], result['record_ids'])
        self.receive_direct(dict(data, remark='内容变化'), tag, 409)
        receipt = InternalSemiFinishedReceipt.objects.get(pk=result['receipt_id'])
        self.assertTrue(receipt.source_snapshot['warehouse_direct'])
        self.assertEqual((receipt.submitted_by_employee, receipt.confirmed_by_employee),
                         (self.scope_employee, self.scope_employee))
        entry = self.stock_entries().get()
        self.assertEqual((entry.quantity, entry.balance.quantity, entry.balance.identity_snapshot['semi_kind']),
                         (80, 80, 'SEWN_PART'))
        self.client.force_authenticate(self.user)
        stale, _ = self.submit('SEWING', self.part, 1, tag)
        self.assertEqual(stale.status_code, 412, stale.data)
        self.assertEqual(Decimal(self.preview('SEWING')['lines'][0]['can_receive']), 0)
        confirmed = self.confirm(pending)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        entry.balance.refresh_from_db()
        self.assertEqual((entry.balance.quantity, self.stock_entries().count()), (100, 2))

    def test_unassigned_sewing_is_not_available_even_with_direct_permission(self):
        ProductionScheduleProductCraft.objects.create(schedule_product=self.second, craft=self.external_sewing,
            craft_type_snapshot='EXTERNAL', craft_name_snapshot=self.external_sewing.name)
        self.as_keeper()
        response = self.client.get(URL + 'direct-options/', {'schedule_id': self.schedule.pk})
        self.assertEqual(response.status_code, 200, response.data)
        task, = response.data['data']
        choices = {item['plan_category']: [row['id'] for row in item['products']] for item in task['choices']}
        self.assertEqual(choices['SEWING'], [str(self.schedule_product.pk)])
        self.assertIn(str(self.second.pk), choices['CUTTING'])
        blocked = self.client.get(URL + 'direct-preview/', {'schedule_product_id': self.second.pk,
                                                           'plan_category': 'SEWING'})
        self.assertEqual(blocked.status_code, 404, blocked.data)

    def test_direct_also_requires_confirmation_and_respects_view_workshop(self):
        self.as_keeper([DIRECT])
        self.grant(VIEW, 'WORKSHOP', [self.workshop])
        self.assertEqual(self.client.get(URL + 'direct-options/').status_code, 403)
        self.grant(CONFIRM)
        options = self.client.get(URL + 'direct-options/', {'search': self.task.task_number})
        self.assertEqual(options.status_code, 200, options.data)
        task, = options.data['data']
        self.assertEqual([item['plan_category'] for item in task['choices']], ['METAL'])
        scope = dict(schedule_product_id=str(self.schedule_product.pk), plan_category='CUTTING')
        self.assertEqual(self.client.get(URL + 'direct-preview/', scope).status_code, 404)
        self.receive_direct(dict(**scope, request_id=str(uuid4()), receipt_date=str(self.today),
            zone_id=str(self.cutting_zone.pk), lines=[dict(bom_line_id=str(self.parts[0].pk), quantity=5)]),
            '"old"', 404)
        self.assertFalse(self.stock_entries().exists())

    def test_cutting_two_colors_use_their_own_zones_and_rollback_as_a_group(self):
        data, tag = self.color_payload()
        self.as_keeper()
        data['zone_id'] = str(self.cutting_zone.pk)
        second, = data['other_products']
        second['zone_id'] = str(self.zone2.pk)
        for change, status in [({'etag': '"old"'}, 412), ({'zone_id': str(self.semi_zone.pk)}, 400)]:
            self.receive_direct(dict(data, other_products=[dict(second, **change)]), tag, status)
            self.assertFalse(InternalSemiFinishedReceipt.objects.exists())
            self.assertFalse(self.stock_entries().exists())
        saved = self.receive_direct(data, tag)
        self.assertEqual([item['status'] for item in saved['items']], ['CONFIRMED', 'CONFIRMED'])
        self.assertTrue(self.receive_direct(data, tag, 200)['replayed'])
        self.assertCountEqual(self.stock_entries().values_list('product_line_id', 'balance__zone_id', 'quantity',
            'balance__identity_snapshot__semi_kind'), [
                (self.product_line.pk, self.cutting_zone.pk, 12, 'CUT_PIECE'),
                (self.other.pk, self.zone2.pk, 15, 'CUT_PIECE')])
        page = self.client.get(URL, {'search': self.task.task_number}).data['data']
        self.assertEqual(page['total'], 1)
        self.assertEqual(Decimal(page['items'][0]['quantity']), 27)


@override_settings(**SETTINGS)
class WarehouseMetalReceiptTests(WarehouseSemiActor, D1Fixture, APITestCase):
    def test_grouped_tubes_preserve_report_limit_split_and_request_recovery(self):
        blue = self.make_shared_product()
        self.report((50, 50))
        self.as_keeper()
        scope = dict(production_task_id=str(self.task.pk), plan_category='METAL')
        preview = self.warehouse_preview(**scope)
        row, = preview['lines']
        self.assertEqual(Decimal(row['can_receive']), 150)
        data = dict(**scope, request_id=str(uuid4()), zone_id=str(self.semi_zone.pk), receipt_date=str(self.today),
                    lines=[dict(bom_line_id=row['bom_line_id'], quantity=151)])
        self.receive_direct(data, preview['etag'], 400)
        data['lines'][0]['quantity'] = 130
        saved = self.receive_direct(data, preview['etag'])
        self.assertEqual(saved['status'], 'CONFIRMED')
        self.assertTrue(self.receive_direct(data, preview['etag'], 200)['replayed'])
        recovery = self.client.get(URL + 'direct-by-request/' + data['request_id'] + '/')
        self.assertEqual(recovery.status_code, 200, recovery.data)
        self.assertEqual(recovery.data['data']['receipt_id'], saved['receipt_id'])
        self.assertEqual(InternalSemiFinishedReceipt.objects.count(), 1)
        self.assertCountEqual(self.stock_entries().values_list('product_line_id', 'quantity'),
                              [(self.product_line.pk, 100), (blue.product_line.pk, 30)])
        self.assertEqual(self.stock_entries().first().balance.quantity, 130)
        self.assertEqual(Decimal(self.warehouse_preview(**scope)['lines'][0]['can_receive']), 20)
