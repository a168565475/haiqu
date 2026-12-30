"""手机登记前看的数：每个颜色每种裁片能发多少、每个部位还差多少。给出去的数，保存那一步必须收。"""
import uuid

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import WarehouseZone
from apps.outsourcing.models import OutsourcingFactory, TubeOutsourcingLine, TubeOutsourcingOrder

from .test_cut_dispatch_flow import RETURN, CutDispatchFixture
from .test_part_flow_plan_api import BASE
from .test_pickup_flow import DISPATCH, SETTINGS, VIEW
from .test_sewing_group import SewingGroupFixture
from .test_sewing_part_owner import PartOwnerFixture
from .test_sewing_part_owner import PartOwnerFixture

IN_HOUSE = {'sewing_part_assignments': {'internal': [], 'has_external': False, 'internal_factory_id': None}}


class FieldTargetsFixture(CutDispatchFixture):
    def get(self, action, *, plan=None, expected=200, **query):
        response = self.client.get(f"{BASE}{(plan or self.sewing)['id']}/{action}/", query)
        self.assertEqual(response.status_code, expected, response.data)
        return response.data['data'] if expected == 200 else response.data['error']

    def cut_targets(self, **query):
        return self.get('cut-dispatch-targets', **query)

    def receipt_targets(self, **query):
        return self.get('receipt-targets', **query)

    def send(self, product, quantities):
        """照手机的写法：接口给的单号、版本号、裁片原样交回去。"""
        return self.post({**self.head(), 'source_kind': 'CUTTING', 'inputs': [
            {'component_identity': key, 'quantity': quantity} for key, quantity in quantities.items()]},
            plan={'id': product['order_id'], 'etag': product['etag']})

    def queries(self, call):
        call()  # 第一次有权限、工艺这些缓存要装
        with CaptureQueriesContext(connection) as seen:
            call()
        return len(seen)


class MergedFixture(FieldTargetsFixture, SewingGroupFixture):
    def create_sewing(self):
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.plans = {line.pk: TubeOutsourcingOrder.objects.get(is_plan=True, product_line=line)
                      for line in (self.product_line, self.second_line)}
        return response.data['data']

    def change(self, line, **values):
        TubeOutsourcingOrder.objects.filter(pk=self.plans[line.pk].pk).update(**values)


@override_settings(**SETTINGS)
class CutDispatchTargetsTests(FieldTargetsFixture, APITestCase):
    def rows(self):
        product, = self.cut_targets()['products']
        return {row['component_identity']: row for row in product['inputs']}

    def test_it_lists_every_piece_and_how_many_can_go(self):
        data = self.cut_targets()
        product = data['products'][0]
        first, second, cotton = self.parts[0], self.parts[1], self.cotton
        self.assertEqual({key: data[key] for key in ('today', 'group', 'factory_names')},
                         {'today': str(timezone.localdate()), 'group': False, 'factory_names': [self.factory.name]})
        self.assertEqual({key: product[key] for key in ('plan_id', 'order_id', 'etag', 'product_name', 'color_name')}, {
            'plan_id': self.sewing['id'], 'order_id': self.sewing['id'], 'etag': self.sewing['etag'],
            'product_name': self.product_line.product_name_snapshot, 'color_name': self.product_line.color_name_snapshot})
        self.assertCountEqual(product['inputs'], [
            {'component_identity': str(piece.component_identity), 'name': piece.part_name, 'parent_name': '床面', 'unit': '片',
             'target_quantity': target, 'dispatched_quantity': 0, 'max_quantity': target, 'blocker': ''}
            for piece, target in ((first, 200), (second, 200), (cotton, 100))])

    def test_everything_it_offers_is_accepted_and_the_next_look_is_right(self):
        product, = self.cut_targets()['products']
        self.assertEqual(self.send(product, {self.component: 30}).status_code, 200)
        row = self.rows()[self.component]
        self.assertEqual((row['target_quantity'], row['dispatched_quantity'], row['max_quantity']), (200, 30, 170))
        product, = self.cut_targets()['products']
        self.assertEqual(self.send(product, {row['component_identity']: row['max_quantity'] for row in product['inputs']}).status_code, 200)
        self.assertEqual({row['max_quantity'] for row in self.rows().values()}, {0})  # 发完了的也照列
        self.assertEqual(len(self.rows()), 3)

    def test_one_more_than_offered_is_refused(self):
        """应发只剩这么多、裁床只剩这么多，两种上限都是给多少收多少。"""
        for quantity, offered, refused in ((60, 120, 400), (150, 200, 409)):  # 应发 120；应发 300 而裁床只裁 200
            with self.subTest(offered=offered):
                TubeOutsourcingLine.objects.filter(order_id=self.sewing['id']).update(quantity=quantity)
                product, = self.cut_targets()['products']
                self.assertEqual(self.rows()[self.component]['max_quantity'], offered)
                self.assertEqual(self.send(product, {self.component: offered + 1}).status_code, refused)
                self.assertEqual(self.sent(), [])
        product, = self.cut_targets()['products']
        self.assertEqual(self.send(product, {self.component: 200}).status_code, 200)

    def test_a_piece_that_has_to_be_printed_is_not_listed(self):
        self.client.force_authenticate(self.user)
        self.create_print_plan(self.factory)
        self.client.force_authenticate(self.scope_user)
        self.assertEqual(set(self.rows()), {self.component, str(self.cotton.component_identity)})

    def stopped(self, status):
        """一片都不能发、说得出原因，而且真去登记也是被拒的；这一页照样打得开。"""
        product, = self.cut_targets()['products']
        row = next(row for row in product['inputs'] if row['component_identity'] == self.component)
        self.assertEqual(row['max_quantity'], 0)
        self.assertTrue(row['blocker'])
        self.assertEqual(self.send(product, {self.component: 1}).status_code, status)
        return row['blocker']

    def test_a_task_that_stopped_offers_nothing_and_says_why(self):
        type(self.task).objects.filter(pk=self.task.pk).update(status='PAUSED')
        self.assertEqual(self.stopped(400), '当前生产任务状态不能新建外发单。')

    def test_a_product_no_longer_scheduled_for_sewing_out_offers_nothing(self):
        self.schedule_product.crafts.filter(craft=self.external_sewing).update(
            removed_at=timezone.now(), removed_by_employee=self.employee)
        self.assertEqual(self.stopped(400), '未找到所选有效外发工艺，请先完善计划。')

    def test_a_factory_that_was_closed_offers_nothing(self):
        OutsourcingFactory.objects.filter(pk=self.factory.pk).update(status='DISABLED')
        self.stopped(400)

    def test_a_bom_that_changed_afterwards_offers_nothing(self):
        type(self.parts[1]).objects.filter(pk=self.parts[1].pk).update(specification='99*99')
        self.stopped(409)

    def test_a_bom_waiting_to_be_confirmed_again_offers_nothing(self):
        type(self.bom).objects.filter(pk=self.bom.pk).update(status='PENDING_CONFIRMATION')
        self.assertIn('BOM', self.stopped(409))

    def test_only_sewing_orders_made_from_cut_pieces_have_it(self):
        self.client.force_authenticate(self.user)
        printing = self.create_print_plan(self.factory)
        self.cut_targets(plan=printing, expected=404)
        self.receipt_targets(plan=printing, expected=404)
        TubeOutsourcingOrder.objects.filter(pk=printing['id']).update(status='CANCELLED')
        on_parts = self.create_part_plan('SEWING', self.print_craft)
        self.cut_targets(plan=on_parts, expected=404)
        self.receipt_targets(plan=on_parts, expected=404)

    def test_a_cancelled_order_lists_nothing(self):
        TubeOutsourcingOrder.objects.filter(pk=self.sewing['id']).update(status='CANCELLED')
        self.assertEqual(self.cut_targets()['products'], [])

    def test_it_does_not_let_him_receive(self):
        self.receipt_targets(expected=403)


@override_settings(**SETTINGS)
class DispatchHolderTargetsTests(FieldTargetsFixture, APITestCase):
    codes = (DISPATCH,)

    def test_a_dispatch_holder_sees_the_same_numbers(self):
        product, = self.cut_targets()['products']
        self.assertEqual({row['max_quantity'] for row in product['inputs']}, {200, 100})
        self.assertEqual(self.send(product, {self.component: 200}).status_code, 200)


@override_settings(**SETTINGS)
class OnlyLookingTests(FieldTargetsFixture, APITestCase):
    codes = (VIEW,)

    def test_seeing_the_order_is_not_enough(self):
        self.cut_targets(expected=403)
        self.receipt_targets(expected=403)


@override_settings(**SETTINGS)
class MergedCutDispatchTargetsTests(MergedFixture, APITestCase):
    def colours(self, **query):
        data = self.cut_targets(**query)
        return data['group'], [product['plan_id'] for product in data['products']]

    def test_every_colour_is_listed_whichever_one_is_opened(self):
        both = [str(self.plans[line.pk].pk) for line in (self.product_line, self.second_line)]
        self.assertEqual(self.colours(), (True, both))
        self.assertEqual(self.colours(plan={'id': both[1]}), (True, both))
        self.assertEqual(self.colours(plan={'id': both[1]}, only=1), (True, both[1:]))  # 还是合单，要按合单的写法提交

    def test_a_merged_registration_with_the_offered_numbers_is_accepted(self):
        first, second = self.cut_targets()['products']
        body = {**self.head(), 'products': [{'plan_id': product['plan_id'], 'batches': [{'source_kind': 'CUTTING', 'inputs': [
            {'component_identity': row['component_identity'], 'quantity': row['max_quantity']} for row in product['inputs']]}]}
            for product in (first, second)]}
        body['products'][1]['batches'][0]['inputs'][0]['quantity'] += 1
        plan = {'id': second['order_id'], 'etag': second['etag']}
        self.assertEqual(self.post(body, plan=plan).status_code, 400)
        self.assertEqual(self.sent(), [])
        body['products'][1]['batches'][0]['inputs'][0]['quantity'] -= 1
        response = self.post(body, plan=plan)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual({row['max_quantity'] for product in self.cut_targets()['products'] for row in product['inputs']}, {0})

    def test_only_the_colours_filled_in_change(self):
        first, second = self.cut_targets()['products']
        self.assertEqual(self.post({**self.head(), 'products': [{'plan_id': second['plan_id'], 'batches': [
            {'source_kind': 'CUTTING', 'inputs': [{'component_identity': second['inputs'][0]['component_identity'], 'quantity': 7}]}]}]},
            plan={'id': first['order_id'], 'etag': first['etag']}).status_code, 200)
        after = self.cut_targets()['products']
        self.assertEqual(after[0]['inputs'], first['inputs'])
        self.assertEqual([row['dispatched_quantity'] for row in after[1]['inputs']], [7])

    def test_a_colour_sewn_in_house_or_cancelled_is_left_out(self):
        rest = str(self.plans[self.product_line.pk].pk)
        self.change(self.second_line, source_snapshot={**self.plans[self.second_line.pk].source_snapshot, **IN_HOUSE})
        self.assertEqual(self.colours(), (True, [rest]))
        self.assertEqual(self.colours(plan={'id': str(self.plans[self.second_line.pk].pk)}), (True, [rest]))
        self.change(self.second_line, source_snapshot=self.plans[self.second_line.pk].source_snapshot, status='CANCELLED')
        self.assertEqual(self.colours(), (True, [rest]))

    def test_one_colour_taken_off_the_schedule_does_not_stop_the_other(self):
        removed = {'removed_at': timezone.now(), 'removed_by_employee': self.employee}
        self.second_product.crafts.update(**removed)
        type(self.second_product).objects.filter(pk=self.second_product.pk).update(**removed)
        first, second = self.cut_targets()['products']
        self.assertEqual({(row['max_quantity'], row['blocker']) for row in second['inputs']}, {(0, '排产已变更，请在电脑上核对。')})
        self.assertEqual({row['blocker'] for row in first['inputs']}, {''})
        self.assertTrue(all(row['max_quantity'] for row in first['inputs']))

    def test_more_colours_do_not_mean_more_queries(self):
        """两个颜色四种裁片，和一个颜色一种裁片，查的次数一样。"""
        second = {'id': str(self.plans[self.second_line.pk].pk)}
        self.assertEqual(self.queries(lambda: self.cut_targets(plan=second)), self.queries(lambda: self.cut_targets(plan=second, only=1)))


class ReceiptFixture(FieldTargetsFixture):
    """仓管那样的：能登记回货，没有查看外发单的权限。"""

    codes = (RETURN,)

    def receive(self, product, quantity, *, zone, merged=False, **more):
        lines = [{'order_line_id': line['order_line_id'], 'received_quantity': quantity, 'zone_id': str(zone.pk)} for line in product['lines']]
        head = {'client_request_id': str(uuid.uuid4()), 'receipt_date': str(timezone.localdate()), 'warehouse_id': str(zone.warehouse_id)}
        body = {**head, 'products': [{'plan_id': product['plan_id'], 'lines': lines}]} if merged else {**head, 'lines': lines}
        response = self.post({**body, **more}, plan={'id': product['order_id'], 'etag': product['etag']}, action='plan-receipt')
        self.assertEqual(response.status_code, 200, response.data)


@override_settings(**SETTINGS)
class ReceiptTargetsTests(ReceiptFixture, APITestCase):
    def line(self):
        product, = self.receipt_targets()['products']
        line, = product['lines']
        return product, line

    def test_it_lists_every_part_and_how_many_are_missing(self):
        data = self.receipt_targets()
        product, line = self.line()
        self.assertEqual((data['today'], data['group']), (str(timezone.localdate()), False))
        self.assertEqual({key: product[key] for key in ('plan_id', 'order_id', 'etag', 'product_name', 'color_name')}, {
            'plan_id': self.sewing['id'], 'order_id': self.sewing['id'], 'etag': self.sewing['etag'],
            'product_name': self.product_line.product_name_snapshot, 'color_name': self.product_line.color_name_snapshot})
        self.assertEqual(line, {'order_line_id': self.sewing['lines'][0]['id'], 'name': '床面', 'factory_name': self.factory.name,
                                'unit': '个', 'plan_quantity': 100, 'received_quantity': 0, 'remaining_quantity': 100})

    def test_more_than_planned_can_come_back_and_nothing_goes_below_zero(self):
        for quantity, received, remaining in ((40, 40, 60), (65, 105, 0)):
            self.receive(self.line()[0], quantity, zone=self.semi_zone)
            line = self.line()[1]
            self.assertEqual((line['received_quantity'], line['remaining_quantity']), (received, remaining))

    def places(self):
        data = self.receipt_targets()
        names = {warehouse['id']: warehouse['name'] for warehouse in data['warehouses']}
        return data, names.get(data['default_warehouse_id'])

    def test_it_goes_into_the_finished_fabric_warehouse_by_default(self):
        """和电脑端一样：有成品布面仓就它，没有就第一个。"""
        warehouse = self.semi_zone.warehouse
        data, name = self.places()
        self.assertEqual(data['default_warehouse_id'], data['warehouses'][0]['id'])
        type(warehouse).objects.filter(pk=warehouse.pk).update(warehouse_name='成品布面仓')
        data, name = self.places()
        self.assertEqual((name, data['default_zone_id']), ('成品布面仓', str(self.semi_zone.pk)))
        self.assertIn({'id': str(warehouse.pk), 'name': '成品布面仓',
                       'zones': [{'id': str(self.semi_zone.pk), 'name': self.semi_zone.zone_name}]}, data['warehouses'])

    def test_with_two_places_in_the_warehouse_he_has_to_choose(self):
        type(self.semi_zone.warehouse).objects.filter(pk=self.semi_zone.warehouse_id).update(warehouse_name='成品布面仓')
        WarehouseZone.objects.create(warehouse=self.semi_zone.warehouse, zone_name='二区')
        data, name = self.places()
        self.assertEqual((name, data['default_zone_id']), ('成品布面仓', None))
        zones = next(row['zones'] for row in data['warehouses'] if row['id'] == data['default_warehouse_id'])
        self.assertEqual(len(zones), 2)

    def test_without_any_place_to_put_it_the_page_still_opens(self):
        WarehouseZone.objects.update(status='DISABLED')
        data = self.receipt_targets()
        self.assertEqual((data['warehouses'], data['default_warehouse_id'], data['default_zone_id'], len(data['products'])), ([], None, None, 1))

    def test_the_warehouse_way_in_works_too(self):
        self.assertEqual(len(self.receipt_targets(warehouse_stage='all')['products']), 1)
        self.cut_targets(expected=403)


@override_settings(**SETTINGS)
class MergedReceiptTargetsTests(MergedFixture, ReceiptFixture, APITestCase):
    def test_each_colour_keeps_its_own_numbers(self):
        first, second = self.receipt_targets()['products']
        self.receive(second, 30, zone=self.semi_zone, merged=True)
        data = self.receipt_targets()
        self.assertTrue(data['group'])
        self.assertEqual([[line['remaining_quantity'] for line in product['lines']] for product in data['products']], [[100], [70]])
        one = self.receipt_targets(plan={'id': second['plan_id']}, only=1)
        self.assertEqual((one['group'], [product['plan_id'] for product in one['products']]), (True, [second['plan_id']]))

    def test_a_colour_sewn_in_house_is_left_out(self):
        self.change(self.second_line, source_snapshot={**self.plans[self.second_line.pk].source_snapshot, **IN_HOUSE})
        self.assertEqual([product['plan_id'] for product in self.receipt_targets()['products']], [str(self.plans[self.product_line.pk].pk)])

    def test_more_colours_do_not_mean_more_queries(self):
        self.assertEqual(self.queries(self.receipt_targets), self.queries(lambda: self.receipt_targets(only=1)))


@override_settings(**SETTINGS)
class SeveralSewingOrdersTests(PartOwnerFixture, FieldTargetsFixture, APITestCase):
    """同一款的部位分两张车缝单外发：每张只列自己的，各发各的、各收各的。"""

    codes = (VIEW, DISPATCH, RETURN)

    def create_sewing(self):
        self.add_parts()
        self.bag_order = self.outsource(self.bag).data['data']
        return self.outsource(self.part).data['data']

    def numbers(self, plan):
        product, = self.get('cut-dispatch-targets', plan=plan)['products']
        return product, {row['component_identity']: row['max_quantity'] for row in product['inputs']}

    def test_each_order_offers_only_its_own_pieces(self):
        seat, bag = ({str(self.parts[0].component_identity): 200, str(self.cotton.component_identity): 100},
                     {str(self.parts[1].component_identity): 200})
        for plan, pieces, refused in ((self.sewing, seat, 201), (self.bag_order, bag, 201)):
            product, offered = self.numbers(plan)
            self.assertEqual((product['plan_id'], offered), (plan['id'], pieces))
            key = next(iter(pieces))
            self.assertEqual(self.send(product, {key: refused}).status_code, 400)
        product, offered = self.numbers(self.sewing)
        self.assertEqual(self.send(product, offered).status_code, 200)
        self.assertEqual(set(self.numbers(self.sewing)[1].values()), {0})
        product, offered = self.numbers(self.bag_order)  # 另一张不受影响
        self.assertEqual(offered, bag)
        self.assertEqual(self.send(product, offered).status_code, 200)

    def test_each_order_receives_only_its_own_parts(self):
        for plan, name in ((self.sewing, '床面'), (self.bag_order, '外袋')):
            product, = self.get('receipt-targets', plan=plan)['products']
            self.assertEqual([(line['name'], line['remaining_quantity']) for line in product['lines']], [(name, 100)])


@override_settings(**SETTINGS)
class SeveralSewingOrdersTests(PartOwnerFixture, FieldTargetsFixture, APITestCase):
    """同一款的部位分两张车缝单外发：各看各的裁片，发一张不影响另一张。"""

    def create_sewing(self):
        self.add_parts()
        first, second = self.outsource(self.part), self.outsource(self.bag)
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.other = second.data['data']
        return first.data['data']

    def offered(self, plan):
        product, = self.get('cut-dispatch-targets', plan=plan)['products']
        return product, {row['component_identity']: row['max_quantity'] for row in product['inputs']}

    def test_each_order_offers_its_own_pieces_and_they_are_accepted(self):
        first, cotton = str(self.parts[0].component_identity), str(self.cotton.component_identity)
        bag = str(self.parts[1].component_identity)
        product, pieces = self.offered(self.sewing)
        self.assertEqual(pieces, {first: 200, cotton: 100})
        self.assertEqual(self.send(product, {bag: 1}).status_code, 400)  # 别的单的裁片
        self.assertEqual(self.send(product, pieces).status_code, 200)
        self.assertEqual(self.offered(self.sewing)[1], {first: 0, cotton: 0})

        product, pieces = self.offered(self.other)
        self.assertEqual(pieces, {bag: 200})
        self.assertEqual(self.send(product, {bag: 201}).status_code, 400)
        self.assertEqual(self.send(product, pieces).status_code, 200)
        self.assertEqual(self.offered(self.other)[1], {bag: 0})
