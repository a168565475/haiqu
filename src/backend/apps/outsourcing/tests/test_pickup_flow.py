"""只有拉货权限的人登记“从丝印厂拉走送车缝”：这一种放行，别的发料一概不放行。"""
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING, PICKUP_PRINTED_PIECES
from apps.finance.outsource_payable_models import OutsourcePayable
from apps.inventory.models import PublicStockMovement
from apps.outsourcing.models import TubeOutsourcingInput, TubeOutsourcingOrder
from apps.outsourcing.plan_models import SewingGroupRecord

from .test_part_flow_plan_api import BASE, PartFlowPlanFixture
from .test_sewing_group import SewingGroupFixture

VIEW, DISPATCH = 'outsourcing.view_outsourcingorder', 'outsourcing.confirm_dispatch_outsourcingorder'
SETTINGS = dict(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)


class PickupFixture(PartFlowPlanFixture):
    """一张车缝单、一张丝印单，12 件发到了丝印厂；账号是外协那样的：能看、能办丝印、能登记拉货，不能发料。"""

    codes = (VIEW, CUT_PIECE_PRINTING, PICKUP_PRINTED_PIECES)

    def setUp(self):
        super().setUp()
        self.sewing = self.create_sewing()
        self.printing = self.send_to_printer(self.create_print_plan(self.factory), self.factory, 12)
        self.component = str(self.parts[0].component_identity)
        self.line_id = self.printing['lines'][0]['id']
        self.scoped_actor()
        for code in self.codes:
            self.grant(code)

    def create_sewing(self):
        return self.create_part_plan()

    def picked(self, quantity):
        return {'source_kind': 'PROCESSOR', 'inputs': [
            {'component_identity': self.component, 'print_order_line_id': self.line_id, 'quantity': quantity}]}

    def body(self, quantity, **extra):
        return {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
                **self.picked(quantity), **extra}

    def post(self, body, *, plan=None):
        plan = plan or self.sewing
        return self.client.post(f"{BASE}{plan['id']}/plan-dispatch/", body, format='json', HTTP_IF_MATCH=plan['etag'])

    def registered(self):
        return list(TubeOutsourcingInput.objects.filter(print_order_line_id=self.line_id).values_list('quantity', flat=True))


@override_settings(**SETTINGS)
class PickupFlowTests(PickupFixture, APITestCase):
    def test_a_pickup_holder_registers_a_pickup(self):
        moves = PublicStockMovement.objects.count()
        response = self.post(self.body(12, remark='下午拉的'))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.registered(), [12])
        self.assertEqual(PublicStockMovement.objects.count(), moves)  # 直接从丝印厂拉走，不进出仓库
        batch = TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'])
        self.assertEqual((batch.created_by_employee, batch.source_kind, batch.remark), (self.scope_employee, 'PROCESSOR', '下午拉的'))

    def test_the_batches_form_is_allowed_when_every_batch_is_from_the_printer(self):
        head = {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate())}
        from_stock = {'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk),
                      'inputs': [{'component_identity': str(self.parts[1].component_identity), 'quantity': 1}]}
        response = self.post({**head, 'batches': [self.picked(3), from_stock]})
        self.assertEqual((response.status_code, self.registered()), (403, []), response.data)
        response = self.post({**head, 'batches': [self.picked(3)]})
        self.assertEqual((response.status_code, self.registered()), (200, [3]), response.data)

    def test_sending_the_same_request_twice_registers_once(self):
        body = self.body(5)
        self.assertEqual([self.post(body).status_code, self.post(body).status_code], [200, 200])
        self.assertEqual(self.registered(), [5])

    def test_the_same_id_with_other_numbers_is_refused(self):
        body = self.body(5)
        self.assertEqual(self.post(body).status_code, 200)
        body['inputs'][0]['quantity'] = 6
        self.assertEqual(self.post(body).status_code, 409)
        self.assertEqual(self.registered(), [5])

    def void(self, plan, record_id):
        """仓库在电脑上把这一笔作废。"""
        self.client.force_authenticate(self.user)
        etag = self.client.get(f"{BASE}{plan['id']}/").data['data']['etag']
        response = self.client.post(f"{BASE}{plan['id']}/plan-record-correction/", {
            'client_request_id': str(uuid.uuid4()), 'record_kind': 'DISPATCH', 'record_id': str(record_id), 'operation': 'DELETE'},
            format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(response.status_code, 200, response.data)
        self.client.force_authenticate(self.scope_user)

    def refused_as_voided(self, response):
        self.assertEqual((response.status_code, response.data['error']['message']), (409, '这一笔已被作废，请重新登记。'))

    def test_a_voided_pickup_is_not_said_to_be_registered_again(self):
        """作废以后拿原编号再来：不能回 200 让人以为记上了；换个编号照样能登记。"""
        body = self.body(5)
        self.assertEqual(self.post(body).status_code, 200)
        self.void(self.sewing, TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id']).pk)
        self.refused_as_voided(self.post(body))
        etag = self.client.get(f"{BASE}{self.sewing['id']}/").data['data']['etag']
        self.assertEqual(self.post(self.body(5), plan={**self.sewing, 'etag': etag}).status_code, 200)

    def test_a_request_with_one_batch_left_still_counts_as_registered(self):
        """一次分两批登记、只作废了一批：剩下那批还在，叫人重登会登重。"""
        other = str(self.parts[1].component_identity)
        head = {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate())}
        body = {**head, 'batches': [self.picked(3), {'source_kind': 'CUTTING', 'inputs': [{'component_identity': other, 'quantity': 1}]}]}
        self.client.force_authenticate(self.user)
        self.assertEqual(self.post(body).status_code, 200)
        first = TubeOutsourcingOrder.objects.get(client_request_id=head['client_request_id'])
        self.void(self.sewing, first.pk)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.post(body).status_code, 200)
        self.void(self.sewing, TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'], status='PROCESSING').pk)
        self.client.force_authenticate(self.user)
        self.refused_as_voided(self.post(body))

    def test_one_more_than_is_there_is_refused_and_nothing_is_written(self):
        self.assertEqual(self.post(self.body(13)).status_code, 409)
        self.assertEqual(self.registered(), [])

    def test_a_pickup_holder_cannot_send_from_the_warehouse_or_the_workshop(self):
        moves = PublicStockMovement.objects.count()
        piece = [{'component_identity': self.component, 'quantity': 1}]
        for source in ({'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk)}, {'source_kind': 'CUTTING'}):
            with self.subTest(source=source['source_kind']):
                response = self.post({**self.body(1), **source, 'inputs': piece})
                self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(PublicStockMovement.objects.count(), moves)
        self.assertFalse(TubeOutsourcingInput.objects.exists())

    def test_a_pickup_holder_cannot_send_to_the_printer(self):
        moves = PublicStockMovement.objects.count()
        response = self.post({'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
            'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk), 'lines': [
                {'component_identity': self.component, 'factory_id': str(self.factory.pk), 'quantity': 1}]}, plan=self.printing)
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(PublicStockMovement.objects.count(), moves)

    def test_a_pickup_cannot_carry_a_zone_or_materials(self):
        materials = [{'bom_line_id': str(self.cotton.fabric_source_line_id), 'factory_id': str(self.factory.pk),
                      'quantity': '1', 'zone_id': str(self.raw_zone.pk)}]
        for extra in ({'zone_id': str(self.semi_zone.pk)}, {'materials': materials, 'material_source_revision': '0' * 64}):
            with self.subTest(extra=list(extra)):
                self.assertEqual(self.post(self.body(1, **extra)).status_code, 400)
        self.assertEqual(self.registered(), [])

    def test_a_pickup_holder_opens_no_other_dispatch_door(self):
        """只放行登记拉货：发料来源、更正、合单辅料还是只认发料权限。"""
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': 'PROCESSOR',
                 'craft_id': str(self.external_sewing.pk), 'plan_id': self.sewing['id']}
        self.assertIn(self.client.get(BASE + 'source-context/', query).status_code, (403, 404))
        self.assertEqual(self.client.get(f"{BASE}{self.sewing['id']}/sewing-group-materials/").status_code, 403)
        self.assertEqual(self.post(self.body(4)).status_code, 200)
        batch = TubeOutsourcingOrder.objects.get(plan_id=self.sewing['id'])
        response = self.client.post(f"{BASE}{self.sewing['id']}/plan-record-correction/", {
            'client_request_id': str(uuid.uuid4()), 'record_kind': 'DISPATCH', 'record_id': str(batch.pk), 'operation': 'DELETE'},
            format='json', HTTP_IF_MATCH=self.sewing['etag'])
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(self.registered(), [4])

    def test_with_outsource_payables_on_the_printer_gets_a_payable(self):
        self.assertEqual(self.post(self.body(7)).status_code, 200)
        fee = OutsourcePayable.objects.get(source_kind='DIRECT')
        self.assertEqual((fee.quantity, fee.factory_id, fee.source_snapshot['actor_id']),
                         (7, self.factory.pk, str(self.scope_employee.pk)))


@override_settings(**SETTINGS)
class NoPickupTests(PickupFixture, APITestCase):
    codes = (VIEW, CUT_PIECE_PRINTING)

    def test_without_either_permission_it_is_403(self):
        self.assertEqual(self.post(self.body(1)).status_code, 403)
        self.assertEqual(self.registered(), [])


@override_settings(**SETTINGS)
class DispatchHolderTests(PickupFixture, APITestCase):
    codes = (DISPATCH,)

    def test_a_dispatch_holder_without_pickup_still_registers_it(self):
        self.assertEqual(self.post(self.body(6)).status_code, 200)
        self.assertEqual(self.registered(), [6])


@override_settings(**SETTINGS)
class MergedPickupTests(PickupFixture, SewingGroupFixture, APITestCase):
    def create_sewing(self):
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['data']

    def merged(self, quantity, **extra):
        plan = TubeOutsourcingOrder.objects.get(is_plan=True, product_line=self.product_line, craft=self.external_sewing)
        return {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
                'products': [{'plan_id': str(plan.pk), 'batches': [self.picked(quantity)]}], **extra}

    def test_a_merged_order_takes_the_merged_form_only(self):
        self.assertEqual(self.post(self.body(5)).status_code, 409)
        self.assertEqual(self.registered(), [])
        body = self.merged(5)
        responses = [self.post(body), self.post(body)]
        self.assertEqual([response.status_code for response in responses], [200, 200], responses[0].data)
        self.assertEqual(self.registered(), [5])
        self.assertEqual(SewingGroupRecord.objects.get().actor_employee, self.scope_employee)
        self.assertEqual(len(responses[0].data['data']['sewing_products']), 2)

    def test_a_voided_merged_pickup_is_not_said_to_be_registered_again(self):
        body = self.merged(5)
        self.assertEqual(self.post(body).status_code, 200)
        PickupFlowTests.void(self, self.sewing, SewingGroupRecord.objects.get().pk)
        PickupFlowTests.refused_as_voided(self, self.post(body))
        changed = self.merged(6)
        changed['client_request_id'] = body['client_request_id']
        response = self.post(changed)  # 同一编号、不同内容：还是原来那句
        self.assertEqual((response.status_code, response.data['error']['message']), (409, '该提交编号已用于另一笔收发。'))

    def test_a_merged_pickup_cannot_bring_stock_along(self):
        moves = PublicStockMovement.objects.count()
        body = self.merged(5)
        body['products'][0]['batches'].append({'source_kind': 'PUBLIC_PIECE', 'zone_id': str(self.semi_zone.pk),
            'inputs': [{'component_identity': str(self.parts[1].component_identity), 'quantity': 1}]})
        self.assertEqual(self.post(body).status_code, 403)
        only_materials = {**self.merged(5), 'products': [], 'materials': [
            {'material_key': 'x', 'factory_id': str(self.factory.pk), 'quantity': '1', 'zone_id': str(self.raw_zone.pk)}]}
        self.assertEqual(self.post(only_materials).status_code, 403)
        self.assertEqual((self.registered(), PublicStockMovement.objects.count()), ([], moves))
        self.assertFalse(SewingGroupRecord.objects.exists())
