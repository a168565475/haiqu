from copy import copy
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft
from ..fabric_plan_groups import _sewing_part_key
from ..models import OutsourcingFactoryCraft, TubeOutsourcingOrder
from .test_part_flow_plan_api import BASE, PartFlowPlanFixture


class SewingGroupFixture(PartFlowPlanFixture):
    def setUp(self):
        super().setUp()
        self.second_line = self.duplicate(self.product_line, line_number=2)
        self.second_product = self.duplicate(self.schedule_product, product_line=self.second_line, line_number=2)
        for link in self.schedule_product.crafts.all():
            self.duplicate(link, schedule_product=self.second_product)
        self.second_bom = self.duplicate(self.bom, product_line=self.second_line, bom_number='BOM-GROUP-2',
            product_color_name_snapshot='湖蓝', product_color_code_snapshot='7716C')
        fabric_section = self.duplicate(self.fabric.section, bom=self.second_bom)
        section = self.duplicate(self.part.section, bom=self.second_bom)
        fabric = self.duplicate(self.fabric, section=fabric_section, component_identity=uuid4())
        self.second_part = self.duplicate(self.part, section=section, component_identity=uuid4())
        self.second_piece = self.duplicate(self.parts[0], section=section, parent_part=self.second_part,
            fabric_source_line=fabric, component_identity=uuid4())

    def duplicate(self, source, **changes):
        target = copy(source)
        target.pk = uuid4()
        for key, value in changes.items():
            setattr(target, key, value)
        target.save(force_insert=True)
        return target

    def group_payload(self):
        entries = []
        for product, part in [(self.schedule_product, self.part), (self.second_product, self.second_part)]:
            context = self.client.get(BASE + 'source-context/', {'schedule_product_id': str(product.pk),
                'source_kind': 'CUTTING', 'craft_id': str(self.external_sewing.pk), 'is_plan': True})
            self.assertEqual(context.status_code, 200, context.data)
            entries.append({'schedule_product_id': str(product.pk), 'source_kind': 'CUTTING',
                'source_revision': context.data['data']['source_revision'],
                'lines': [{'component_identity': str(part.component_identity), 'quantity': 100,
                    'factory_id': str(self.factory.pk), 'unit_price': '2'}]})
        return {'client_request_id': str(uuid4()), 'is_plan': True, 'products': entries,
            'craft_id': str(self.external_sewing.pk), 'planned_dispatch_date': str(timezone.localdate()),
            'expected_return_date': str(timezone.localdate())}


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
    MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class SewingGroupTests(SewingGroupFixture, APITestCase):
    def test_old_blank_spec_in_saved_group_matches_unknown_only_with_original_processing_details(self):
        # 两款都选只有同一张裁片的部位，一款规格留空，一款明确写了未知。
        self.part = self.duplicate(self.part, component_identity=uuid4(), line_number=5)
        self.duplicate(self.parts[0], parent_part=self.part, component_identity=uuid4(), line_number=6)
        self.second_part.specification = '未知'
        self.second_part.save(update_fields=['specification'])
        old_key = _sewing_part_key(self.part, normalize=False)
        response = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        plan = TubeOutsourcingOrder.objects.get(product_line=self.product_line, is_plan=True)
        url = f'{BASE}{plan.pk}/'
        saved = self.client.get(url).data['data']['lines'][0]
        self.assertEqual(saved['specification'], '未知')
        self.assertNotEqual(saved['fabric_plan_part_key'], old_key)
        other = TubeOutsourcingOrder.objects.get(product_line=self.second_line, is_plan=True)
        other_line = self.client.get(f'{BASE}{other.pk}/').data['data']['lines'][0]
        self.assertEqual(saved['fabric_plan_part_key'], other_line['fabric_plan_part_key'])
        self.assertNotEqual(saved['component_identity'], other_line['component_identity'])

        row = next(r for r in plan.source_snapshot['rows'] if r['component_identity'] == str(self.part.component_identity))
        row.update(specification='', fabric_plan_part_key=old_key)
        plan.save(update_fields=['source_snapshot'])
        line = plan.lines.get(component_identity=self.part.component_identity)
        self.assertEqual(line.snapshot['public_output_identity']['identity_snapshot']['specification'], '')
        line.snapshot['specification'] = ''
        line.save(update_fields=['snapshot'])
        historical = self.client.get(url).data['data']['lines'][0]
        self.assertEqual(historical['specification'], '未知')
        self.assertEqual(historical['fabric_plan_part_key'], saved['fabric_plan_part_key'])
        line.refresh_from_db()
        self.assertEqual(line.snapshot['specification'], '')

        self.part.notes = '后来更改的车缝要求'
        self.part.save(update_fields=['notes'])
        self.assertEqual(self.client.get(url).data['data']['lines'][0]['fabric_plan_part_key'], old_key)

    def test_creation_options_keep_only_unplanned_colors_for_the_entry(self):
        url = BASE + 'options/'
        query = {'category': 'cutting', 'for_creation': 'true'}
        first, second = str(self.product_line.pk), str(self.second_line.pk)
        payload = self.group_payload()
        entries = payload.pop('products')
        created = self.client.post(BASE, {**payload, **entries[0]}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        tasks = self.client.get(url, query).data['data']['tasks']
        self.assertEqual([[p['id'] for p in t['products']] for t in tasks], [[second]])
        printing = self.client.get('/api/v1/cut-piece-printing-orders/options/', {'for_creation': 'true'})
        self.assertEqual({p['id'] for t in printing.data['data']['tasks'] for p in t['products']}, {first, second})
        unfiltered = self.client.get(url, {'category': 'cutting'}).data['data']['tasks']
        self.assertEqual({p['id'] for t in unfiltered for p in t['products']}, {first, second})
        second_plan = self.client.post(BASE, {**payload, **entries[1], 'client_request_id': str(uuid4())}, format='json')
        self.assertEqual(second_plan.status_code, 201, second_plan.data)
        self.assertEqual(self.client.get(url, query).data['data']['tasks'], [])
        original = created.data['data']
        cancelled = self.client.post(BASE + original['id'] + '/cancel/', {'client_request_id': str(uuid4())},
            format='json', HTTP_IF_MATCH=original['etag'])
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        self.assertEqual([p['id'] for p in self.client.get(url, query).data['data']['tasks'][0]['products']], [first])
        self.schedule_product.crafts.filter(craft=self.external_sewing).update(
            removed_at=timezone.now(), removed_by_employee=self.employee)
        self.assertEqual(self.client.get(url, query).data['data']['tasks'], [])

    def test_product_lines_keep_their_dates_and_share_the_latest_header(self):
        payload = self.group_payload()
        today = timezone.localdate()
        earliest = str(today - timedelta(days=1))
        later = str(today + timedelta(days=4))
        first, second = (p['lines'][0] for p in payload['products'])
        second['expected_return_date'] = earliest
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 400)
        self.assertFalse(TubeOutsourcingOrder.objects.filter(is_plan=True).exists())
        second['expected_return_date'] = later
        created = self.client.post(BASE, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        members = created.data['data']['sewing_products']
        for member, due in zip(members, [str(today), later], strict=True):
            data = self.client.get(BASE + member['id'] + '/').data['data']
            self.assertEqual((data['expected_return_date'], data['lines'][0]['expected_return_date']), (later, due))
        first['expected_return_date'] = str(today)
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 200)
        first['expected_return_date'] = later
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 409)

    def test_create_retry_detail_and_filtered_list(self):
        payload = self.group_payload()
        response = self.client.post(BASE, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        group = response.data['data']
        self.assertEqual(group['sewing_group_id'], group['id'])
        members = group['sewing_products']
        self.assertEqual([row['line_number'] for row in members], [1, 2])
        self.assertEqual({row['order_number'] for row in members}, {group['order_number']})
        self.assertEqual(members[1]['product_color_display'], '湖蓝（7716C）')
        pdf = self.client.get(BASE + group['id'] + '/print-pdf/')
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        content = b''.join(pdf.streaming_content)
        self.assertTrue(content.startswith(b'%PDF-') and content.rstrip().endswith(b'%%EOF'))
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 200)
        recovered = self.client.get(BASE + 'by-request/' + payload['client_request_id'] + '/')
        self.assertEqual(recovered.data['data']['id'], group['id'])
        detail = self.client.get(BASE + members[1]['id'] + '/').data['data']
        self.assertEqual(detail['order_number'], group['order_number'])
        self.assertEqual(detail['product_line_id'], str(self.second_line.pk))
        for filters in ({}, {'search': '7716C'}, {'product_line_id': str(self.second_line.pk)}, {'warehouse_stage': 'all'}):
            result = self.client.get('/api/v1/unified-outsourcing-orders/', filters)
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.data['meta']['total'], 1)
            row = result.data['data'][0]
            self.assertEqual((row['product_count'], row['id']), (2, group['id']))
        new_payload = {**payload, 'client_request_id': str(uuid4())}
        self.assertEqual(self.client.post(BASE, new_payload, format='json').status_code, 409)
        self.assertEqual(TubeOutsourcingOrder.objects.filter(is_plan=True).count(), 2)
        change = self.client.patch(BASE + group['id'] + '/plan-quantity/',
            {'lines': [{'order_line_id': group['lines'][0]['id'], 'quantity': 95}]},
            format='json', HTTP_IF_MATCH=group['etag'])
        self.assertEqual(change.status_code, 200, change.data)
        stale = self.client.post(BASE + members[1]['id'] + '/cancel/', {'client_request_id': str(uuid4())},
            format='json', HTTP_IF_MATCH=detail['etag'])
        self.assertEqual(stale.status_code, 412)
        detail = self.client.get(BASE + members[1]['id'] + '/').data['data']
        cancel = self.client.post(BASE + members[1]['id'] + '/cancel/', {'client_request_id': str(uuid4())},
            format='json', HTTP_IF_MATCH=detail['etag'])
        self.assertEqual(cancel.status_code, 200, cancel.data)
        self.assertEqual(TubeOutsourcingOrder.objects.filter(is_plan=True, status='CANCELLED').count(), 2)

    def test_warehouse_opens_visible_color_when_first_product_is_internal(self):
        craft, _ = Craft.objects.get_or_create(plan_category='SEWING',
            defaults={'craft_type': 'INTERNAL', 'name': '本厂车缝', 'workshop': self.workshop})
        ProductionScheduleProductCraft.objects.get_or_create(schedule_product=self.schedule_product,
            craft=craft, defaults={'craft_type_snapshot': 'INTERNAL', 'craft_name_snapshot': craft.name,
                                   'plan_category': 'SEWING'})
        factory = self.duplicate(self.factory, name='本厂', factory_number='GROUP-INTERNAL')
        OutsourcingFactoryCraft.objects.create(factory=factory, craft=self.external_sewing, craft_name_snapshot=self.external_sewing.name)
        payload = self.group_payload()
        internal_due = str(timezone.localdate() + timedelta(days=1))
        payload['products'][0]['lines'][0]['expected_return_date'] = internal_due
        response = self.client.post(BASE, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        # 以前合单时第一款选了“本厂”的旧单。
        first = TubeOutsourcingOrder.objects.get(pk=response.data['data']['id'])
        line = first.lines.get()
        first.source_snapshot['sewing_part_assignments'] = {
            'has_external': False, 'internal_factory_id': str(factory.pk), 'internal': [{
                'component_identity': str(line.component_identity), 'bom_line_id': str(line.bom_line_id),
                'part_name': self.part.part_name, 'unit': self.part.unit, 'quantity': line.quantity,
                'factory_id': str(factory.pk), 'factory_name': factory.name, 'unit_price': str(line.unit_price),
                'expected_return_date': internal_due}]}
        first.lines.all().delete()
        first.save(update_fields=['source_snapshot'])
        group = self.client.get(BASE + str(first.pk) + '/').data['data']
        self.assertEqual(group['internal_sewing_parts'][0]['expected_return_date'], internal_due)
        visible = group['sewing_products'][1]['id']
        workshop = self.client.get('/api/v1/unified-outsourcing-orders/', {'search': group['order_number']})
        self.assertEqual(workshop.status_code, 200, workshop.data)
        combined, = workshop.data['data']
        self.assertEqual(combined['planned_amount'], '400.00')
        self.assertEqual(combined['bom_quantities'], [{'unit': self.part.unit, 'quantity': '200'}])
        self.assertTrue(combined['dispatch_required'])
        warehouse = {'warehouse_stage': 'all'}
        result = self.client.get('/api/v1/unified-outsourcing-orders/', warehouse)
        self.assertEqual(result.data['meta']['total'], 1)
        row = result.data['data'][0]
        self.assertEqual(row['planned_amount'], '200.00')
        self.assertEqual(row['bom_quantities'], [{'unit': self.part.unit, 'quantity': '100'}])
        self.assertEqual((row['id'], row['product_count'], row['order_number']), (visible, 1, group['order_number']))
        self.assertEqual([p['id'] for p in row['sewing_products']], [visible])
        self.assertEqual(row['sewing_products'][0]['planned_quantities'], [
            {'unit': amount['unit'], 'quantity': amount['planned_quantity']} for amount in row['plan_summary']['quantity_totals']])
        self.assertEqual(self.client.get(BASE + group['id'] + '/', warehouse).status_code, 404)
        detail = self.client.get(BASE + visible + '/', warehouse).data['data']
        self.assertEqual([p['id'] for p in detail['sewing_products']], [visible])
        self.assertEqual(detail['order_number'], group['order_number'])

    def test_list_filters_the_status_of_the_visible_group(self):
        group = self.client.post(BASE, self.group_payload(), format='json').data['data']
        first, second = [row['id'] for row in group['sewing_products']]
        TubeOutsourcingOrder.objects.filter(pk=first).update(status='COMPLETED')
        TubeOutsourcingOrder.objects.filter(pk=second).update(status='PROCESSING')
        url = '/api/v1/unified-outsourcing-orders/'
        for status, expected in [('COMPLETED', 0), ('PENDING_DISPATCH', 0), ('PROCESSING', 1)]:
            listing = self.client.get(url, {'status': status})
            self.assertEqual(listing.status_code, 200, listing.data)
            self.assertEqual(listing.data['meta']['total'], expected)
            if expected:
                self.assertEqual(listing.data['data'][0]['status'], status)

    def test_second_color_failure_rolls_back_the_whole_group(self):
        payload = self.group_payload()
        payload['products'][1]['source_revision'] = 'x' * 64
        refused = self.client.post(BASE, payload, format='json')
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.data['error']['code'], 'SEWING_GROUP_PRODUCT_CONFLICT')
        self.assertEqual(refused.data['error']['meta']['schedule_product_id'], str(self.second_product.pk))
        self.assertFalse(TubeOutsourcingOrder.objects.filter(is_plan=True).exists())
        payload['products'][1] = payload['products'][0]
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 400)
