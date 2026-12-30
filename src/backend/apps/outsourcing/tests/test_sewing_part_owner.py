"""车缝部位谁先做归谁：外发开了单的车缝看不到，车缝动了手的外发选不到。"""
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine
from apps.outsourcing.models import OutsourcingFactoryCraft, TubeOutsourcingOrder
from apps.outsourcing.sewing_assignments import internal_sewing_products, sewing_part_scope, unassigned_sewing_products
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.reference_data.models import ProductionUnit
from apps.workshop_config.models import Craft, Operation, Workshop
from . import test_part_flow_plan_api as part_flow

BASE = part_flow.BASE
SETTINGS = dict(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
WAGES = '/api/v1/workshop-reporting/wage-schemes/'


class PartOwnerFixture:
    def add_parts(self):
        """床面之外再加一个外袋，一片裁片归它；厂里也排了车缝。"""
        self.bag = BomLine.objects.create(section=self.part.section, line_number=5, component_kind='SEWN_PART',
                                          part_name='外袋', unit=self.part.unit, parts_per_product=1)
        self.parts[1].parent_part = self.bag
        self.parts[1].save(update_fields=['parent_part'])
        self.sewing_shop, _ = Workshop.objects.get_or_create(name='车缝车间')
        self.in_house = Craft.objects.filter(craft_type='INTERNAL', plan_category='SEWING').first() or Craft.objects.create(
            name='厂内车缝', craft_type='INTERNAL', plan_category='SEWING', workshop=self.sewing_shop)
        ProductionScheduleProductCraft.objects.get_or_create(schedule_product=self.schedule_product, craft=self.in_house,
            defaults={'craft_type_snapshot': 'INTERNAL', 'craft_name_snapshot': self.in_house.name, 'plan_category': 'SEWING'})

    def outsource(self, *parts, factory=None, revision=None):
        today = str(timezone.localdate())
        return self.client.post(BASE, {
            'is_plan': True, 'client_request_id': str(uuid.uuid4()), 'schedule_product_id': str(self.schedule_product.pk),
            'source_revision': revision or self.part_context()['source_revision'], 'source_kind': 'CUTTING',
            'craft_id': str(self.external_sewing.pk), 'planned_dispatch_date': today, 'expected_return_date': today,
            'lines': [{'component_identity': str(part.component_identity), 'quantity': int(self.product_line.quantity),
                       'factory_id': str((factory or self.factory).pk), 'unit_price': '1.50'} for part in parts]}, format='json')

    def price(self, *parts, status='ACTIVE'):
        unit = ProductionUnit.objects.filter(unit_name=self.part.unit).first()
        operation, _ = Operation.objects.get_or_create(operation_number='OWNER-SEW', defaults={
            'product_name': '布套', 'name': '缝边', 'craft': self.in_house, 'reporting_unit': unit})
        return self.client.post(WAGES, {
            'product_line_id': str(self.product_line.pk), 'schedule_product_id': str(self.schedule_product.pk),
            'workshop_id': str(self.in_house.workshop_id), 'craft_ids': [str(self.in_house.pk)], 'operation_product_name': '布套',
            'lines': [{'craft_id': str(self.in_house.pk), 'operation_id': str(operation.pk), 'bom_line_id': str(part.pk),
                       'display_name': part.part_name, 'counting_mode': 'SET', 'declared_price': '2', 'status': status if part is parts[-1] else 'ACTIVE'}
                      for part in parts]}, format='json')

    def offered(self):
        return [row['part_name'] for row in self.part_context()['rows']]

    def can_order(self):
        response = self.client.get(BASE + 'options/', {'category': 'cutting', 'for_creation': 'true'})
        self.assertEqual(response.status_code, 200, response.data)
        return str(self.product_line.pk) in {row['id'] for task in response.data['data']['tasks'] for row in task['products']}

    def sewing_sees(self):
        return internal_sewing_products().filter(pk=self.schedule_product.pk).exists()


@override_settings(**SETTINGS)
class SewingPartOwnerTests(PartOwnerFixture, part_flow.PartFlowPlanFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.add_parts()

    def test_both_sides_see_every_part_before_anyone_starts(self):
        self.assertEqual(self.offered(), ['床面', '外袋'])
        self.assertTrue(self.sewing_sees())
        self.assertIsNone(sewing_part_scope(self.schedule_product.pk))
        self.assertTrue(unassigned_sewing_products().filter(pk=self.schedule_product.pk).exists())

    def test_outsourced_part_leaves_sewing_and_the_rest_can_be_ordered_again(self):
        first = self.outsource(self.part)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(self.offered(), ['外袋'])
        self.assertEqual(sewing_part_scope(self.schedule_product.pk), {str(self.bag.component_identity): 100})
        self.assertTrue(self.sewing_sees())
        self.assertTrue(self.can_order())
        again = self.outsource(self.part)
        self.assertEqual(again.status_code, 409, again.data)
        self.assertIn('“床面”已经开过外发单', str(again.data))

        second = self.outsource(self.bag)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(TubeOutsourcingOrder.objects.filter(is_plan=True).count(), 2)
        self.assertEqual([[row['part_name'] for row in order.data['data']['lines']] for order in (first, second)], [['床面'], ['外袋']])
        self.assertEqual(sewing_part_scope(self.schedule_product.pk), {})
        self.assertFalse(self.sewing_sees())
        self.assertFalse(self.can_order())
        self.assertEqual(self.price(self.bag).status_code, 400)

    def test_cancelled_order_gives_the_part_back_to_both(self):
        order = self.outsource(self.part, self.bag).data['data']
        self.assertFalse(self.sewing_sees())
        response = self.client.post(BASE + order['id'] + '/cancel/', {'client_request_id': str(uuid.uuid4())},
                                    format='json', HTTP_IF_MATCH=order['etag'])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.offered(), ['床面', '外袋'])
        self.assertTrue(self.sewing_sees())

    def test_part_priced_by_sewing_leaves_outsourcing(self):
        revision = self.part_context()['source_revision']
        self.assertEqual(self.price(self.bag).status_code, 201)
        self.assertEqual(self.offered(), ['床面'])
        self.assertFalse(unassigned_sewing_products().filter(pk=self.schedule_product.pk).exists())
        late = self.outsource(self.part, self.bag, revision=revision)
        self.assertEqual(late.status_code, 409, late.data)
        self.assertIn('“外袋”车缝已经在做', str(late.data))
        # 页面打开以后别的部位被车缝选走，不影响自己选的这个。
        self.assertEqual(self.outsource(self.part, revision=revision).status_code, 201)

    def test_all_parts_priced_by_sewing_leave_nothing_to_order(self):
        self.assertEqual(self.price(self.part, self.bag).status_code, 201)
        self.assertEqual(self.offered(), [])
        self.assertFalse(self.can_order())
        self.assertTrue(self.sewing_sees())

    def test_voided_part_comes_back_to_outsourcing(self):
        self.assertEqual(self.price(self.part, self.bag, status='VOID').status_code, 201)
        self.assertEqual(self.offered(), ['外袋'])

    def test_our_own_factory_is_not_a_choice(self):
        own = type(self.factory).objects.get(pk=self.factory.pk)
        own.pk, own.factory_number, own.name = uuid.uuid4(), 'OWNER-OWN', '本厂'
        own.save(force_insert=True)
        OutsourcingFactoryCraft.objects.create(factory=own, craft=self.external_sewing, craft_name_snapshot=self.external_sewing.name)
        self.assertNotIn(str(own.pk), [row['id'] for row in self.part_context()['factories']])
        response = self.outsource(self.part, factory=own)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('不用开外发单', str(response.data))

    def test_old_order_keeps_the_part_given_to_our_own_factory(self):
        order = TubeOutsourcingOrder.objects.get(pk=self.outsource(self.part).data['data']['id'])
        order.source_snapshot['sewing_part_assignments']['internal'] = [
            {'component_identity': str(self.bag.component_identity), 'quantity': 100}]
        order.save(update_fields=['source_snapshot'])
        self.assertEqual(self.offered(), [])
        self.assertEqual(self.outsource(self.bag).status_code, 409)
        self.assertEqual(sewing_part_scope(self.schedule_product.pk), {str(self.bag.component_identity): 100})
