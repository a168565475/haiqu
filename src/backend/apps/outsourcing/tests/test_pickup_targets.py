"""登记拉货前看的“送到哪、能拉多少”，和登记完问的“上一笔登记上没有”。"""
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.access_control.production_role_templates import templates
from apps.outsourcing.material_flow import lock_request
from apps.outsourcing.models import TubeOutsourcingLine, TubeOutsourcingOrder
from apps.outsourcing.plan_models import SewingGroupRecord

from . import test_part_flow_plan_api as part_flow
from . import test_pickup_flow as flow
from .test_part_flow_plan_api import BASE
from .test_sewing_group import SewingGroupFixture
from .test_sewing_part_owner import PartOwnerFixture

PRINT = '/api/v1/cut-piece-printing-orders/'


class TargetsFixture(flow.PickupFixture):
    def targets(self, order=None, expected=200):
        response = self.client.get(f"{PRINT}{(order or self.printing)['id']}/pickup-targets/")
        self.assertEqual(response.status_code, expected, response.data)
        return response.data['data'] if expected == 200 else None

    def only_target(self):
        target, = self.targets()['targets']
        return target

    def send(self, target, quantity):
        """照手机的写法：接口给的编号、版本号、行号原样交回去。"""
        line = next(row for row in target['lines'] if row['component_identity'] == self.component)
        body = self.body(quantity)
        body['inputs'][0]['print_order_line_id'] = line['print_order_line_id']
        return self.client.post(f"{BASE}{target['plan_id']}/plan-dispatch/", body, format='json', HTTP_IF_MATCH=target['etag'])

    def result(self, request_id):
        response = self.client.get(f'{PRINT}pickup-result/{request_id}/')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']['registered']


@override_settings(**flow.SETTINGS)
class PickupTargetsTests(TargetsFixture, APITestCase):
    def test_it_lists_the_sewing_order_and_what_can_be_picked(self):
        data = self.targets()
        self.assertEqual(data['today'], str(timezone.localdate()))
        target, = data['targets']
        self.assertEqual((target['plan_id'], target['available'], target['merged'], target['total'], target['reason']),
                         (self.sewing['id'], True, False, 12, ''))
        self.assertEqual((target['order_number'], target['etag']), (self.sewing['order_number'], self.sewing['etag']))
        self.assertEqual((target['task_number'], target['product_name'], target['color_name']),
                         (self.task.task_number, self.product_line.product_name_snapshot, self.product_line.color_name_snapshot))
        self.assertEqual(target['factory_names'], [self.factory.name])
        self.assertEqual(target['lines'], [{
            'component_identity': self.component, 'print_order_line_id': self.line_id, 'part_name': self.parts[0].part_name,
            'parent_name': '床面', 'unit': '片', 'source_factory_id': str(self.factory.pk),
            'source_factory_name': self.factory.name, 'pickable': 12}])

    def test_what_it_offers_is_what_the_save_accepts(self):
        target = self.only_target()
        self.assertEqual(self.send(target, target['lines'][0]['pickable']).status_code, 200)
        target = self.only_target()
        self.assertEqual((target['available'], target['reason'], target['total']), (False, '没有可拉的', 0))
        self.assertEqual([line['pickable'] for line in target['lines']], [0])  # 可拉是 0 的也列出来

    def test_one_more_than_offered_is_refused(self):
        target = self.only_target()
        self.assertEqual(self.send(target, target['lines'][0]['pickable'] + 1).status_code, 409)
        self.assertEqual(self.registered(), [])

    def test_the_offer_stops_at_what_the_sewing_order_still_needs(self):
        """丝印厂里有 12 片，车缝单只差 10 片：给 10，10 收，11 不收。"""
        TubeOutsourcingLine.objects.filter(order_id=self.sewing['id']).update(quantity=5)
        target = self.only_target()
        self.assertEqual(target['lines'][0]['pickable'], 10)
        self.assertEqual(self.send(target, 11).status_code, 400)
        self.assertEqual(self.send(target, 10).status_code, 200)
        self.assertEqual(self.only_target()['lines'][0]['pickable'], 0)

    def test_a_task_that_stopped_offers_nothing(self):
        """任务停了，登记会被拒，所以这里也不给数，但整页照样打得开。"""
        type(self.task).objects.filter(pk=self.task.pk).update(status='PAUSED')
        target = self.only_target()
        self.assertEqual((target['available'], target['reason'], target['total']), (False, '没有可拉的', 0))
        self.assertEqual(self.send(target, 1).status_code, 400)

    def test_a_product_without_a_sewing_order_is_listed_but_cannot_be_chosen(self):
        TubeOutsourcingOrder.objects.filter(pk=self.sewing['id']).update(status='CANCELLED')
        target = self.only_target()
        self.assertEqual((target['plan_id'], target['available'], target['reason']), (None, False, '还没有车缝单'))
        self.assertEqual((target['order_number'], target['etag'], target['factory_names'], target['total'], target['lines']),
                         ('', '', [], 0, []))
        self.assertEqual((target['task_number'], target['product_name']), (self.task.task_number, self.product_line.product_name_snapshot))

    def test_a_finished_sewing_order_cannot_be_chosen(self):
        TubeOutsourcingOrder.objects.filter(pk=self.sewing['id']).update(status='COMPLETED')
        target = self.only_target()
        self.assertEqual((target['plan_id'], target['available'], target['reason']), (self.sewing['id'], False, '车缝单已结束'))

    def test_the_number_of_queries_does_not_grow_with_the_pieces(self):
        def count():
            with CaptureQueriesContext(connection, ) as queries:
                self.targets()
            return len(queries)

        count()
        one = count()
        line = TubeOutsourcingLine.objects.get(pk=self.line_id)
        other = self.parts[1]
        line.pk, line.bom_line_id, line.component_identity = uuid.uuid4(), other.pk, other.component_identity
        line.save(force_insert=True)
        self.assertEqual(count(), one)
        self.assertEqual(len(self.only_target()['lines']), 2)

    def test_the_detail_says_whether_he_may_pick_up(self):
        def allowed(url):
            return self.client.get(url).data['data']['permissions']['can_pickup']
        self.assertTrue(allowed(f"{PRINT}{self.printing['id']}/"))
        self.assertFalse(allowed(f"{BASE}{self.sewing['id']}/"))  # 拉货从丝印单登记，车缝单上没有这个按钮
        TubeOutsourcingOrder.objects.filter(pk=self.printing['id']).update(status='CANCELLED')
        self.assertFalse(allowed(f"{PRINT}{self.printing['id']}/"))

    def test_pickup_result_knows_his_own_registration(self):
        body = self.body(5)
        self.assertFalse(self.result(body['client_request_id']))
        self.assertEqual(self.post(body).status_code, 200)
        self.assertTrue(self.result(body['client_request_id']))

    def test_pickup_result_forgets_a_voided_one(self):
        """仓库作废了的不算登记过：手机再登记一次，会听到“这一笔已被作废，请重新登记。”。"""
        body = self.body(5)
        self.assertEqual(self.post(body).status_code, 200)
        flow.PickupFlowTests.void(self, self.sewing, TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id']).pk)
        self.assertFalse(self.result(body['client_request_id']))
        self.assertEqual(self.post(body).status_code, 409)

    def test_pickup_result_goes_by_the_batches_still_standing(self):
        """一次分两批登记、作废了第一批：剩下那批还在，和再登记一次时的说法一样，还算登记过。"""
        head = {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate())}
        body = {**head, 'batches': [self.picked(3), self.picked(2)]}
        self.assertEqual(self.post(body).status_code, 200)
        first = TubeOutsourcingOrder.objects.get(client_request_id=head['client_request_id'])
        flow.PickupFlowTests.void(self, self.sewing, first.pk)
        self.assertEqual((self.result(head['client_request_id']), self.post(body).status_code), (True, 200))
        flow.PickupFlowTests.void(self, self.sewing, TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'], status='PROCESSING').pk)
        self.assertEqual((self.result(head['client_request_id']), self.post(body).status_code), (False, 409))

    def test_pickup_result_waits_for_a_save_that_is_still_running(self):
        """手机等不及先断了，那一笔服务器上可能还在存：不能抢先答没登记上，外协会再登一笔。"""
        for kind in ('plan-dispatch', 'sewing-group-action'):  # 单产品、合单各用各的锁
            with self.subTest(kind=kind):
                request_id, saving = str(uuid.uuid4()), connection.copy()
                self.addCleanup(saving.close)
                saving.set_autocommit(False)
                with patch('apps.outsourcing.material_flow.connection', saving):
                    lock_request(kind, request_id)
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '300ms'")
                self.assertEqual(self.client.get(f'{PRINT}pickup-result/{request_id}/').status_code, 503)
                saving.rollback()
                self.assertFalse(self.result(request_id))

    def test_pickup_result_is_false_for_someone_elses_id(self):
        body = self.body(5)
        self.assertEqual(self.post(body).status_code, 200)
        TubeOutsourcingOrder.objects.filter(client_request_id=body['client_request_id']).update(created_by_employee=self.employee)
        self.assertFalse(self.result(body['client_request_id']))

    def test_pickup_result_is_false_for_an_id_used_on_something_else(self):
        """编号是他的，但那一笔不是拉货（是开的单）：不算登记上了。"""
        own = TubeOutsourcingOrder.objects.get(pk=self.printing['id'])
        TubeOutsourcingOrder.objects.filter(pk=own.pk).update(created_by_employee=self.scope_employee)
        self.assertFalse(self.result(own.client_request_id))


@override_settings(**flow.SETTINGS)
class NoPickupTargetsTests(TargetsFixture, APITestCase):
    codes = (flow.VIEW, CUT_PIECE_PRINTING)

    def test_it_needs_pickup_or_dispatch(self):
        self.targets(expected=403)
        self.assertEqual(self.client.get(f'{PRINT}pickup-result/{uuid.uuid4()}/').status_code, 403)
        self.assertFalse(self.client.get(f"{PRINT}{self.printing['id']}/").data['data']['permissions']['can_pickup'])
        self.grant(flow.DISPATCH)
        self.assertEqual(self.only_target()['total'], 12)
        self.assertTrue(self.client.get(f"{PRINT}{self.printing['id']}/").data['data']['permissions']['can_pickup'])


@override_settings(**flow.SETTINGS)
class WholeOutsourcingRoleTests(TargetsFixture, APITestCase):
    """外协岗位的权限一条不少地配上：他还能取消外发单，可取消那一条管不到丝印单，不能因此连单子都打不开。"""
    codes = tuple(row['permission'] for row in templates({name: uuid.uuid4() for name in ('金工车间', '装配车间', '车缝车间')})['OUTSOURCING'])

    def test_he_opens_a_printing_order_and_registers_a_pickup(self):
        self.assertIn('outsourcing.cancel_outsourcingorder', self.codes)
        for status in ('PROCESSING', 'PENDING_DISPATCH'):
            TubeOutsourcingOrder.objects.filter(pk=self.printing['id']).update(status=status)
            response = self.client.get(f"{PRINT}{self.printing['id']}/")
            self.assertEqual(response.status_code, 200, response.data)
            allowed = response.data['data']['permissions']
            self.assertEqual((allowed['can_pickup'], allowed['can_cancel'], allowed['can_dispatch']), (True, False, False))
        target = self.only_target()
        self.assertEqual(self.send(target, target['total']).status_code, 200)

    def test_he_creates_a_printing_order(self):
        TubeOutsourcingOrder.objects.filter(pk=self.printing['id']).update(status='CANCELLED')
        self.create_print_plan(self.factory)  # 里面核对了 201


@override_settings(**flow.SETTINGS)
class NoPrintingTargetsTests(TargetsFixture, APITestCase):
    codes = (flow.VIEW, flow.PICKUP_PRINTED_PIECES)

    def test_it_also_needs_the_printing_right(self):
        self.targets(expected=403)


@override_settings(**flow.SETTINGS)
class WarehouseTargetsTests(TargetsFixture, APITestCase):
    """仓库有发料权限、没有丝印办理：从外发单详情打开丝印单，不该说能登记拉货。"""
    codes = (flow.DISPATCH,)

    def test_the_detail_and_the_targets_say_the_same(self):
        detail = self.client.get(f"{BASE}{self.printing['id']}/", {'warehouse_stage': 'all'})
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertFalse(detail.data['data']['permissions']['can_pickup'])
        self.targets(expected=403)
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')  # 办丝印，但只办本人跟的
        self.assertFalse(self.client.get(f"{BASE}{self.printing['id']}/", {'warehouse_stage': 'all'}).data['data']['permissions']['can_pickup'])
        self.targets(expected=404)
        self.task.followers.add(self.scope_employee)
        self.assertTrue(self.client.get(f"{BASE}{self.printing['id']}/", {'warehouse_stage': 'all'}).data['data']['permissions']['can_pickup'])
        self.targets()


@override_settings(**flow.SETTINGS)
class InHouseSewingTests(TargetsFixture, APITestCase):
    sewing_assignment = part_flow.PartFlowPlanApiTests.sewing_assignment

    def create_sewing(self):
        response = self.sewing_assignment()
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['data']

    def test_a_sewing_order_done_in_house_cannot_be_chosen(self):
        target = self.only_target()
        self.assertEqual((target['plan_id'], target['available'], target['reason']), (self.sewing['id'], False, '车缝在本厂做'))


@override_settings(**flow.SETTINGS)
class PartlyInHouseTests(InHouseSewingTests):
    """裁片所在的部位本厂做，别的部位外发：这一片送不过去，不给数。"""

    def create_sewing(self):
        response = self.sewing_assignment(external=True)
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['data']

    def test_a_sewing_order_done_in_house_cannot_be_chosen(self):
        target = self.only_target()
        self.assertEqual((target['available'], target['reason'], target['total']), (False, '没有可拉的', 0))
        self.assertEqual(self.send(target, 1).status_code, 400)


@override_settings(**flow.SETTINGS)
class MergedTargetsTests(TargetsFixture, SewingGroupFixture, APITestCase):
    create_sewing = flow.MergedPickupTests.create_sewing
    merged = flow.MergedPickupTests.merged

    def test_a_merged_sewing_order_is_marked(self):
        target = self.only_target()
        self.assertEqual((target['merged'], target['available'], target['total']), (True, True, 12))
        self.assertEqual(target['order_number'], self.sewing['order_number'])
        body = self.merged(target['total'])
        body['products'][0]['plan_id'] = target['plan_id']
        response = self.client.post(f"{BASE}{target['plan_id']}/plan-dispatch/", body, format='json', HTTP_IF_MATCH=target['etag'])
        self.assertEqual(response.status_code, 200, response.data)

    def test_pickup_result_knows_a_merged_registration(self):
        body = self.merged(5)
        self.assertFalse(self.result(body['client_request_id']))
        self.assertEqual(self.post(body).status_code, 200)
        self.assertTrue(self.result(body['client_request_id']))
        SewingGroupRecord.objects.update(voided_at=timezone.now())
        self.assertFalse(self.result(body['client_request_id']))


@override_settings(**flow.SETTINGS)
class MergedPrintingTests(TargetsFixture, SewingGroupFixture, APITestCase):
    """丝印合单：几款就几个去向，按任务单行号排；从哪一款点进来都一样。"""

    def create_sewing(self):
        order = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(order.status_code, 201, order.data)
        return order.data['data']

    def create_print_plan(self, factory, *, product_ref=None):
        products = []
        for product, piece in ((self.schedule_product, self.parts[0]), (self.second_product, self.second_piece)):
            ref = {'product_line_id': str(product.product_line_id)}
            context = self.client.get(PRINT + 'source-context/', {**ref, 'craft_id': str(self.print_craft.pk)}).data['data']
            row = next(row for row in context['rows'] if row['component_identity'] == str(piece.component_identity))
            products.append({**ref, 'source_kind': 'CUTTING', 'source_revision': context['source_revision'], 'lines': [
                {'component_identity': row['component_identity'], 'quantity': row['order_required'], 'unit_price': '0.50',
                 'factory_id': str(factory.pk)}]})
        today = str(timezone.localdate())
        response = self.client.post(PRINT, {'products': products, 'is_plan': True, 'planned_dispatch_date': today,
            'expected_return_date': today, 'client_request_id': str(uuid.uuid4()), 'craft_id': str(self.print_craft.pk)}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['data']

    def send_to_printer(self, printing, factory, quantity):
        return printing  # 还没发到丝印厂

    def test_each_colour_is_a_target_in_task_order(self):
        members = self.printing['sewing_products']
        self.assertEqual(len(members), 2)
        for member in members:
            targets = self.targets(member)['targets']
            self.assertEqual([target['lines'][0]['component_identity'] for target in targets],
                             [str(self.parts[0].component_identity), str(self.second_piece.component_identity)])
            self.assertEqual({target['reason'] for target in targets}, {'没有可拉的'})

    def test_the_detail_lists_every_colour_like_a_sewing_order_does(self):
        """App 靠这几个字段知道一张合单有几个颜色、各是哪张。丝印单、车缝单给的一样。"""
        needed = {'id', 'order_number', 'status', 'product_name', 'product_color_display', 'etag'}
        for url, order in ((PRINT, self.printing), (BASE, self.sewing)):
            for member in order['sewing_products']:
                data = self.client.get(f"{url}{member['id']}/").data['data']
                self.assertEqual(data['sewing_group_id'], order['id'])
                self.assertEqual([row['id'] for row in data['sewing_products']], [row['id'] for row in order['sewing_products']])
                for row in data['sewing_products']:
                    self.assertLessEqual(needed, set(row))


@override_settings(**flow.SETTINGS)
class SeveralSewingOrdersTests(PartOwnerFixture, TargetsFixture, APITestCase):
    """同一款的部位分两张车缝单外发：只给要这一片的那张。"""

    def create_sewing(self):
        self.add_parts()
        order = self.outsource(self.part).data['data']
        self.assertEqual(self.outsource(self.bag).status_code, 201)
        return order

    def test_the_order_that_needs_the_piece_is_the_target(self):
        target = self.only_target()
        self.assertEqual((target['plan_id'], target['available'], target['total']), (self.sewing['id'], True, 12))
        self.assertEqual(self.send(target, 12).status_code, 200)
