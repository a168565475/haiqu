from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.boms.models import BomStatus
from apps.inventory.models import PublicStockBalance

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
