"""打印只读字段的冻结来源；不创建测试库或业务记录。"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.boms.models import BomLine, BomSection
from ..tube_models import TubeOutsourcingLine
from ..tube_selectors import saved_order_data


def related(rows):
    return SimpleNamespace(all=lambda: rows)


class OutsourcingPrintFieldsTests(SimpleTestCase):
    def tube_order(self, snapshot):
        stamp = datetime(2026, 10, 26, 1, 22, tzinfo=timezone.utc)
        task = SimpleNamespace(pk='task', task_number='SC-1', order_number='HT26170')
        product = SimpleNamespace(pk='product', production_task=task, product_number_snapshot='P-1', item_number_snapshot='XY-108-1',
            product_name_snapshot='扶手椅', quantity=901, unit=SimpleNamespace(unit_name='套'),
            color_name_snapshot='大红色', specification_snapshot='50*50*80', material_snapshot='钢管')
        schedule = SimpleNamespace(pk='schedule', schedule_number='PC-1', production_task=task)
        scheduled = SimpleNamespace(pk='scheduled', schedule=schedule, product_line=product, planned_quantity=450)
        line = TubeOutsourcingLine(pk='line', component_identity='component', factory_id='factory',
            quantity=120, stock_quantity=None, unit_price=Decimal('1.25'), snapshot=snapshot)
        return SimpleNamespace(pk='order', source_kind='METAL', status='COMPLETED', product_line=product,
            is_plan=False, plan_id=None, source_snapshot={}, public_order_number='WF-1',
            actions=related([]), lines=related([line]), materials=related([]), schedule_product=scheduled,
            order_number='WF-1', version=1, client_request_id='request', zone_id=None, craft_id='craft',
            craft=SimpleNamespace(name='喷塑'), remark='', created_at=stamp, updated_at=stamp,
            created_by_employee=SimpleNamespace(display_name='制单人'), schedule_product_id='scheduled',
            product_line_id='product', planned_dispatch_date=date(2026, 10, 24),
            expected_return_date=date(2026, 10, 26))

    def test_tube_print_uses_frozen_consumption_and_diameter_not_partial_dispatch_quantity(self):
        order = self.tube_order({'pieces_per_product': 2, 'order_required': '1802',
            'specification': '圆管16*0.6', 'cutting_length_mm': '800',
            'public_output_identity': {'identity_snapshot': {'tube_diameter': '16'}}})
        data = saved_order_data(order)
        self.assertEqual(data['lines'][0].get('pieces_per_product'), '2')
        self.assertEqual(data['lines'][0].get('tube_diameter'), '16')
        self.assertEqual(data['lines'][0]['order_required'], '1802')
        self.assertEqual(data['lines'][0]['quantity'], '120')

    def test_tube_missing_frozen_fields_remain_unknown_despite_parseable_specification(self):
        for snapshot in ({'specification': '圆管16*0.6', 'order_required': '1802'},
                         {'public_output_identity': None}, {'public_output_identity': []}):
            with self.subTest(snapshot=snapshot):
                line = saved_order_data(self.tube_order(snapshot))['lines'][0]
                self.assertIn('pieces_per_product', line)
                self.assertIn('tube_diameter', line)
                self.assertIsNone(line['pieces_per_product'])
                self.assertIsNone(line['tube_diameter'])

    def test_old_tube_print_uses_only_its_original_unchanged_bom_line(self):
        order = self.tube_order({'order_required': '1802'})
        line = order.lines.all()[0]
        order.bom_id = 'original-bom'
        line.bom_line = BomLine(section=BomSection(bom_id=order.bom_id), component_identity=line.component_identity,
                                pieces_per_product=2, updated_at=order.created_at - timedelta(days=1))
        self.assertEqual(saved_order_data(order)['lines'][0]['pieces_per_product'], '2')
        self.assertNotIn('pieces_per_product', line.snapshot)
        line.bom_line.section.bom_id = 'other-bom'
        self.assertIsNone(saved_order_data(order)['lines'][0]['pieces_per_product'])
        line.bom_line.section.bom_id = order.bom_id
        line.bom_line.pieces_per_product = 9
        line.bom_line.updated_at = order.created_at + timedelta(days=1)
        self.assertIsNone(saved_order_data(order)['lines'][0]['pieces_per_product'])
        line.snapshot['pieces_per_product'] = 2
        self.assertEqual(saved_order_data(order)['lines'][0]['pieces_per_product'], '2')

    def test_tube_plan_quantity_is_separate_from_order_quantity_and_plain_product_specification(self):
        order = self.tube_order({})
        data = saved_order_data(order)
        self.assertEqual(data.get('planned_quantity'), '450')
        self.assertEqual(data['quantity'], '901')
        self.assertEqual(data.get('specification'), '50*50*80')
        self.assertEqual(data.get('material'), '钢管')
        self.assertEqual(data.get('updated_at'), order.updated_at.isoformat())
