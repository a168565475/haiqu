"""委外总单取消：保留明细、不动库存、原请求恢复、权限与并发；独立外发单整单发出已退役。"""
import threading
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import PublicStockBalance, PublicStockMovement
from apps.material_issues.models import OrderMaterialRequirement
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft
from ..models import TubeOutsourcingAction, TubeOutsourcingOrder
from .test_plan_orders_api import PlanApiFixture
from .test_tube_orders_api import BASE


class PlanCancelFixture(PlanApiFixture):
    def cancel_payload(self, remark='待发调整后重新创建'):
        return {'client_request_id': str(uuid.uuid4()), 'remark': remark}

    def cancel(self, order, payload=None, *, expected=200, client=None, etag=None):
        response = (client or self.client).post(BASE + f"{order['id']}/cancel/",
            payload or self.cancel_payload(), format='json', HTTP_HOST='localhost',
            HTTP_IF_MATCH=etag if etag is not None else order['etag'])
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def detail(self, order, *, client=None, expected=200):
        response = (client or self.client).get(BASE + f"{order['id']}/", HTTP_HOST='localhost')
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def recover(self, order, payload, *, expected=200):
        response = self.client.get(BASE + f"{order['id']}/action-by-request/{payload['client_request_id']}/",
            HTTP_HOST='localhost')
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def snapshot(self):
        return (list(PublicStockBalance.objects.order_by('pk').values('pk', 'quantity', 'meter_quantity')),
            list(OrderMaterialRequirement.objects.order_by('pk').values('pk', 'outsourcing_issued_quantity')),
            PublicStockMovement.objects.count(), TubeOutsourcingAction.objects.count())


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PlanCancelApiTests(PlanCancelFixture, APITestCase):
    def test_pending_plan_cancel_preserves_lines_without_stock_movement_and_frees_new_plan(self):
        order = self.plan('METAL', '40')
        before = self.snapshot()
        result = self.cancel(order).data['data']
        after = self.snapshot()
        self.assertEqual(before[:3], after[:3])
        self.assertEqual(after[3], before[3] + 1)
        self.assertEqual(result['status'], 'CANCELLED')
        self.assertEqual(result['cancel_remark'], '待发调整后重新创建')
        self.assertEqual(result['cancelled_by_name'], self.employee.display_name)
        self.assertEqual([line['quantity'] for line in result['lines']], ['40'])
        self.cancel(result, expected=409)
        self.write_plan(result, 'dispatch', self.dispatch_payload(), expected=409)
        # 已取消总单不再占用同产品同工艺，可重新建立总单。
        self.assertEqual(self.plan('METAL', '40')['status'], 'PENDING_DISPATCH')

    def test_idempotent_original_request_replay_and_read_recovery_have_no_second_write(self):
        order = self.plan()
        payload = self.cancel_payload()
        first = self.cancel(order, payload).data['data']
        before = self.snapshot()
        retry = self.cancel(order, payload).data['data']
        self.assertEqual(first['action']['id'], retry['action']['id'])
        recovered = self.recover(order, payload).data['data']
        self.assertEqual(recovered['action']['id'], first['action']['id'])
        self.assertEqual(recovered['status'], 'CANCELLED')
        self.assertEqual(before, self.snapshot())
        payload['remark'] = '同一提交标识改写备注'
        self.cancel(order, payload, expected=409)
        self.assertEqual(before, self.snapshot())

    def test_same_request_cannot_switch_plan(self):
        first = self.plan()
        payload = self.cancel_payload()
        self.cancel(first, payload)
        second = self.plan()
        self.cancel(second, payload, expected=409)
        self.assertEqual(self.detail(second).data['data']['status'], 'PENDING_DISPATCH')

    def test_missing_or_stale_etag_rejected_without_write(self):
        order = self.plan()
        before = self.snapshot()
        for etag, status in [('', 428), ('"stale"', 412)]:
            self.cancel(order, etag=etag, expected=status)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.detail(order).data['data']['status'], 'PENDING_DISPATCH')

    def test_invalid_request_id_and_cancel_note_over_limit_rejected(self):
        order = self.plan()
        self.cancel(order, {'client_request_id': 'not-a-uuid', 'remark': ''}, expected=400)
        self.cancel(order, {'client_request_id': str(uuid.uuid4()), 'remark': '字' * 2001}, expected=400)
        self.assertEqual(TubeOutsourcingAction.objects.count(), 0)
        self.cancel(order, {'client_request_id': str(uuid.uuid4()), 'remark': ''})

    def test_dispatched_plan_and_its_batch_cannot_be_cancelled(self):
        order = self.write_plan(self.plan(), 'dispatch', self.dispatch_payload())
        batch = {'id': order['dispatch_records'][0]['id'], 'etag': order['etag']}
        before = self.snapshot()
        self.cancel(order, expected=409)
        self.cancel(batch, expected=409)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(TubeOutsourcingOrder.objects.get(pk=order['id']).status, 'PROCESSING')

    def test_inactive_factory_or_location_still_allows_pending_cancel(self):
        order = self.plan('RAW_PIPE', '20')
        self.factory.status = 'DISABLED'
        self.factory.save(update_fields=['status'])
        self.raw_zone.status = 'DISABLED'
        self.raw_zone.save(update_fields=['status'])
        self.assertEqual(self.cancel(order).data['data']['status'], 'CANCELLED')

    def test_real_session_requires_csrf_and_outsider_cannot_detail_or_cancel(self):
        order = self.plan()
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.user)
        response = session.post(BASE + f"{order['id']}/cancel/", self.cancel_payload(), format='json',
                                HTTP_HOST='localhost', HTTP_IF_MATCH=order['etag'])
        self.assertEqual(response.status_code, 403, response.data)
        outsider = get_user_model().objects.create_user(username='d4-outsider')
        Employee.objects.create(user=outsider, employee_code='D4-OUTSIDER', display_name='无权限')
        client = APIClient()
        client.force_authenticate(outsider)
        self.detail(order, client=client, expected=403)
        self.cancel(order, client=client, expected=403)
        self.assertEqual(TubeOutsourcingAction.objects.count(), 0)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
    ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
    ACCESS_RESOURCE_SCOPES_ENABLED=True)
class PlanCancelScopedTests(ScopedActorMixin, PlanCancelFixture, APITestCase):
    def test_saved_history_craft_scope_survives_removed_current_spray_for_detail_cancel_and_recovery(self):
        order = self.plan()
        create_request_id = order['client_request_id']
        ProductionScheduleProductCraft.objects.filter(schedule_product=self.schedule_product, craft=self.spray).update(
            removed_at=timezone.now(), removed_by_employee=self.employee)
        self.scoped_actor()
        for permission in ['outsourcing.view_outsourcingorder', 'outsourcing.cancel_outsourcingorder']:
            self.grant(permission, 'CRAFT', [self.spray])
        self.detail(order)
        recovered = self.client.get(BASE + f'by-request/{create_request_id}/', HTTP_HOST='localhost')
        self.assertEqual(recovered.status_code, 200, recovered.data)
        payload = self.cancel_payload()
        self.cancel(order, payload)
        self.assertEqual(self.recover(order, payload).data['data']['status'], 'CANCELLED')

    def test_craft_scope_with_unrelated_legacy_permission_does_not_expand_other_saved_orders(self):
        order = self.plan()
        self.scoped_actor()
        unrelated = Craft.objects.create(name='混合只看车缝', craft_type='EXTERNAL', outsourcing_code='SEWING')
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [unrelated])
        self.scope_user.user_permissions.add(Permission.objects.get(content_type__app_label='outsourcing',
            codename='view_outsourcingorder'))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.scope_user.pk))
        self.detail(order, expected=404)

    def test_cancel_scope_and_history_recovery_still_checked(self):
        order = self.plan()
        payload = self.cancel_payload()
        self.cancel(order, payload)
        self.scoped_actor()
        unrelated = Craft.objects.create(name='只看车缝', craft_type='EXTERNAL', outsourcing_code='SEWING')
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [unrelated])
        self.grant('outsourcing.cancel_outsourcingorder', 'CRAFT', [unrelated])
        self.detail(order, expected=403)
        self.recover(order, payload, expected=403)
        self.cancel(order, payload, expected=403)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class PlanCancelConcurrencyTests(PlanCancelFixture, TransactionTestCase):
    def concurrent(self, requests):
        barrier, results = threading.Barrier(len(requests)), []

        def run(url, payload, etag):
            connections.close_all()
            try:
                client = APIClient()
                client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
                barrier.wait(timeout=10)
                response = client.post(url, payload, format='json', HTTP_HOST='localhost', HTTP_IF_MATCH=etag)
                results.append(response.status_code)
            except Exception as error:
                results.append(repr(error))
            finally:
                connections.close_all()
        threads = [threading.Thread(target=run, args=args) for args in requests]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads), '并发动作等待超过30秒。')
        return sorted(results, key=str)

    def test_plan_dispatch_and_cancel_only_one_can_change_same_plan(self):
        order = self.plan()
        url = BASE + f"{order['id']}/"
        results = self.concurrent([(url + 'plan-dispatch/', self.dispatch_payload(), order['etag']),
                                   (url + 'cancel/', self.cancel_payload(), order['etag'])])
        self.assertEqual(results.count(200), 1, results)
        self.assertTrue(set(results) <= {200, 409, 412}, results)
        plan = TubeOutsourcingOrder.objects.get(pk=order['id'])
        batches = TubeOutsourcingOrder.objects.filter(plan_id=plan.pk).count()
        self.assertEqual(batches, 1 if plan.status == 'PROCESSING' else 0)
        self.assertEqual(plan.actions.filter(kind='CANCEL').count(), 1 if plan.status == 'CANCELLED' else 0)

    def test_same_cancel_request_concurrent_retries_write_once(self):
        order = self.plan()
        url = BASE + f"{order['id']}/cancel/"
        payload = self.cancel_payload()
        self.assertEqual(self.concurrent([(url, payload, order['etag']), (url, payload, order['etag'])]), [200, 200])
        self.assertEqual(TubeOutsourcingAction.objects.count(), 1)
        self.assertEqual(TubeOutsourcingOrder.objects.get(pk=order['id']).status, 'CANCELLED')
