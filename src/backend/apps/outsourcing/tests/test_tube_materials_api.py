"""随单材料：管材委外总单及分次发货不再附带五金；裁片总单分次发货的辅料加工厂进入统一列表筛选。"""
import uuid
from decimal import Decimal

from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine, BomSection
from apps.inventory.models import MaterialStockMovement
from apps.inventory.stock_services import credit_material_stock
from apps.material_issues.models import OrderMaterialRequirement
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import ProductCategory, ProductionUnit
from ..models import OutsourcingFactory, OutsourcingFactoryCraft, TubeOutsourcingMaterial, TubeOutsourcingOrder
from .test_cutting_tube_orders import CuttingTubeFixture
from .test_plan_orders_api import PlanApiFixture
from .test_tube_orders_api import BASE


UNIFIED_URL = '/api/v1/unified-outsourcing-orders/'


def second_factory(factory, craft, number, name):
    clone = OutsourcingFactory.objects.get(pk=factory.pk)
    clone.pk, clone.factory_number, clone.name = uuid.uuid4(), number, name
    clone.save(force_insert=True)
    OutsourcingFactoryCraft.objects.create(factory=clone, craft=craft, craft_name_snapshot=craft.name)
    return clone


class TubeMaterialFixture(PlanApiFixture):
    @transaction.atomic
    def setUp(self):
        super().setUp()
        self.hardware_unit, _ = ProductionUnit.objects.get_or_create(
            unit_name='个', defaults={'unit_code': 'TUBE-HARDWARE-COUNT'})
        category, _ = ProductCategory.objects.get_or_create(
            category_name='五金', defaults={'item_type': 'MATERIAL'})
        self.hardware_raw = RawMaterialInformation.objects.create(
            item_type='MATERIAL', category=category,
            material_name='同单铆钉', specification='M6', material='铁', unit=self.hardware_unit,
            color_snapshot='本色')
        section = BomSection.objects.create(
            bom=self.bom, line_number=2, section_type='ACCESSORY', title='五金件')
        self.hardware = BomLine.objects.create(
            section=section, line_number=1, part_name='同单铆钉', material='铁', specification='M6',
            unit='个', unit_consumption='8', total_consumption='800',
            raw_values={'source_inventory_material_id': str(self.hardware_raw.pk)})
        self.hardware_balance = credit_material_stock(
            raw_material=self.hardware_raw, unit=self.hardware_unit, zone=self.raw_zone, quantity=500,
            source_type='TEST_TUBE_HARDWARE_OPENING', source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee).balance
        self.hardware_factory = second_factory(self.factory, self.spray, 'TUBE-HARDWARE-FACTORY', '五金独立加工厂')

    def hardware_entry(self, *, zone=True):
        entry = {'bom_line_id': str(self.hardware.pk), 'factory_id': str(self.hardware_factory.pk), 'quantity': '40'}
        if zone:
            entry['zone_id'] = str(self.raw_zone.pk)
        return entry

    def material_snapshot(self):
        self.hardware_balance.refresh_from_db()
        return (self.hardware_balance.quantity, MaterialStockMovement.objects.count(),
                TubeOutsourcingMaterial.objects.count(),
                list(OrderMaterialRequirement.objects.filter(raw_material=self.hardware_raw)
                     .values_list('outsourcing_issued_quantity', flat=True)))


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class TubeHardwareRetiredTests(TubeMaterialFixture, APITestCase):
    def test_tube_plan_rejects_hardware_at_creation(self):
        before = self.material_snapshot()
        for source in ('RAW_PIPE', 'PUBLIC_SEMI', 'METAL'):
            with self.subTest(source=source):
                context = self.plan_context(source)
                payload = {'is_plan': True, 'client_request_id': str(uuid.uuid4()),
                    'source_revision': context['source_revision'], 'schedule_product_id': str(self.schedule_product.pk),
                    'source_kind': source, 'zone_id': context['zone_id'],
                    'planned_dispatch_date': str(timezone.localdate()), 'expected_return_date': str(timezone.localdate()),
                    'lines': [{'component_identity': self.component, 'quantity': '20',
                        'factory_id': str(self.factory.pk), 'unit_price': '1.25'}],
                    'materials': [self.hardware_entry(zone=False)], 'material_source_revision': 'a' * 64}
                response = self.post_order(payload, 400)
                self.assertIn('管材委外总单不再选择附带五金', str(response.data))
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        self.assertEqual(self.material_snapshot(), before)

    def test_tube_batch_dispatch_rejects_hardware_and_keeps_stock(self):
        plan = self.plan('RAW_PIPE', '200')
        before = self.material_snapshot()
        payload = {**self.dispatch_payload('RAW_PIPE', '20'),
                   'materials': [self.hardware_entry()], 'material_source_revision': 'a' * 64}
        response = self.write_plan(plan, 'dispatch', payload, expected=400)
        self.assertIn('管材委外总单不再附带五金', str(response.data))
        self.assertFalse(TubeOutsourcingOrder.objects.filter(plan_id=plan['id']).exists())
        self.assertEqual(self.material_snapshot(), before)
        # 去掉五金后同一总单照常分次发货，且不扣五金库存。
        payload = self.dispatch_payload('RAW_PIPE', '20')
        saved = self.write_plan(plan, 'dispatch', payload)
        self.assertEqual(saved['plan_summary']['dispatched_quantity'], '20')
        self.assertEqual(self.material_snapshot(), before)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
    PUBLIC_STOCK_ISSUES_ENABLED=True, MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False,
    ACCESS_RESOURCE_SCOPES_ENABLED=False)
class BatchMaterialFactoryListTests(CuttingTubeFixture, TestCase):
    def setUp(self):
        super().setUp()
        unit, _ = ProductionUnit.objects.get_or_create(unit_name='个', defaults={'unit_code': 'PLAN-AUX-COUNT'})
        category, _ = ProductCategory.objects.get_or_create(category_name='辅料', item_type='MATERIAL')
        raw = RawMaterialInformation.objects.create(item_type='MATERIAL', category=category, unit=unit,
            material_name='随单扣件', material='塑料', specification='M6', color_snapshot='黑色')
        section = BomSection.objects.create(bom=self.bom, line_number=4, section_type='FABRIC', title='辅料类')
        self.auxiliary = BomLine.objects.create(section=section, line_number=1, part_name='随单扣件', category='辅料',
            material='塑料', specification='M6', unit='个', unit_consumption='2', total_consumption='1000',
            raw_values={'source_inventory_material_id': str(raw.pk), 'accessory_color': '黑色'})
        credit_material_stock(raw_material=raw, unit=unit, zone=self.zone, quantity=100,
            source_type='TEST_BATCH_AUXILIARY', source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee)
        self.material_factory = second_factory(self.factory, self.print_craft, 'BATCH-AUX-FACTORY', '辅料独立加工厂')

    def plan_context(self, order=None):
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': 'SEWING',
                 'craft_id': str(self.print_craft.pk)}
        query['plan_id' if order else 'is_plan'] = order['id'] if order else 'true'
        response = self.client.get(BASE + 'source-context/', query)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def unified_ids(self, factory_id):
        response = self.client.get(UNIFIED_URL, {'factory_id': str(factory_id)})
        self.assertEqual(response.status_code, 200, response.data)
        return {row['id']: row for row in response.data['data']}

    def test_factory_filter_finds_factory_with_only_batch_materials(self):
        context = self.plan_context()
        response = self.client.post(BASE, {'is_plan': True, 'client_request_id': str(uuid.uuid4()),
            'source_revision': context['source_revision'], 'schedule_product_id': str(self.schedule_product.pk),
            'craft_id': str(self.print_craft.pk), 'source_kind': 'SEWING', 'zone_id': context['zone_id'],
            'planned_dispatch_date': str(timezone.localdate()), 'expected_return_date': str(timezone.localdate()),
            'lines': [{'component_identity': self.component, 'quantity': '500',
                       'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        plan = response.data['data']
        self.assertNotIn(plan['id'], self.unified_ids(self.material_factory.pk))
        context = self.plan_context(plan)
        response = self.client.post(BASE + plan['id'] + '/plan-dispatch/', {
            'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
            'source_kind': 'SEWING', 'zone_id': context['zone_id'],
            'lines': [{'component_identity': self.component, 'quantity': '100', 'factory_id': str(self.factory.pk)}],
            'materials': [{'bom_line_id': str(self.auxiliary.pk), 'factory_id': str(self.material_factory.pk),
                           'quantity': '40', 'zone_id': str(self.zone.pk)}],
            'material_source_revision': context['material_source_revision']},
            format='json', HTTP_IF_MATCH=plan['etag'])
        self.assertEqual(response.status_code, 200, response.data)
        materials = [row for record in response.data['data']['dispatch_records'] for row in record['materials']]
        self.assertEqual([(row['factory_name'], Decimal(row['quantity'])) for row in materials],
                         [(self.material_factory.name, 40)])
        row = self.unified_ids(self.material_factory.pk)[plan['id']]
        self.assertCountEqual(row['factory_names'], [self.factory.name, self.material_factory.name])
        self.assertEqual(row['factory_count'], 2)
        self.assertIn(plan['id'], self.unified_ids(self.factory.pk))
        self.assertNotIn(plan['id'], self.unified_ids(uuid.uuid4()))
