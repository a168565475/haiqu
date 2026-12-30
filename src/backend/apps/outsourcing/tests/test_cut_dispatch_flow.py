"""只有裁床发料权限的人登记“裁床直接发给车缝厂”：这一种放行，带库位、带辅料、别的来源一概不放行。"""
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING, DISPATCH_CUT_PIECES, PICKUP_PRINTED_PIECES
from apps.inventory.models import MaterialStockMovement, PublicStockMovement
from apps.outsourcing.models import TubeOutsourcingInput, TubeOutsourcingOrder
from apps.outsourcing.plan_models import SewingGroupRecord

from .test_part_flow_plan_api import BASE, PartFlowPlanFixture
from .test_pickup_flow import DISPATCH, SETTINGS, VIEW, PickupFixture
from .test_sewing_group import SewingGroupFixture

RETURN = 'outsourcing.confirm_return_outsourcingorder'
CUT_ONLY = '当前账号只能登记裁床直接发给车缝厂的裁片。'
PICKUP_ONLY = '当前账号只能登记从丝印厂拉走送车缝。'


class CutDispatchFixture(PartFlowPlanFixture):
    """一张车缝单，裁片还没发；账号是外协那样的：能看、能登记裁床发料，没有发料权限。"""

    codes = (VIEW, DISPATCH_CUT_PIECES)

    def setUp(self):
        super().setUp()
        self.sewing = self.create_sewing()
        self.component = str(self.parts[1].component_identity)
        self.scoped_actor()
        for code in self.codes:
            self.grant(code)

    def create_sewing(self):
        return self.create_part_plan()

    def cut(self, quantity, **extra):
        return {'source_kind': 'CUTTING', 'inputs': [{'component_identity': self.component, 'quantity': quantity}], **extra}

    def head(self):
        return {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate())}

    def post(self, body, *, plan=None, action='plan-dispatch'):
        plan = plan or self.sewing
        return self.client.post(f"{BASE}{plan['id']}/{action}/", body, format='json', HTTP_IF_MATCH=plan['etag'])

    def sent(self):
        return list(TubeOutsourcingInput.objects.order_by('created_at').values_list('source_kind', 'quantity'))

    def detail(self, **query):
        response = self.client.get(f"{BASE}{self.sewing['id']}/", query)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def refused(self, body, message, **more):
        """不放行，而且一点痕迹都不留。"""
        def written():
            return (PublicStockMovement.objects.count(), MaterialStockMovement.objects.count(), TubeOutsourcingInput.objects.count(),
                    TubeOutsourcingOrder.objects.count(), SewingGroupRecord.objects.count())
        before = written()
        response = self.post(body, **more)
        self.assertEqual((response.status_code, response.data['error']['message']), (403, message))
        self.assertEqual(written(), before)

    def materials(self):
        return [{'bom_line_id': str(self.cotton.fabric_source_line_id), 'factory_id': str(self.factory.pk),
                 'quantity': '1', 'zone_id': str(self.raw_zone.pk)}]


@override_settings(**SETTINGS)
class CutDispatchFlowTests(CutDispatchFixture, APITestCase):
    def test_a_cut_dispatcher_sends_from_the_cutting_table(self):
        moves = PublicStockMovement.objects.count()
        response = self.post({**self.head(), **self.cut(30), 'remark': '上午发的'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((self.sent(), response.data['data']['status']), ([('CUTTING', 30)], 'PROCESSING'))
        self.assertEqual(PublicStockMovement.objects.count(), moves)  # 裁床直接发走，不进出仓库
        batch = TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'])
        self.assertEqual((batch.created_by_employee, batch.source_kind, batch.remark), (self.scope_employee, 'CUTTING', '上午发的'))

    def test_the_batches_form_is_allowed_when_every_batch_is_from_the_cutting_table(self):
        self.assertEqual(self.post({**self.head(), 'batches': [self.cut(3)]}).status_code, 200)
        self.assertEqual(self.sent(), [('CUTTING', 3)])

    def test_the_same_request_twice_is_registered_once(self):
        body = {**self.head(), **self.cut(5)}
        self.assertEqual([self.post(body).status_code for _ in range(2)], [200, 200])
        self.assertEqual(self.sent(), [('CUTTING', 5)])

    def test_nothing_else_may_be_sent(self):
        stock = {'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk)}
        line = {'component_identity': str(self.part.component_identity), 'factory_id': str(self.factory.pk), 'quantity': 1}
        printed = [{'component_identity': self.component, 'print_order_line_id': str(uuid.uuid4()), 'quantity': 1}]
        for name, source in {
            '带库位': self.cut(1, zone_id=str(self.semi_zone.pk)),
            '带辅料': self.cut(1, materials=self.materials(), material_source_revision='0' * 64),
            '从库存发': self.cut(1, **stock),
            '从加工点发': {'source_kind': 'PROCESSOR', 'inputs': printed},
            '发的是部位': {'source_kind': 'CUTTING', 'lines': [line]},
        }.items():
            with self.subTest(name):
                self.refused({**self.head(), **source}, CUT_ONLY)
                self.refused({**self.head(), 'batches': [source]}, CUT_ONLY)
                if source.get('source_kind') != 'CUTTING':
                    self.refused({**self.head(), 'batches': [self.cut(1), source]}, CUT_ONLY)

    def test_it_opens_no_other_door(self):
        """回货、发料来源、更正、合单辅料还是只认原来的权限。"""
        line = self.sewing['lines'][0]['id']
        receipt = {'client_request_id': str(uuid.uuid4()), 'receipt_date': str(timezone.localdate()),
                   'warehouse_id': str(self.semi_zone.warehouse_id),
                   'lines': [{'order_line_id': line, 'received_quantity': 1, 'zone_id': str(self.semi_zone.pk)}]}
        moves = PublicStockMovement.objects.count()
        self.assertEqual(self.post(receipt, action='plan-receipt').status_code, 403)
        self.assertEqual(PublicStockMovement.objects.count(), moves)
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': 'CUTTING',
                 'craft_id': str(self.external_sewing.pk), 'plan_id': self.sewing['id']}
        self.assertIn(self.client.get(BASE + 'source-context/', query).status_code, (403, 404))
        self.assertEqual(self.client.get(f"{BASE}{self.sewing['id']}/sewing-group-materials/").status_code, 403)
        self.assertEqual(self.post({**self.head(), **self.cut(4)}).status_code, 200)
        batch = TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'])
        response = self.post({'client_request_id': str(uuid.uuid4()), 'record_kind': 'DISPATCH', 'record_id': str(batch.pk),
                              'operation': 'DELETE'}, action='plan-record-correction')
        self.assertEqual((response.status_code, self.sent()), (403, [('CUTTING', 4)]), response.data)

    def test_only_sewing_orders_are_within_reach(self):
        """这条权限只到裁片做车缝的单：印在车缝好的部位上的单，拿同样的写法也发不了。"""
        self.client.force_authenticate(self.user)
        other = self.create_part_plan('SEWING', self.print_craft)
        self.client.force_authenticate(self.scope_user)
        self.assertEqual(self.post({**self.head(), **self.cut(1)}, plan=other).status_code, 404)
        self.assertEqual(self.sent(), [])

    def test_a_piece_that_has_to_be_printed_does_not_leave_from_here(self):
        self.client.force_authenticate(self.user)
        self.create_print_plan(self.factory)
        self.client.force_authenticate(self.scope_user)
        body = self.cut(1)
        body['inputs'][0]['component_identity'] = str(self.parts[0].component_identity)
        self.assertEqual(self.post({**self.head(), **body}).status_code, 400)
        self.assertEqual(self.sent(), [])

    def test_the_order_says_whether_he_may_send(self):
        self.assertEqual([self.detail()['permissions'][key] for key in ('can_dispatch_cut', 'can_dispatch', 'can_receive')],
                         [True, False, False])
        plan = TubeOutsourcingOrder.objects.filter(pk=self.sewing['id'])
        snapshot = plan.get().source_snapshot
        plan.update(source_snapshot={**snapshot, 'sewing_part_assignments': {'internal': [], 'has_external': False, 'internal_factory_id': None}})
        self.assertFalse(self.detail()['permissions']['can_dispatch_cut'])  # 全在本厂做，没有要发的
        plan.update(source_snapshot=snapshot, status='CANCELLED')
        self.assertFalse(self.detail()['permissions']['can_dispatch_cut'])


@override_settings(**SETTINGS)
class NoCutDispatchTests(CutDispatchFixture, APITestCase):
    codes = (VIEW, CUT_PIECE_PRINTING)

    def test_without_either_permission_it_is_403(self):
        self.assertEqual(self.post({**self.head(), **self.cut(1)}).status_code, 403)
        self.assertEqual((self.sent(), self.detail()['permissions']['can_dispatch_cut']), ([], False))


@override_settings(**SETTINGS)
class DispatchHolderTests(CutDispatchFixture, APITestCase):
    codes = (VIEW, DISPATCH)

    def test_a_dispatch_holder_goes_the_old_way(self):
        self.assertTrue(self.detail()['permissions']['can_dispatch_cut'])
        self.assertEqual(self.post({**self.head(), **self.cut(6)}).status_code, 200)
        self.assertEqual(self.sent(), [('CUTTING', 6)])


@override_settings(**SETTINGS)
class StockDispatchHolderTests(CutDispatchFixture, APITestCase):
    codes = (VIEW,)

    def test_a_dispatch_right_over_stock_only_does_not_offer_the_cutting_table(self):
        """发料权限只管仓库库存的人，裁床的发不了，页面上也不说他能发。"""
        self.grant(DISPATCH, 'STOCK')
        self.assertFalse(self.detail()['permissions']['can_dispatch_cut'])


@override_settings(**SETTINGS)
class BothSourcesTests(PickupFixture, APITestCase):
    """外协两条都有：一次里又有裁床的、又有丝印厂的，两条权限都要。"""

    codes = (VIEW, CUT_PIECE_PRINTING, PICKUP_PRINTED_PIECES, DISPATCH_CUT_PIECES)

    def both(self):
        cut = {'source_kind': 'CUTTING', 'inputs': [{'component_identity': str(self.parts[1].component_identity), 'quantity': 4}]}
        return {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
                'batches': [self.picked(3), cut]}

    def test_holding_both_allows_a_mixed_request(self):
        response = self.post(self.both())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(dict(TubeOutsourcingInput.objects.values_list('source_kind', 'quantity')), {'PROCESSOR': 3, 'CUTTING': 4})

    def test_holding_both_still_does_not_open_the_warehouse(self):
        body = self.both()
        body['batches'].append({'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk), 'inputs': body['batches'][1]['inputs']})
        response = self.post(body)
        self.assertEqual((response.status_code, response.data['error']['message']),
                         (403, '当前账号只能登记从丝印厂拉走送车缝，或裁床直接发给车缝厂的裁片。'))
        self.assertFalse(TubeOutsourcingInput.objects.exists())


@override_settings(**SETTINGS)
class OneOfTwoSourcesTests(BothSourcesTests):
    codes = (VIEW, CUT_PIECE_PRINTING, PICKUP_PRINTED_PIECES)

    def test_holding_both_allows_a_mixed_request(self):
        response = self.post(self.both())
        self.assertEqual((response.status_code, response.data['error']['message']), (403, PICKUP_ONLY))
        self.assertFalse(TubeOutsourcingInput.objects.exists())

    test_holding_both_still_does_not_open_the_warehouse = None


@override_settings(**SETTINGS)
class MergedCutDispatchTests(CutDispatchFixture, SewingGroupFixture, APITestCase):
    def create_sewing(self):
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['data']

    def merged(self, *batches):
        plan = TubeOutsourcingOrder.objects.get(is_plan=True, product_line=self.product_line, craft=self.external_sewing)
        return {**self.head(), 'products': [{'plan_id': str(plan.pk), 'batches': list(batches)}]}

    def test_a_merged_order_is_sent_colour_by_colour(self):
        body = self.merged(self.cut(5))
        responses = [self.post(body), self.post(body)]
        self.assertEqual([response.status_code for response in responses], [200, 200], responses[0].data)
        self.assertEqual((self.sent(), SewingGroupRecord.objects.get().actor_employee), ([('CUTTING', 5)], self.scope_employee))
        self.assertEqual(len(responses[0].data['data']['sewing_products']), 2)

    def test_a_merged_order_follows_the_same_rule(self):
        self.refused(self.merged(self.cut(1), {**self.cut(1), 'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk)}), CUT_ONLY)
        self.refused(self.merged(self.cut(1, zone_id=str(self.semi_zone.pk))), CUT_ONLY)
        shared = [{'material_key': 'x', 'factory_id': str(self.factory.pk), 'quantity': '1', 'zone_id': str(self.raw_zone.pk)}]
        self.refused({**self.merged(self.cut(1)), 'materials': shared}, CUT_ONLY)
        self.refused({**self.merged(self.cut(1)), 'products': [], 'materials': shared}, CUT_ONLY)
