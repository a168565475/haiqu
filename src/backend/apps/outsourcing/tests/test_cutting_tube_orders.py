"""裁片委外总单的真实数据库链路；独立外发单已退役，仅在隔离测试库运行。"""
import uuid

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from unittest.mock import patch

from apps.boms.models import Bom, BomLine, BomSection
from apps.inventory.models import MaterialStockMovement
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.inventory.stock_services import credit_material_stock
from apps.inventory.tests import test_sewing_processing_services as sewing_fixture
from apps.products.models import RawMaterialInformation
from apps.production_tasks.models import ProductionTaskProduct
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.reference_data.models import ProductionUnit, ProductCategory
from apps.workshop_config.models import Craft
from ..models import OutsourcingFactoryCraft, TubeOutsourcingOrder
from ..tube_selectors import product_color_display


BASE = '/api/v1/tube-outsourcing-orders/'


class ProductColorDisplayTests(SimpleTestCase):
    def test_only_an_entire_embedded_code_suppresses_the_separate_code(self):
        for name, code, expected in [
            ('Blue', 'B', 'Blue（B）'), ('Blue（B）', 'B', 'Blue（B）'),
            ('蓝色534C', '534C', '蓝色534C'), ('16-0726TCX', '0726TCX', '16-0726TCX（0726TCX）'),
        ]:
            with self.subTest(name=name, code=code):
                line = ProductionTaskProduct(color_name_snapshot=name, color_code_snapshot=code)
                line.latest_option_boms = []
                self.assertEqual(product_color_display(line), expected)


class CuttingTubeFixture(sewing_fixture.SewingProcessingFixture):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.embroidery, _ = Craft.objects.get_or_create(outsourcing_code='EMBROIDERY',
            defaults={'craft_type': 'EXTERNAL', 'name': '测试刺绣'})
        self.cut_craft, _ = Craft.objects.get_or_create(outsourcing_code='CUTTING',
            defaults={'craft_type': 'EXTERNAL', 'name': '测试裁剪'})
        for craft in (self.print_craft, self.embroidery, self.cut_craft, self.external_sewing):
            ProductionScheduleProductCraft.objects.get_or_create(schedule_product=self.schedule_product, craft=craft,
                defaults={'craft_type_snapshot': 'EXTERNAL', 'craft_name_snapshot': craft.name})
            OutsourcingFactoryCraft.objects.get_or_create(factory=self.factory, craft=craft,
                defaults={'craft_name_snapshot': craft.name})

    def context(self, source='SEWING', craft=None, *, order=None):
        # 独立外发单已退役：建单读取总单来源，已有总单按 plan_id 读取本批实际可发数量。
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': source,
                 'craft_id': str((craft or self.print_craft).pk)}
        query['plan_id' if order else 'is_plan'] = order['id'] if order else 'true'
        if source == 'PUBLIC_CUTTING':
            query['zone_id'] = str(self.semi_zone.pk)
        response = self.client.get(BASE + 'source-context/', query)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def payload(self, source='SEWING', quantity='50', craft=None):
        context = self.context(source, craft)
        return {'is_plan': True, 'client_request_id': str(uuid.uuid4()), 'source_revision': context['source_revision'],
            'schedule_product_id': str(self.schedule_product.pk), 'source_kind': source,
            'craft_id': context['craft_id'], 'zone_id': context['zone_id'],
            'planned_dispatch_date': str(timezone.localdate()), 'expected_return_date': str(timezone.localdate()),
            'lines': [{'component_identity': self.component, 'quantity': quantity,
                       'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]}

    def create(self, payload, status=201):
        response = self.client.post(BASE, payload, format='json')
        self.assertEqual(response.status_code, status, response.data)
        return response

    def act(self, detail, action, *, payload=None, status=200):
        data = payload or {'client_request_id': str(uuid.uuid4())}
        if action in ('dispatch', 'plan-dispatch'):
            data.setdefault('actual_dispatch_date', str(timezone.localdate()))
        response = self.client.post(BASE + detail['id'] + '/' + action + '/', data,
            format='json', HTTP_IF_MATCH=detail['etag'])
        self.assertEqual(response.status_code, status, response.data)
        return response

    def stock(self, quantity=100):
        identity = build_semi_finished_identity(bom_line=self.parts[0], completed_craft=self.external_sewing, unit=self.set_unit)
        return credit_public_stock(identity=identity, zone=self.semi_zone, quantity=quantity,
            source_type='OUTSOURCING_RETURN', source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee, production_task=self.task, product_line=self.product_line,
            bom_line=self.parts[0]).balance

@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
    PUBLIC_STOCK_ISSUES_ENABLED=True, MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False,
    ACCESS_RESOURCE_SCOPES_ENABLED=False)
class CuttingTubeOrdersTests(CuttingTubeFixture, TestCase):
    def test_cutting_options_show_task_line_and_current_finished_product_color(self):
        self.product_line.line_number = 4
        self.product_line.color_name_snapshot = ''
        self.product_line.customer_color_snapshot = '订单原色'
        self.product_line.color_code_snapshot = ''
        self.product_line.save(update_fields=['line_number', 'color_name_snapshot',
            'customer_color_snapshot', 'color_code_snapshot'])

        def option_color():
            response = self.client.get(BASE + 'options/', {'category': 'cutting'})
            self.assertEqual(response.status_code, 200, response.data)
            product = response.data['data']['tasks'][0]['products'][0]
            self.assertEqual(product['line_number'], 4)
            self.assertEqual(product['id'], str(self.product_line.pk))
            return product['product_color_display']

        current = Bom.objects.filter(pk=self.bom.pk)
        for name, code, expected in [
            ('潘通色号7716C湖蓝', '', '湖蓝（7716C）'),
            ('潘通色号16-0726TCX卡其', '', '卡其（16-0726TCX）'),
            ('藏青', '534C', '藏青（534C）'), ('潘通色号5753C', '', '5753C'), ('', '293C', '293C'),
            ('橘红拼白', '', '橘红拼白'), ('', '', '订单原色'),
        ]:
            with self.subTest(name=name, code=code):
                current.update(status='VERIFIED', product_color_name_snapshot=name, product_color_code_snapshot=code)
                self.assertEqual(option_color(), expected)

        current.update(product_color_name_snapshot='旧成品色')
        new_bom = Bom.objects.create(bom_number='TEST-CUTTING-COLOR-V2',
            version_number=self.bom.version_number + 1, creation_method='BLANK', production_task=self.task,
            product_line=self.product_line, order_quantity=self.product_line.quantity,
            product_color_name_snapshot='草稿色', created_by_employee=self.employee,
            updated_by_employee=self.employee)
        self.assertEqual(option_color(), '订单原色')
        self.product_line.customer_color_snapshot = ''
        self.product_line.save(update_fields=['customer_color_snapshot'])
        self.assertEqual(option_color(), '')
        new_bom.archived_at = timezone.now()
        new_bom.save(update_fields=['archived_at'])
        self.assertEqual(option_color(), '旧成品色')

    def test_options_filter_crafts_and_require_explicit_cutting_craft(self):
        response = self.client.get(BASE + 'options/', {'category': 'cutting'})
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data['data']
        self.assertEqual({row['value'] for row in data['source_kinds']},
                         {'CUTTING', 'PUBLIC_PIECE', 'PUBLIC_PART', 'SEWING', 'PUBLIC_CUTTING'})
        self.assertEqual({row['outsourcing_code'] for row in data['crafts']},
                         {'SCREEN_PRINTING', 'EMBROIDERY', 'CUTTING', 'SEWING'})
        response = self.client.get(BASE + 'source-context/', {'schedule_product_id': str(self.schedule_product.pk),
            'source_kind': 'SEWING', 'is_plan': 'true'})
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('craft_id', response.data['error']['field_errors'])
        payload = self.payload()
        spray, _ = Craft.objects.get_or_create(outsourcing_code='POWDER_COATING',
            defaults={'craft_type': 'EXTERNAL', 'name': '测试喷塑'})
        payload['craft_id'] = str(spray.pk)
        self.create(payload, 400)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_invalid_quantity_and_changed_frozen_attribute_never_pass(self):
        for quantity in ['1.5', '-1', True]:
            with self.subTest(quantity=quantity):
                self.create(self.payload(quantity=quantity), 400)
        payload = self.payload()
        self.parts[0].specification = '60*40'
        self.parts[0].save(update_fields=['specification'])
        self.create(payload, 409)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_auxiliary_uses_own_units_and_batch_dispatch_failure_rolls_back_stock_and_batch(self):
        unit, _ = ProductionUnit.objects.get_or_create(unit_name='个', defaults={'unit_code': 'CUTTING-AUX-COUNT'})
        category, _ = ProductCategory.objects.get_or_create(category_name='辅料', item_type='MATERIAL')
        raw = RawMaterialInformation.objects.create(item_type='MATERIAL',
            category=category, unit=unit, material_name='裁片随单扣件', material='塑料', specification='M6', color_snapshot='黑色')
        section = BomSection.objects.create(bom=self.bom, line_number=4, section_type='FABRIC', title='辅料类')
        line = BomLine.objects.create(section=section, line_number=1, part_name='裁片随单扣件', category='辅料',
            material='塑料', specification='M6', unit='个', unit_consumption='2', total_consumption='1000',
            raw_values={'source_inventory_material_id': str(raw.pk), 'accessory_color': '黑色'})
        stock = credit_material_stock(raw_material=raw, unit=unit, zone=self.zone, quantity=100,
            source_type='TEST_CUTTING_AUXILIARY', source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee).balance
        plan = self.create(self.payload()).data['data']
        context = self.context(order=plan)
        material = next(row for row in context['material_rows'] if row['bom_line_id'] == str(line.pk))
        self.assertEqual((material['unit'], material['color']), ('个', '黑色'))
        batch = {'client_request_id': str(uuid.uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
            'source_kind': 'SEWING', 'zone_id': None, 'lines': [{'component_identity': self.component,
                'quantity': '50', 'factory_id': str(self.factory.pk), 'unit_price': '1.25'}],
            'material_source_revision': context['material_source_revision'], 'materials': [{
                'bom_line_id': str(line.pk), 'factory_id': str(self.factory.pk), 'quantity': '20', 'zone_id': str(self.zone.pk)}]}
        with patch('apps.outsourcing.tube_materials.debit_material_stock', side_effect=RuntimeError('验证整批回滚')):
            with self.assertRaises(RuntimeError):
                self.act(plan, 'plan-dispatch', payload=dict(batch))
        self.assertEqual(TubeOutsourcingOrder.objects.get(pk=plan['id']).status, 'PENDING_DISPATCH')
        self.assertFalse(TubeOutsourcingOrder.objects.filter(plan_id=plan['id']).exists())
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 100)
        dispatched = self.act(plan, 'plan-dispatch', payload=dict(batch)).data['data']
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 80)
        self.assertEqual([row['unit'] for row in dispatched['dispatch_records'][0]['materials']], ['个'])
        received = self.act(dispatched, 'plan-receipt', payload={'client_request_id': str(uuid.uuid4()),
            'receipt_date': str(timezone.localdate()), 'warehouse_id': str(self.semi_zone.warehouse_id),
            'lines': [{'order_line_id': dispatched['lines'][0]['id'], 'received_quantity': '50',
                       'zone_id': str(self.semi_zone.pk)}]}).data['data']
        self.assertEqual(received['plan_summary']['received_quantity'], '50')
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 80)
        self.assertFalse(MaterialStockMovement.objects.filter(source_id=plan['id'], direction='IN').exists())
