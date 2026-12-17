"""仓库按真实喷塑管件核对计划与每次收发，原产品凭证仍分别保存。"""
from types import SimpleNamespace
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.outsourcing.models import TubeOutsourcingLine
from apps.outsourcing.tests import test_print_powder_group as powder
from apps.outsourcing.tests.test_sewing_group import BASE, SewingGroupFixture
from .. import warehouse_workbench_external as board


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class WarehousePowderTests(SewingGroupFixture, APITestCase):
    get_data = powder.PrintPowderGroupTests.get_data
    create_group = powder.PrintPowderGroupTests.create_group
    write_group = powder.PrintPowderGroupTests.write_group
    issue = powder.PrintPowderGroupTests.issue

    def setUp(self):
        super().setUp()
        self.bom.product_color_name_snapshot, self.bom.product_color_code_snapshot = '卡其', '16-0726TCX'
        self.bom.save(update_fields=['product_color_name_snapshot', 'product_color_code_snapshot'])
        self.colors = [self.schedule_product, self.second_product]
        self.date = str(timezone.localdate())
        self.request = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        self.second = self.duplicate(self.metal_bom_line, component_identity=uuid4(),
            section=self.duplicate(self.metal_bom_line.section, bom=self.second_bom))
        self.components = [self.metal_bom_line, self.second]

    def test_same_pipe_is_one_line_and_over_receipt_does_not_offset_other_product(self):
        order = self.create_group(BASE, self.spray, self.components)
        order = self.issue(order, self.components, [20, 30], printing=False)
        dispatch = board.detail(self.request, 'dispatch', 'tube', order['id'])
        sent, = dispatch['lines']
        self.assertEqual((sent['done'], sent['unit']), ('50', '支'))
        self.assertIn('黑色', sent['name'])
        self.assertNotIn('湖蓝', sent['name'])
        products = [{'plan_id': member['id'], 'lines': [{
            'order_line_id': str(TubeOutsourcingLine.objects.get(order_id=member['id']).pk),
            'zone_id': str(self.semi_zone.pk), 'received_quantity': amount}]}
            for member, amount in zip(order['sewing_products'], [25, 15])]
        self.write_group(order, 'receipt', receipt_date=self.date, warehouse_id=str(self.semi_zone.warehouse_id),
                         products=products)
        received = board.detail(self.request, 'returns', 'tube', order['id'])
        row, = received['lines']
        self.assertEqual((row['required'], row['done'], row['remaining'], row['unit']), ('50', '40', '15', '支'))
        logs = {item['action']: item['description'] for item in received['movements']}
        self.assertIn('50 支', logs['仓库发出'])
        self.assertIn('40 支', logs['仓库收回'])
        self.assertIn('黑色', logs['仓库收回'])

    def test_different_spray_colors_remain_separate(self):
        self.second.raw_values = {**self.second.raw_values, 'tube_coating_color': '白色'}
        self.second.save(update_fields=['raw_values'])
        order = self.create_group(BASE, self.spray, self.components)
        lines = board.detail(self.request, 'dispatch', 'tube', order['id'])['lines']
        self.assertEqual(len(lines), 2)
        for color in ['黑色', '白色']:
            self.assertEqual(sum(color in line['name'] for line in lines), 1)

    def test_different_price_units_remain_separate(self):
        self.second.raw_values = {**self.second.raw_values, 'coating_unit_area_sqm': '0.1250'}
        self.second.save(update_fields=['raw_values'])
        order = self.create_group(BASE, self.spray, self.components, area=True)
        self.assertEqual(len(board.detail(self.request, 'dispatch', 'tube', order['id'])['lines']), 2)
