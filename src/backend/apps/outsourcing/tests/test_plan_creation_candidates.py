from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomStatus
from apps.inventory.models import PublicStockBalance

from ..fabric_plan_groups import fabric_plan_part_key
from ..models import TubeOutsourcingOrder
from .test_part_flow_plan_api import BASE
from .test_sewing_group import SewingGroupFixture


PRINTING = '/api/v1/cut-piece-printing-orders/'


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
    MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PlanCreationCandidateTests(SewingGroupFixture, APITestCase):
    def candidates(self, entry, *, creation=True):
        path = PRINTING if entry == 'printing' else BASE
        query = {'category': 'cutting'} if entry == 'sewing' else {}
        if creation:
            query['for_creation'] = 'true'
        response = self.client.get(path + 'options/', query)
        self.assertEqual(response.status_code, 200, response.data)
        tasks = response.data['data']['tasks']
        self.assertTrue(all(task['products'] for task in tasks))
        return {product['id'] for task in tasks for product in task['products']}

    def test_newest_unarchived_bom_must_be_verified_and_match_order_quantity(self):
        first = str(self.product_line.pk)
        newest = self.duplicate(self.bom, version_number=self.bom.version_number + 1,
            bom_number='BOM-NEW-PENDING', status=BomStatus.PENDING_CONFIRMATION)
        for entry in ('tube', 'sewing', 'printing'):
            self.assertNotIn(first, self.candidates(entry), entry)
        newest.archived_at = timezone.now()
        newest.save(update_fields=['archived_at'])
        for entry in ('tube', 'sewing', 'printing'):
            self.assertIn(first, self.candidates(entry), entry)
        self.bom.order_quantity = self.product_line.quantity + 1
        self.bom.save(update_fields=['order_quantity'])
        for entry in ('tube', 'sewing', 'printing'):
            self.assertNotIn(first, self.candidates(entry), entry)
            self.assertIn(first, self.candidates(entry, creation=False), entry)
        self.bom.archived_at = timezone.now()
        self.bom.save(update_fields=['archived_at'])
        for entry in ('tube', 'sewing', 'printing'):
            self.assertNotIn(first, self.candidates(entry), entry)
        self.assertIn(first, self.candidates('tube', creation=False))
        self.assertIn(first, self.candidates('sewing', creation=False))

    def test_entry_requires_its_own_bom_components(self):
        first, second = str(self.product_line.pk), str(self.second_line.pk)
        self.assertEqual(self.candidates('tube'), {first})
        self.assertEqual(self.candidates('sewing'), {first, second})
        self.assertEqual(self.candidates('printing'), {first, second})
        self.second_piece.delete()
        self.second_part.delete()
        self.assertEqual(self.candidates('sewing'), {first})
        self.assertEqual(self.candidates('printing'), {first})
        self.assertIn(second, self.candidates('sewing', creation=False))

    def test_one_remaining_unissued_piece_keeps_color_available_for_printing(self):
        first, second = str(self.product_line.pk), str(self.second_line.pk)
        payload = self.group_payload()
        first_entry = payload.pop('products')[0]
        order = self.post_order({**payload, **first_entry}).data['data']
        batches = [(self.parts, {first, second}), ([self.cotton], {second})]
        for pieces, expected in batches:
            shipment = {'client_request_id': str(uuid4()), 'actual_dispatch_date': str(timezone.localdate()),
                'source_kind': 'CUTTING', 'inputs': [
                    {'component_identity': str(piece.component_identity), 'quantity': 1} for piece in pieces]}
            response = self.client.post(BASE + order['id'] + '/plan-dispatch/', shipment, format='json',
                HTTP_IF_MATCH=order['etag'])
            self.assertEqual(response.status_code, 200, response.data)
            order = response.data['data']
            self.assertEqual(self.candidates('printing'), expected)
        self.assertEqual(self.candidates('printing', creation=False), {first, second})

    def test_zero_cut_piece_stock_still_allows_print_plan_creation(self):
        second = str(self.second_line.pk)
        self.assertFalse(PublicStockBalance.objects.filter(zone=self.semi_zone, quantity__gt=0).exists())
        self.assertIn(second, self.candidates('printing'))
        query = {'product_line_id': second, 'craft_id': str(self.print_craft.pk)}
        context = self.client.get(PRINTING + 'source-context/', query)
        self.assertEqual(context.status_code, 200, context.data)
        data = context.data['data']
        today = str(timezone.localdate())
        payload = {**query, 'is_plan': True, 'source_kind': 'CUTTING', 'client_request_id': str(uuid4()),
            'source_revision': data['source_revision'], 'planned_dispatch_date': today, 'expected_return_date': today,
            'lines': [{'component_identity': str(self.second_piece.component_identity), 'factory_id': str(self.factory.pk),
                'unit_price': '1.20', 'quantity': data['rows'][0]['order_required']}]}
        created = self.client.post(PRINTING, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertNotIn(second, self.candidates('printing'))

    def test_print_piece_keeps_real_part_and_piece_sizes_distinct(self):
        piece = self.parts[0]
        piece.specification = ''
        self.part.specification = ''
        key = fabric_plan_part_key(piece)
        self.assertIsNotNone(key)
        piece.specification = self.part.specification = '未知'
        self.assertEqual(fabric_plan_part_key(piece), key)
        self.part.specification = '82×49'
        self.assertNotEqual(fabric_plan_part_key(piece), key)
        self.part.specification = ''
        piece.specification = '82×49'
        self.assertNotEqual(fabric_plan_part_key(piece), key)

    def test_print_group_includes_first_color_and_keeps_original_piece_parent(self):
        self.second_part.specification = '未知'
        self.second_part.save(update_fields=['specification'])
        entries, keys = [], []
        for product, piece in [(self.product_line, self.parts[0]), (self.second_line, self.second_piece)]:
            query = {'product_line_id': str(product.pk), 'craft_id': str(self.print_craft.pk)}
            response = self.client.get(PRINTING + 'source-context/', query)
            self.assertEqual(response.status_code, 200, response.data)
            source = response.data['data']
            row = next(r for r in source['rows'] if r['component_identity'] == str(piece.component_identity))
            keys.append(row['fabric_plan_part_key'])
            entries.append({'product_line_id': query['product_line_id'], 'source_kind': 'CUTTING',
                'source_revision': source['source_revision'], 'lines': [{'component_identity': row['component_identity'],
                    'factory_id': str(self.factory.pk), 'quantity': row['order_required'], 'unit_price': '0.50'}]})
        self.assertTrue(keys[0])
        self.assertEqual(keys[0], keys[1])
        today = str(timezone.localdate())
        created = self.client.post(PRINTING, {'client_request_id': str(uuid4()), 'is_plan': True, 'products': entries,
            'craft_id': str(self.print_craft.pk), 'planned_dispatch_date': today, 'expected_return_date': today},
            format='json')
        self.assertEqual(created.status_code, 201, created.data)
        root = TubeOutsourcingOrder.objects.get(pk=created.data['data']['id'])
        self.assertIsNone(root.sewing_group_id)
        members = created.data['data']['sewing_products']
        self.assertEqual(len(members), 2)
        for member in members:
            detail = self.client.get(PRINTING + member['id'] + '/').data['data']['lines'][0]
            self.assertEqual(detail['parent_name'], '床面')
            self.assertEqual(detail['fabric_plan_part_key'], keys[0])
        # 已有总单首款用了未统一空规格的旧键，读详情只换算展示，不回写旧单。
        piece = self.parts[0]
        old_key = fabric_plan_part_key(piece, normalize=False)
        original = next(r for r in root.source_snapshot['rows'] if r['component_identity'] == str(piece.component_identity))
        original['fabric_plan_part_key'] = old_key
        root.save(update_fields=['source_snapshot'])
        url = PRINTING + str(root.pk) + '/'
        self.assertEqual(self.client.get(url).data['data']['lines'][0]['fabric_plan_part_key'], keys[0])
        root.refresh_from_db()
        self.assertEqual(next(r for r in root.source_snapshot['rows']
            if r['component_identity'] == str(piece.component_identity))['fabric_plan_part_key'], old_key)
        self.part.part_name = '新部位'
        self.part.save(update_fields=['part_name'])
        historical = self.client.get(url).data['data']['lines'][0]
        self.assertEqual(historical['parent_name'], '床面')
        self.assertEqual(historical['fabric_plan_part_key'], old_key)
