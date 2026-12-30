"""上一笔没收到结果时来问：本人用这个编号登记的发料、回货还在不在。作废了的拿原编号再来，要说清楚，不能回成功。"""
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import PublicStockMovement
from apps.outsourcing.material_flow import lock_request
from apps.outsourcing.models import TubeOutsourcingOrder, TubePlanReceipt
from apps.outsourcing.plan_models import SewingGroupRecord

from .test_cut_dispatch_flow import RETURN, CutDispatchFixture
from .test_field_targets import MergedFixture
from .test_part_flow_plan_api import BASE
from .test_pickup_flow import DISPATCH, SETTINGS, VIEW

VOIDED = '这一笔已被作废，请重新登记。'


class ResultFixture(CutDispatchFixture):
    codes = (VIEW, DISPATCH, RETURN)

    def dispatch_body(self, quantity=5):
        return {**self.head(), **self.cut(quantity)}

    def receipt_body(self, quantity=5):
        return {'client_request_id': str(uuid.uuid4()), 'receipt_date': str(timezone.localdate()),
                'warehouse_id': str(self.semi_zone.warehouse_id), 'lines': self.received(self.sewing['lines'][0]['id'], quantity)}

    def received(self, line_id, quantity):
        return [{'order_line_id': str(line_id), 'received_quantity': quantity, 'zone_id': str(self.semi_zone.pk)}]

    def save(self, kind, body, expected=200):
        etag = self.client.get(f"{BASE}{self.sewing['id']}/").data['data']['etag']
        response = self.post(body, plan={**self.sewing, 'etag': etag}, action=f'plan-{kind}')
        self.assertEqual(response.status_code, expected, response.data)
        return response

    def ask(self, kind, request_id):
        response = self.client.get(f'{BASE}request-result/{request_id}/', {'kind': kind})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def bodies(self):
        return (('dispatch', self.dispatch_body()), ('receipt', self.receipt_body()))

    def void(self, kind, record):
        response = self.save('record-correction', {'client_request_id': str(uuid.uuid4()), 'record_kind': kind.upper(),
                                                   'record_id': str(record.pk), 'operation': 'DELETE'})
        return response

    NOT_THERE = {'registered': False, 'order_id': ''}


@override_settings(**SETTINGS)
class RequestResultTests(ResultFixture, APITestCase):
    def test_it_knows_each_kind_of_registration(self):
        for kind, body in self.bodies():
            with self.subTest(kind=kind):
                other = {'dispatch': 'receipt', 'receipt': 'dispatch'}[kind]
                self.assertEqual(self.ask(kind, body['client_request_id']), self.NOT_THERE)
                self.save(kind, body)
                self.assertEqual(self.ask(kind, body['client_request_id']), {'registered': True, 'order_id': self.sewing['id']})
                self.assertEqual(self.ask(other, body['client_request_id']), self.NOT_THERE)  # 发料的编号，问回货是没有

    def test_someone_elses_registration_is_not_his(self):
        for kind, body in self.bodies():
            self.save(kind, body)
        TubeOutsourcingOrder.objects.filter(is_plan=False).update(created_by_employee=self.employee)
        TubePlanReceipt.objects.update(actor_employee=self.employee)
        for kind, body in (('dispatch', TubeOutsourcingOrder.objects.get(is_plan=False)), ('receipt', TubePlanReceipt.objects.get())):
            with self.subTest(kind=kind):
                self.assertEqual(self.ask(kind, body.client_request_id), self.NOT_THERE)

    def test_a_voided_dispatch_is_gone_and_cannot_be_sent_again(self):
        body = self.dispatch_body()
        self.save('dispatch', body)
        self.void('dispatch', TubeOutsourcingOrder.objects.get(is_plan=False))
        self.assertEqual(self.ask('dispatch', body['client_request_id']), self.NOT_THERE)
        self.assertEqual(self.save('dispatch', body, 409).data['error']['message'], VOIDED)

    def test_a_voided_receipt_is_gone_and_cannot_be_sent_again(self):
        """作废以后拿原编号再来：不能回 200 让人以为货入库了；换个编号照样能登记。"""
        body = self.receipt_body()
        self.save('receipt', body)
        self.void('receipt', TubePlanReceipt.objects.get())
        self.assertEqual(self.ask('receipt', body['client_request_id']), self.NOT_THERE)
        moves = PublicStockMovement.objects.count()
        self.assertEqual(self.save('receipt', body, 409).data['error']['message'], VOIDED)
        self.assertEqual((TubePlanReceipt.objects.count(), PublicStockMovement.objects.count()), (1, moves))
        self.save('receipt', self.receipt_body())

    def test_a_receipt_sent_twice_is_registered_once(self):
        body = self.receipt_body()
        self.save('receipt', body)
        self.save('receipt', body)
        self.assertEqual(TubePlanReceipt.objects.count(), 1)

    def test_it_waits_for_a_save_that_is_still_running(self):
        for kind, lock in (('dispatch', 'plan-dispatch'), ('receipt', 'plan-receipt'),
                           ('dispatch', 'sewing-group-action'), ('receipt', 'sewing-group-action')):
            with self.subTest(kind=kind, lock=lock):
                request_id, saving = str(uuid.uuid4()), connection.copy()
                self.addCleanup(saving.close)
                saving.set_autocommit(False)
                with patch('apps.outsourcing.material_flow.connection', saving):
                    lock_request(lock, request_id)
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '300ms'")
                response = self.client.get(f'{BASE}request-result/{request_id}/', {'kind': kind})
                self.assertEqual(response.status_code, 503)
                saving.rollback()
                self.assertEqual(self.ask(kind, request_id), self.NOT_THERE)

    def test_it_has_to_be_told_which_kind(self):
        for query in ({}, {'kind': 'pickup'}):
            self.assertEqual(self.client.get(f'{BASE}request-result/{uuid.uuid4()}/', query).status_code, 400)


@override_settings(**SETTINGS)
class OnlyLookingResultTests(ResultFixture, APITestCase):
    codes = (VIEW,)

    def test_someone_who_registers_nothing_cannot_ask(self):
        self.assertEqual(self.client.get(f'{BASE}request-result/{uuid.uuid4()}/', {'kind': 'dispatch'}).status_code, 403)


@override_settings(**SETTINGS)
class MergedRequestResultTests(MergedFixture, ResultFixture, APITestCase):
    def dispatch_body(self, quantity=5):
        return {**self.head(), 'products': [{'plan_id': str(self.plans[self.product_line.pk].pk), 'batches': [self.cut(quantity)]}]}

    def receipt_body(self, quantity=5):
        plan = self.plans[self.second_line.pk]
        return {'client_request_id': str(uuid.uuid4()), 'receipt_date': str(timezone.localdate()),
                'warehouse_id': str(self.semi_zone.warehouse_id),
                'products': [{'plan_id': str(plan.pk), 'lines': self.received(plan.lines.get().pk, quantity)}]}

    def test_a_merged_registration_is_found_and_forgotten_once_voided(self):
        root = str(self.plans[self.product_line.pk].sewing_group_id or self.plans[self.product_line.pk].pk)
        for kind, body in self.bodies():
            with self.subTest(kind=kind):
                other = {'dispatch': 'receipt', 'receipt': 'dispatch'}[kind]
                self.assertEqual(self.ask(kind, body['client_request_id']), self.NOT_THERE)
                self.save(kind, body)
                self.save(kind, body)
                self.assertEqual(self.ask(kind, body['client_request_id']), {'registered': True, 'order_id': root})
                self.assertEqual(self.ask(other, body['client_request_id']), self.NOT_THERE)
                record = SewingGroupRecord.objects.get(client_request_id=body['client_request_id'])
                self.void(kind, record)
                self.assertEqual(self.ask(kind, body['client_request_id']), self.NOT_THERE)
                moves = PublicStockMovement.objects.count()
                self.assertEqual(self.save(kind, body, 409).data['error']['message'], VOIDED)
                self.assertEqual(PublicStockMovement.objects.count(), moves)

    def test_someone_elses_merged_registration_is_not_his(self):
        for kind, body in self.bodies():
            self.save(kind, body)
            SewingGroupRecord.objects.update(actor_employee=self.employee)
            self.assertEqual(self.ask(kind, body['client_request_id']), self.NOT_THERE)
