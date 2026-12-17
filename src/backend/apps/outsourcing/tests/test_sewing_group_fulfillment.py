from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomLine
from apps.inventory.models import MaterialStockMovement, PublicStockMovement
from apps.inventory.stock_services import credit_material_stock
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.products.models import RawMaterialInformation
from apps.workshop_config.models import Workshop
from apps.reference_data.models import ProductCategory

from ..models import TubeOutsourcingInput, TubeOutsourcingLine, TubeOutsourcingOrder
from ..plan_models import SewingGroupRecord
from ..sewing_group_materials import GROUP_MATERIAL_SOURCE, GROUP_MATERIAL_REVERSAL
from .test_part_flow_plan_api import BASE
from .test_sewing_group import SewingGroupFixture


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
    MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class SewingGroupFulfillmentTests(SewingGroupFixture, APITestCase):
    def setUp(self):
        super().setUp()
        category, _ = ProductCategory.objects.get_or_create(category_name='辅料', item_type='MATERIAL')
        self.raw = RawMaterialInformation.objects.create(item_type='MATERIAL', category=category,
            unit=self.part_unit, material_name='共用扣件')
        auxiliary = self.cotton.fabric_source_line.section
        auxiliary2 = self.duplicate(auxiliary, bom=self.second_bom)
        for section in (auxiliary, auxiliary2):
            BomLine.objects.create(section=section, line_number=2, part_name='共用扣件', unit=self.part_unit.unit_name,
                unit_consumption='1', total_consumption='100',
                raw_values={'source_inventory_material_id': str(self.raw.pk), 'purchase_required': True})
        self.balance = credit_material_stock(raw_material=self.raw, unit=self.part_unit,
            zone=self.raw_zone, quantity=8, source_type='TEST_GROUP_AUX', source_id=uuid4(),
            source_line_id=uuid4(), actor_employee=self.employee).balance
        self.bom.product_color_name_snapshot = '卡其'
        self.bom.product_color_code_snapshot = '16-0726TCX'
        self.bom.save(update_fields=['product_color_name_snapshot', 'product_color_code_snapshot'])
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        order = response.data['data']
        self.url = BASE + order['id'] + '/'
        self.etag = order['etag']
        self.today = str(timezone.localdate())
        self.ids = [p['id'] for p in order['sewing_products']]
        response = self.client.get(self.url + 'sewing-group-materials/')
        self.assertEqual(response.status_code, 200, response.data)
        items = [m for m in response.data['data']['material_rows'] if m['name'] == '共用扣件']
        self.assertEqual(len(items), 1)
        self.material = {'material_key': items[0]['material_key'], 'quantity': '3',
                         'zone_id': str(self.raw_zone.pk), 'factory_id': str(self.factory.pk)}
        self.rows = []
        for pk, pieces, completed in zip(self.ids, [[*self.parts, self.cotton], [self.second_piece]], [4, 7]):
            self.rows.append({'plan_id': pk, 'batches': [{'source_kind': 'CUTTING', 'inputs': [
                {'component_identity': str(piece.component_identity), 'quantity': completed * piece.pieces_per_part}
                for piece in pieces]}]})
        self.dispatch = {'products': self.rows, 'materials': [self.material], 'actual_dispatch_date': self.today,
                         'client_request_id': str(uuid4())}

    def write(self, route, data, status=200, *, etag=None):
        response = self.client.post(self.url + route + '/', data, format='json', HTTP_IF_MATCH=etag or self.etag)
        self.assertEqual(response.status_code, status, response.data)
        if status == 200:
            self.etag = response['ETag']
        return response

    def test_shared_stock_and_partial_receipts_keep_product_facts(self):
        from .sewing_group_warehouse_checks import verify_group_warehouse

        previous = self.etag
        self.write('plan-dispatch', self.dispatch)
        self.write('plan-dispatch', self.dispatch, etag=previous)
        self.assertEqual(TubeOutsourcingInput.objects.filter(order__plan_id__in=self.ids).count(), len(self.parts) + 2)
        self.assertEqual(MaterialStockMovement.objects.filter(source_type=GROUP_MATERIAL_SOURCE).count(), 1)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.quantity, 5)
        self.assertFalse(TubeOutsourcingOrder.objects.filter(plan_id__in=self.ids, materials__isnull=False).exists())
        verify_group_warehouse(self, 'sent')
        movements = self.client.get('/api/v1/outsourcing-movements/', {'by_task': True, 'direction': 'dispatch'})
        self.assertEqual(movements.status_code, 200, movements.data)
        shared, = [r for r in movements.data['data'] if 'shared_color' in r]
        self.assertEqual((shared['item_name'], Decimal(shared['quantity'])), ('共用扣件', 3))
        self.assertNotIn('products', shared)
        for pk, count in zip(self.ids, [4, 7]):
            line = TubeOutsourcingLine.objects.get(order=pk)
            receipt = {'client_request_id': str(uuid4()), 'receipt_date': self.today,
                       'warehouse_id': str(self.semi_zone.warehouse_id), 'products': [{'plan_id': pk, 'lines': [
                           {'order_line_id': str(line.pk), 'received_quantity': count, 'zone_id': str(self.semi_zone.pk)}]}]}
            self.write('plan-receipt', receipt)
            self.assertEqual(PublicStockMovement.objects.get(product_line_id=line.order.product_line_id,
                source_type='TUBE_OUTSOURCING_RETURN', bom_line_id=line.bom_line_id).quantity, count)
            verify_group_warehouse(self, 'first' if count == 4 else 'last')
            listing = self.client.get('/api/v1/unified-outsourcing-orders/', {'warehouse_stage': 'all'})
            self.assertEqual(listing.status_code, 200, listing.data)
            summary = listing.data['data'][0]['plan_summary']
            # 两款每个部位分别需 5 片和 2 片。按 34 / 700 计算，不能把 4% 和 7% 平均。
            self.assertAlmostEqual(summary['dispatch_progress'], 34 * 100 / 700)
            self.assertEqual(summary['receipt_progress'], 2 if count == 4 else 5.5)
            members = listing.data['data'][0]['sewing_products']
            self.assertEqual([row['id'] for row in members], self.ids)
            for member, returned in zip(members, [4, 0 if count == 4 else 7]):
                self.assertEqual([int(q['quantity']) for q in member['returned_quantities']], [returned])
                plan = self.client.get(BASE + member['id'] + '/', {'warehouse_stage': 'all'}).data['data']['plan_summary']
                self.assertCountEqual(member['dispatched_quantities'], [
                    {'unit': q['unit'], 'quantity': q['dispatched_quantity']} for q in plan['input_totals']])
                self.assertCountEqual(member['planned_quantities'], [
                    {'unit': q['unit'], 'quantity': q['planned_quantity']} for q in plan['quantity_totals']])
        received = self.client.get('/api/v1/outsourcing-movements/', {'by_task': True, 'direction': 'receipt'})
        self.assertEqual(received.status_code, 200, received.data)
        self.assertEqual(len({r['voucher_number'] for r in received.data['data']}), 2)
        saved = SewingGroupRecord.objects.get(kind='DISPATCH')
        void = {'client_request_id': str(uuid4()), 'record_kind': 'DISPATCH',
                'record_id': str(saved.pk), 'operation': 'DELETE'}
        self.write('plan-record-correction', void)
        self.write('plan-record-correction', void)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.quantity, 8)
        self.assertEqual(MaterialStockMovement.objects.filter(source_type=GROUP_MATERIAL_REVERSAL).count(), 1)
        listing = self.client.get('/api/v1/unified-outsourcing-orders/')
        self.assertEqual(listing.status_code, 200, listing.data)
        summary = listing.data['data'][0]['plan_summary']
        self.assertEqual(summary['dispatch_progress'], 0)
        self.assertEqual(summary['receipt_progress'], 5.5)

    def test_whole_batch_rolls_back_and_auxiliary_only_can_ship(self):
        self.write('plan-dispatch', {**self.dispatch, 'materials': [{**self.material, 'quantity': '9'}]}, 409)
        self.assertFalse(TubeOutsourcingInput.objects.filter(order__plan_id__in=self.ids).exists())
        self.assertFalse(SewingGroupRecord.objects.exists())
        self.write('plan-dispatch', {**self.dispatch, 'products': []})
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.quantity, 5)
        self.assertFalse(TubeOutsourcingInput.objects.filter(order__plan_id__in=self.ids).exists())
        listing = self.client.get('/api/v1/unified-outsourcing-orders/')
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual(listing.data['data'][0]['plan_summary']['dispatch_progress'], 0)
        self.write('plan-dispatch', {**self.dispatch, 'products': [],
            'materials': [{**self.material, 'quantity': '1'}]}, 409)

    def test_child_number_finds_only_its_own_shared_material_dispatch(self):
        for product, materials in zip(self.rows, ([self.material], [])):
            self.write('plan-dispatch', {**self.dispatch, 'products': [product], 'materials': materials,
                                         'client_request_id': str(uuid4())})
        sent, other = SewingGroupRecord.objects.filter(kind='DISPATCH')
        for batch, expected in [(sent, 1), (other, 0)]:
            child, = batch.product_records
            number = TubeOutsourcingOrder.objects.get(pk=child['record_id']).order_number
            response = self.client.get('/api/v1/material-stock-records/', {
                'direction': 'OUT', 'section': 'AUXILIARY', 'q': number,
            })
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['total'], expected)
            if expected:
                row, = response.data['data']
                self.assertEqual(row['outbound']['number'], sent.record_number)
                self.assertEqual(Decimal(row['actual_quantity']), 3)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.quantity, 5)

    def test_unknown_members_and_legacy_material_payload_are_rejected(self):
        self.write('plan-dispatch', {**self.dispatch, 'products': [{**self.rows[0], 'plan_id': str(uuid4())}]}, 400)
        data = {**self.rows[0]['batches'][0], 'client_request_id': str(uuid4()), 'actual_dispatch_date': self.today}
        self.write('plan-dispatch', data, 409)
        self.client.logout()
        self.assertIn(self.client.get(self.url + 'sewing-group-materials/').status_code, [401, 403])
        self.assertFalse(SewingGroupRecord.objects.exists())

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_workshop_dispatch_scope_can_send_pieces_but_cannot_take_shared_stock(self):
        workshop, _ = Workshop.objects.get_or_create(name='车缝车间')
        self.cut_craft.workshop = workshop
        self.cut_craft.save(update_fields=['workshop'])
        for product in [self.schedule_product, self.second_product]:
            ProductionScheduleProductCraft.objects.create(schedule_product=product, craft=self.cut_craft,
                craft_type_snapshot='INTERNAL', craft_name_snapshot=self.cut_craft.name, plan_category='CUTTING')
        self.scoped_actor()
        self.grant('outsourcing.confirm_dispatch_outsourcingorder', 'WORKSHOP', [workshop])
        options = self.client.get(self.url + 'sewing-group-materials/')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data['data']['material_rows'], [])
        self.write('plan-dispatch', self.dispatch, 403)
        self.assertFalse(SewingGroupRecord.objects.exists())
        self.write('plan-dispatch', {**self.dispatch, 'materials': []})
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.quantity, 8)

    def test_combined_receipt_rolls_back_if_second_color_line_does_not_belong(self):
        first = TubeOutsourcingLine.objects.get(order_id=self.ids[0])
        item = {'order_line_id': str(first.pk), 'received_quantity': 1, 'zone_id': str(self.semi_zone.pk)}
        data = {'client_request_id': str(uuid4()), 'receipt_date': self.today,
                'warehouse_id': str(self.semi_zone.warehouse_id),
                'products': [{'plan_id': key, 'lines': [item]} for key in self.ids]}
        self.write('plan-receipt', data, 400)
        self.assertFalse(PublicStockMovement.objects.filter(source_type='TUBE_OUTSOURCING_RETURN').exists())
        self.assertFalse(SewingGroupRecord.objects.exists())

    def test_catalog_auxiliary_is_debited_and_restored_without_product_or_bom_attribution(self):
        from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
        from apps.inventory.public_stock_services import credit_public_stock
        from apps.material_catalog.models import MaterialCatalog
        from apps.reference_data.models import ProductionUnit

        unit, _ = ProductionUnit.objects.get_or_create(unit_name='米', defaults={'unit_code': 'GROUP-M'})
        catalog = MaterialCatalog.objects.create(category_key='AUXILIARY', template_key='TAPE', name='合单包边带')
        selected = {'schema_version': 1, 'catalog_id': str(catalog.pk), 'catalog_version': catalog.updated_at.isoformat(),
            'category_key': 'AUXILIARY', 'template_key': 'TAPE', 'name': catalog.name, 'scope': 'BASE',
            'processing_state': 'RAW', 'processing_stage': 'RAW', 'completed_craft': None, 'semi_kind': None,
            'attributes': {'material': '涤纶', 'width': '25mm', 'color': '黑色'}, 'unit_id': str(unit.pk),
            'unit_name': unit.unit_name, 'display_name': '合单包边带 / 米'}
        for line in BomLine.objects.filter(part_name='共用扣件'):
            BomLine.objects.create(section=line.section, line_number=3, part_name='合单包边带', category='辅料',
                unit=unit.unit_name, unit_consumption='1', total_consumption='100', material_catalog=catalog,
                material_selection_snapshot=selected, raw_values={'purchase_required': True})
        identity = build_catalog_stock_identity(material_catalog_id=catalog.pk, material_selection_snapshot=selected)
        balance = credit_public_stock(identity=identity, zone=self.raw_zone, quantity=8, source_type='TEST_GROUP_TAPE',
            source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee).balance
        rows = self.client.get(self.url + 'sewing-group-materials/').data['data']['material_rows']
        [tape] = [r for r in rows if r['name'] == catalog.name]
        self.write('plan-dispatch', {**self.dispatch, 'products': [], 'materials': [
            {**self.material, 'material_key': tape['material_key'], 'quantity': '2.5'}]})
        movement = PublicStockMovement.objects.get(source_type=GROUP_MATERIAL_SOURCE)
        self.assertEqual((movement.production_task_id, movement.product_line_id, movement.bom_line_id),
                         (self.task.pk, None, None))
        balance.refresh_from_db()
        self.assertEqual(balance.quantity, 5.5)
        record = SewingGroupRecord.objects.get()
        self.write('plan-record-correction', {'client_request_id': str(uuid4()), 'record_kind': 'DISPATCH',
            'record_id': str(record.pk), 'operation': 'UPDATE', 'business_date': self.today, 'products': []})
        self.write('plan-record-correction', {'client_request_id': str(uuid4()), 'record_kind': 'DISPATCH',
            'record_id': str(record.pk), 'operation': 'DELETE'})
        restored = PublicStockMovement.objects.get(source_type=GROUP_MATERIAL_REVERSAL)
        self.assertEqual((restored.production_task_id, restored.product_line_id, restored.bom_line_id),
                         (self.task.pk, None, None))
        balance.refresh_from_db()
        self.assertEqual(balance.quantity, 8)

    def test_two_colors_can_share_one_receipt_and_correct_only_original_parts(self):
        products = []
        lines = [TubeOutsourcingLine.objects.get(order_id=pk) for pk in self.ids]
        for line, count in zip(lines, [2, 3]):
            products.append({'plan_id': str(line.order_id), 'lines': [
                {'order_line_id': str(line.pk), 'received_quantity': count, 'zone_id': str(self.semi_zone.pk)}]})
        payload = {'client_request_id': str(uuid4()), 'receipt_date': self.today,
                   'warehouse_id': str(self.semi_zone.warehouse_id), 'products': products}
        previous = self.etag
        self.write('plan-receipt', payload)
        self.write('plan-receipt', payload, etag=previous)
        self.write('plan-receipt', {**payload, 'client_request_id': str(uuid4())}, 412, etag=previous)
        record = SewingGroupRecord.objects.get(kind='RECEIPT')
        self.assertEqual(len(record.product_records), 2)
        correction = {'client_request_id': str(uuid4()), 'record_kind': 'RECEIPT',
            'record_id': str(record.pk), 'operation': 'UPDATE', 'business_date': self.today, 'products': [
                {'record_id': link['record_id'], 'lines': [{'component_identity': str(line.component_identity),
                    'quantity': count}]} for link, line, count in zip(record.product_records, lines, [1, 5])]}
        self.write('plan-record-correction', correction)
        self.assertCountEqual(TubeOutsourcingLine.objects.filter(order_id__in=self.ids)
            .values_list('order_id', 'plan_receipt_lines__received_quantity'), [
                (lines[0].order_id, 1), (lines[1].order_id, 5)])
        self.assertCountEqual(PublicStockMovement.objects.filter(source_type='TUBE_PLAN_RECEIPT_CORRECTION')
            .values_list('product_line_id', 'direction', 'quantity'), [
                (self.product_line.pk, 'OUT', 1), (self.second_line.pk, 'IN', 2)])
