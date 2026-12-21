"""仓库委外入口使用操作范围，不能借查看或其他动作的范围扩大权限。"""

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.workshop_config.models import Craft

from ..models import TubeOutsourcingAction, TubeOutsourcingOrder
from ..warehouse_access import DISPATCH_PERMISSION, RETURN_PERMISSION
from .test_unified_tube_orders import UnifiedTubeFixture


URL = '/api/v1/unified-outsourcing-orders/'
WAREHOUSE = {'warehouse_stage': 'all'}
SCOPES = dict(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
              SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)


class WarehouseResponseMixin:
    def warehouse_rows(self, **filters):
        response = self.client.get(URL, {**WAREHOUSE, **filters})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def warehouse_get(self, url):
        response = self.client.get(url, WAREHOUSE)
        self.assertEqual(response.status_code, 200, response.data)
        return response


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, **SCOPES)
class WarehouseTubeOrdersTests(WarehouseResponseMixin, ScopedActorMixin, UnifiedTubeFixture, APITestCase):
    def test_dispatch_only_reads_and_confirms_all_authorized_tube_sources_without_view(self):
        from apps.inventory.models import PublicStockMovement
        self.receive(30)
        stock = self.saved_order('RAW_PIPE')
        semi = self.saved_order('PUBLIC_SEMI')
        direct = self.saved_order('METAL')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'MODULE')
        rows = self.warehouse_rows()
        self.assertEqual({row['id'] for row in rows}, {stock['id'], semi['id'], direct['id']})
        self.assertTrue(all(row['warehouse_actions'] == ['dispatch'] for row in rows))
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.warehouse_get(URL + 'options/')
        self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{stock['id']}/")
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{stock['id']}/").status_code, 403)
        for order in (stock, semi, direct):
            detail = self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/").data['data']
            self.assertTrue(detail['permissions']['can_dispatch'])
            self.assertEqual(self.act(detail).data['data']['status'], 'PROCESSING')
        self.assertFalse(PublicStockMovement.objects.filter(source_id=direct['id'], direction='OUT').exists())

    def test_stock_dispatch_does_not_borrow_view_permission_for_direct_source(self):
        stock = self.saved_order('RAW_PIPE')
        direct = self.saved_order('METAL')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        self.grant('outsourcing.view_outsourcingorder')
        self.assertEqual([row['id'] for row in self.warehouse_rows()], [stock['id']])
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{direct['id']}/", WAREHOUSE).status_code, 404)
        self.act(direct, expected=404)

    def test_return_scope_reads_workshop_orders_and_action_recovery_without_view(self):
        order = self.dispatched('METAL')
        action = TubeOutsourcingAction.objects.get(order_id=order['id'], kind='DISPATCH')
        self.scoped_actor()
        self.grant(RETURN_PERMISSION, 'CRAFT', [self.spray])
        self.grant('outsourcing.view_outsourcingorder', 'STOCK')
        rows = self.warehouse_rows()
        self.assertEqual([(row['id'], row['warehouse_actions']) for row in rows], [(order['id'], ['return'])])
        self.assertEqual(self.rows()['meta']['total'], 0)
        self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/")
        self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/action-by-request/{action.client_request_id}/")
        preview = self.client.get(f"/api/v1/tube-outsourcing-orders/{order['id']}/receipt-preview/")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertTrue(preview.data['data']['can_receive'])
        self.assertEqual(self.client.post(f"/api/v1/tube-outsourcing-orders/{order['id']}/dispatch/?warehouse_stage=all",
                                         self.action_payload(), format='json').status_code, 403)

    def test_view_scope_does_not_supply_missing_operation_scope_or_options(self):
        order = self.dispatched('METAL')
        other = Craft.objects.create(name='仓库无关刺绣', craft_type='EXTERNAL', outsourcing_code='EMBROIDERY')
        self.scoped_actor()
        self.grant('outsourcing.view_outsourcingorder', 'MODULE')
        self.grant(RETURN_PERMISSION, 'CRAFT', [other])
        self.assertEqual(self.warehouse_rows(), [])
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{order['id']}/", WAREHOUSE).status_code, 404)
        options = self.warehouse_get(URL + 'options/').data['data']
        self.assertEqual([row['id'] for row in options['crafts']], [str(other.pk)])
        self.assertEqual(self.client.get(URL, {'warehouse_stage': 'invented'}).status_code, 400)

    def test_completed_and_missing_dispatch_records_have_no_return_action(self):
        complete = self.dispatched('METAL')
        self.receive_final(complete, self.receipt_payload(complete, '0'))
        missing = self.saved_order('METAL')
        TubeOutsourcingOrder.objects.filter(pk=missing['id']).update(status='PROCESSING')
        self.scoped_actor()
        self.grant(RETURN_PERMISSION)
        self.assertEqual({row['id'] for row in self.warehouse_rows()}, {complete['id'], missing['id']})
        self.assertTrue(all(row['warehouse_actions'] == [] for row in self.warehouse_rows()))
        self.assertEqual([row['id'] for row in self.warehouse_rows(status='COMPLETED')], [complete['id']])
        self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{complete['id']}/")

    def test_dispatch_only_tracks_completed_receipt_without_receiving_or_reading_direct_source(self):
        completed = self.dispatched('RAW_PIPE')
        self.receive_final(completed, self.receipt_payload(completed, '0'))
        processing = self.dispatched('RAW_PIPE')
        direct = self.dispatched('METAL')
        self.receive_final(direct, self.receipt_payload(direct, '0'))
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        before = self.receipt_snapshot()
        completed_url = f"/api/v1/tube-outsourcing-orders/{completed['id']}/"
        preview = self.warehouse_get(completed_url + 'receipt-preview/').data['data']
        self.assertFalse(preview['can_receive'])
        self.assertEqual(preview['receipt']['order_id'], completed['id'])
        self.warehouse_get(completed_url + 'receipt/')
        self.assertEqual(self.client.get(completed_url + 'receipt-preview/').status_code, 403)
        self.assertEqual(self.client.get(completed_url + 'receipt/').status_code, 403)
        processing_url = f"/api/v1/tube-outsourcing-orders/{processing['id']}/"
        preview = self.warehouse_get(processing_url + 'receipt-preview/').data['data']
        self.assertFalse(preview['can_receive'])
        self.assertIn('回货确认权限', ' '.join(preview['blockers']))
        response = self.client.post(processing_url + 'confirm-receipt/?warehouse_stage=all',
            self.receipt_payload(processing), format='json', HTTP_IF_MATCH=processing['etag'])
        self.assertEqual(response.status_code, 403, response.data)
        unrelated = Craft.objects.create(name='跟踪无关刺绣', craft_type='EXTERNAL', outsourcing_code='EMBROIDERY')
        self.grant(RETURN_PERMISSION, 'CRAFT', [unrelated])
        self.assertFalse(self.warehouse_get(processing_url + 'receipt-preview/').data['data']['can_receive'])
        for path in ('receipt/', 'receipt-preview/'):
            response = self.client.get(f"/api/v1/tube-outsourcing-orders/{direct['id']}/{path}", WAREHOUSE)
            self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual(before, self.receipt_snapshot())
