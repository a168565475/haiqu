"""仓库委外入口使用操作范围，不能借查看或其他动作的范围扩大权限。"""
import uuid

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.workshop_config.models import Craft

from ..models import TubeOutsourcingOrder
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
    def test_dispatch_only_reads_plan_and_confirms_batches_from_all_tube_sources_without_view(self):
        from apps.inventory.models import PublicStockMovement
        self.receive(30)
        order = self.plan('RAW_PIPE', '60')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'MODULE')
        rows = self.warehouse_rows()
        self.assertEqual([(row['id'], row['warehouse_actions']) for row in rows], [(order['id'], ['dispatch'])])
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.warehouse_get(URL + 'options/')
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{order['id']}/").status_code, 403)
        for source in ('RAW_PIPE', 'PUBLIC_SEMI', 'METAL'):
            detail = self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/").data['data']
            self.assertTrue(detail['permissions']['can_dispatch'])
            self.assertEqual(self.write_plan(detail, 'dispatch', self.dispatch_payload(source, '20'))['status'], 'PROCESSING')
        batches = {batch.source_kind: batch.pk for batch in TubeOutsourcingOrder.objects.filter(plan_id=order['id'])}
        self.assertEqual(set(batches), {'RAW_PIPE', 'PUBLIC_SEMI', 'METAL'})
        self.assertFalse(PublicStockMovement.objects.filter(source_id=batches['METAL'], direction='OUT').exists())
        self.assertEqual([row['warehouse_actions'] for row in self.warehouse_rows()], [['dispatch']])

    def test_stock_dispatch_scope_reads_stock_plan(self):
        stock = self.plan('RAW_PIPE', '20')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        self.assertEqual([row['id'] for row in self.warehouse_rows()], [stock['id']])
        detail = self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{stock['id']}/").data['data']
        self.assertEqual(self.write_plan(detail, 'dispatch', self.dispatch_payload('RAW_PIPE', '20'))['status'], 'PROCESSING')

    def test_stock_dispatch_does_not_borrow_view_permission_for_direct_source(self):
        direct = self.plan('METAL', '20')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        self.grant('outsourcing.view_outsourcingorder')
        self.assertEqual(self.warehouse_rows(), [])
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{direct['id']}/", WAREHOUSE).status_code, 404)
        self.write_plan(direct, 'dispatch', self.dispatch_payload('METAL', '20'), expected=404)
        self.assertFalse(TubeOutsourcingOrder.objects.filter(plan_id=direct['id']).exists())

    def test_return_scope_reads_workshop_orders_without_view_or_dispatch(self):
        order = self.dispatched_plan('METAL')
        self.scoped_actor()
        self.grant(RETURN_PERMISSION, 'CRAFT', [self.spray])
        self.grant('outsourcing.view_outsourcingorder', 'STOCK')
        rows = self.warehouse_rows()
        self.assertEqual([(row['id'], row['warehouse_actions']) for row in rows], [(order['id'], ['return'])])
        self.assertEqual(self.rows()['meta']['total'], 0)
        detail = self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/").data['data']
        preview = self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/receipt-preview/").data['data']
        self.assertTrue(preview['can_receive'])
        response = self.client.post(f"/api/v1/tube-outsourcing-orders/{order['id']}/plan-dispatch/?warehouse_stage=all",
            self.dispatch_payload('METAL', '1'), format='json', HTTP_IF_MATCH=detail['etag'])
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(self.receive_plan(detail, '20')['plan_summary']['received_quantity'], '20')

    def test_view_scope_does_not_supply_missing_operation_scope_or_options(self):
        order = self.dispatched_plan('METAL')
        other = Craft.objects.create(name='仓库无关刺绣', craft_type='EXTERNAL', outsourcing_code='EMBROIDERY')
        self.scoped_actor()
        self.grant('outsourcing.view_outsourcingorder', 'MODULE')
        self.grant(RETURN_PERMISSION, 'CRAFT', [other])
        self.assertEqual(self.warehouse_rows(), [])
        self.assertEqual(self.client.get(f"/api/v1/tube-outsourcing-orders/{order['id']}/", WAREHOUSE).status_code, 404)
        options = self.warehouse_get(URL + 'options/').data['data']
        self.assertEqual([row['id'] for row in options['crafts']], [str(other.pk)])
        self.assertEqual(self.client.get(URL, {'warehouse_stage': 'invented'}).status_code, 400)

    def test_return_action_follows_plan_status_and_not_cancelled_plan(self):
        cancelled = self.plan('METAL', '200')
        response = self.client.post(f"/api/v1/tube-outsourcing-orders/{cancelled['id']}/cancel/",
            {'client_request_id': str(uuid.uuid4())}, format='json', HTTP_IF_MATCH=cancelled['etag'])
        self.assertEqual(response.status_code, 200, response.data)
        order = self.plan('METAL', '200')
        self.scoped_actor()
        self.grant(RETURN_PERMISSION)

        def actions():
            return {row['id']: row['warehouse_actions'] for row in self.warehouse_rows()}

        self.assertEqual(actions(), {cancelled['id']: [], order['id']: ['return']})
        self.client.force_authenticate(self.user)
        completed = self.receive_plan(self.write_plan(order, 'dispatch', self.dispatch_payload('METAL', '200')), '200')
        self.assertEqual(completed['status'], 'COMPLETED')
        self.client.force_authenticate(get_user_model().objects.get(pk=self.scope_user.pk))
        # 总单入库达标后仍可续收；取消的总单不再提供回货入口。
        self.assertEqual(actions(), {cancelled['id']: [], order['id']: ['return']})
        self.assertEqual([row['id'] for row in self.warehouse_rows(status='COMPLETED')], [order['id']])
        self.warehouse_get(f"/api/v1/tube-outsourcing-orders/{order['id']}/")

    def test_dispatch_only_tracks_plan_receipts_without_receiving(self):
        order = self.dispatched_plan('RAW_PIPE', '200')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        url = f"/api/v1/tube-outsourcing-orders/{order['id']}/"
        before = self.read_snapshot()
        preview = self.warehouse_get(url + 'receipt-preview/').data['data']
        self.assertFalse(preview['can_receive'])
        self.assertIn('回货确认权限', ' '.join(preview['blockers']))
        self.assertNotIn('receipt', preview)
        self.assertEqual(self.client.get(url + 'receipt-preview/').status_code, 403)
        response = self.client.post(url + 'plan-receipt/?warehouse_stage=all',
            self.receipt_payload(order, '200'), format='json', HTTP_IF_MATCH=order['etag'])
        self.assertEqual(response.status_code, 403, response.data)
        unrelated = Craft.objects.create(name='跟踪无关刺绣', craft_type='EXTERNAL', outsourcing_code='EMBROIDERY')
        self.grant(RETURN_PERMISSION, 'CRAFT', [unrelated])
        self.assertFalse(self.warehouse_get(url + 'receipt-preview/').data['data']['can_receive'])
        self.assertEqual(before, self.read_snapshot())
        self.client.force_authenticate(self.user)
        self.receive_plan(order, '200')
        self.client.force_authenticate(get_user_model().objects.get(pk=self.scope_user.pk))
        preview = self.warehouse_get(url + 'receipt-preview/').data['data']
        self.assertFalse(preview['can_receive'])
        self.assertEqual((preview['order']['id'], preview['order']['status']), (order['id'], 'COMPLETED'))
        self.assertEqual(preview['order']['plan_summary']['received_quantity'], '200')

    def test_dispatch_only_cannot_read_direct_source_receipts(self):
        direct = self.receive_plan(self.dispatched_plan('METAL', '200'), '200')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION, 'STOCK')
        before = self.read_snapshot()
        response = self.client.get(f"/api/v1/tube-outsourcing-orders/{direct['id']}/receipt-preview/", WAREHOUSE)
        self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual(before, self.read_snapshot())
