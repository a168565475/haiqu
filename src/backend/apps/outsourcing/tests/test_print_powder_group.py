"""同一生产任务的两个颜色合单，按产品凭证追溯每次收发。"""
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.inventory import warehouse_workbench_internal as board
from apps.inventory.models import PublicStockBalance, PublicStockMovement
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.reference_data.models import ProductionUnit
from ..models import TubeOutsourcingInput, TubeOutsourcingLine, TubeOutsourcingOrder
from ..plan_models import SewingGroupRecord
from .test_cut_piece_printing_access import PRINT
from .test_sewing_group import BASE, SewingGroupFixture


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PrintPowderGroupTests(SewingGroupFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.bom.product_color_name_snapshot, self.bom.product_color_code_snapshot = '卡其', '16-0726TCX'
        self.bom.save(update_fields=['product_color_name_snapshot', 'product_color_code_snapshot'])
        for fabric, bom in [(self.fabric, self.bom), (self.second_piece.fabric_source_line, self.second_bom)]:
            fabric.raw_values = {**fabric.raw_values, 'fabric_color_name': bom.product_color_name_snapshot,
                                 'fabric_color_code': bom.product_color_code_snapshot}
            fabric.save(update_fields=['raw_values'])
        self.colors = [self.schedule_product, self.second_product]
        self.date = str(timezone.localdate())
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.client.credentials(HTTP_X_CSRFTOKEN=self.client.cookies['csrftoken'].value)

    def get_data(self, path, query=None):
        response = self.client.get(path, query or {})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def create_group(self, endpoint, craft, components, *, area=False):
        printing = endpoint == PRINT
        source = 'CUTTING' if printing else 'METAL'
        products = []
        for index, (product, component) in enumerate(zip(self.colors, components)):
            ref = ({'product_line_id': str(product.product_line_id)} if printing
                   else {'schedule_product_id': str(product.pk)})
            context = self.get_data(endpoint + 'source-context/', {
                **ref, 'is_plan': 'true', 'source_kind': source, 'craft_id': str(craft.pk)})
            row = next(r for r in context['rows'] if r['component_identity'] == str(component.component_identity))
            self.assertFalse(row['blockers'])
            line = {'component_identity': row['component_identity'], 'quantity': row['order_required'],
                    'unit_price': '2.50', 'factory_id': str(self.factory.pk)}
            if area and index == 1:
                line['price_unit'] = 'SQUARE_METER'
            products.append({**ref, 'source_kind': source, 'source_revision': context['source_revision'], 'lines': [line]})
        request = {'products': products, 'is_plan': True, 'planned_dispatch_date': self.date,
                   'expected_return_date': self.date, 'client_request_id': str(uuid4())}
        if printing:
            request['craft_id'] = str(craft.pk)
        result = self.client.post(endpoint, request, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        order = result.data['data']
        members = order['sewing_products']
        self.assertEqual([m['product_color_display'] for m in members], ['卡其（16-0726TCX）', '湖蓝（7716C）'])
        self.assertEqual([m['order_number'] for m in members], [order['order_number']] * 2)
        self.assertEqual([m['product_line_id'] for m in members], [str(p.product_line_id) for p in self.colors])
        self.assertEqual({(str(r.order_id), r.component_identity) for r in TubeOutsourcingLine.objects.filter(
            order_id__in=[m['id'] for m in members])}, {(m['id'], c.component_identity) for m, c in zip(members, components)})
        listing = self.get_data('/api/v1/unified-outsourcing-orders/', {'search': self.task.task_number})
        self.assertEqual([row['id'] for row in listing if row['craft']['id'] == str(craft.pk)], [order['id']])
        return order

    def write_group(self, order, action, *, replay=False, **data):
        url = BASE + order['id'] + '/plan-' + action + '/'
        payload = {'client_request_id': str(uuid4()), **data}
        response = self.client.post(url, payload, format='json', HTTP_IF_MATCH=order['etag'])
        self.assertEqual(response.status_code, 200, response.data)
        if replay:
            retry = self.client.post(url, payload, format='json', HTTP_IF_MATCH=order['etag'])
            self.assertEqual(retry.status_code, 200, retry.data)
            self.assertEqual(retry['ETag'], response['ETag'])
        return response.data['data']

    def issue(self, order, components, sent, *, printing):
        batches = []
        for member, component, quantity in zip(order['sewing_products'], components, sent):
            identity = build_semi_finished_identity(bom_line=component, completed_craft=self.cut_craft if printing else self.craft,
                unit=ProductionUnit.objects.get(unit_name='片' if printing else '支'))
            credit_public_stock(identity=identity, zone=self.semi_zone, quantity=quantity, actor_employee=self.employee,
                source_type='TEST_COLOR_GROUP_OPENING', source_id=uuid4(), source_line_id=uuid4())
            batch = {'zone_id': str(self.semi_zone.pk), 'source_kind': 'PUBLIC_PIECE' if printing else 'PUBLIC_SEMI',
                     'lines': [{'component_identity': str(component.component_identity), 'quantity': quantity,
                                'factory_id': str(self.factory.pk)}]}
            batches.append({'plan_id': member['id'], 'batches': [batch]})
        updated = self.write_group(order, 'dispatch', products=batches, actual_dispatch_date=self.date, replay=True)
        record = SewingGroupRecord.objects.get(order_id=order['id'], kind='DISPATCH')
        self.assertEqual(len(record.product_records), 2)
        children = TubeOutsourcingOrder.objects.filter(pk__in=[r['record_id'] for r in record.product_records])
        self.assertCountEqual(children.values_list('plan__product_line_id', 'lines__bom_line_id', 'lines__quantity'),
                              [(p.product_line_id, c.pk, q) for p, c, q in zip(self.colors, components, sent)])
        if not printing:
            self.assertCountEqual(children.values_list('lines__bom_line_id', 'lines__snapshot__pieces_per_product'),
                                  [(component.pk, component.pieces_per_product) for component in components])
        self.assertCountEqual(PublicStockMovement.objects.filter(source_id__in=children, direction='OUT')
                              .values_list('product_line_id', 'bom_line_id', 'quantity'),
                              [(p.product_line_id, c.pk, q) for p, c, q in zip(self.colors, components, sent)])
        return updated

    def receive_twice(self, order, sent, receipts, *, printing):
        received = [0, 0]
        members = order['sewing_products']
        plan_lines = [TubeOutsourcingLine.objects.get(order_id=m['id']) for m in members]
        for index, quantities in enumerate(receipts):
            products = []
            for member, plan_line, quantity in zip(members, plan_lines, quantities):
                products.append({'plan_id': member['id'], 'lines': [{'order_line_id': str(plan_line.pk),
                                 'zone_id': str(self.semi_zone.pk), 'received_quantity': quantity}]})
            order = self.write_group(order, 'receipt', receipt_date=self.date, warehouse_id=str(self.semi_zone.warehouse_id),
                                     products=products)
            received = [old + added for old, added in zip(received, quantities)]
            for member, line, dispatched, total in zip(members, plan_lines, sent, received):
                detail = self.get_data(BASE + member['id'] + '/')
                self.assertEqual(int(detail['plan_summary']['dispatched_quantity']), dispatched)
                self.assertEqual(int(detail['plan_summary']['received_quantity']), total)
                if printing:
                    self.assertEqual(int(detail['lines'][0]['receivable_quantity']), dispatched - total)
                stock = PublicStockMovement.objects.filter(product_line_id=member['product_line_id'],
                    bom_line_id=line.bom_line_id, source_type='TUBE_OUTSOURCING_RETURN', direction='IN')
                self.assertEqual(stock.aggregate(q=Sum('quantity'))['q'], total)
            self.assertEqual(SewingGroupRecord.objects.filter(order_id=order['id'], kind='RECEIPT').count(), index + 1)
        self.assertEqual(received, sent)

    def test_print_selected_piece_dispatched_together_and_received_by_color(self):
        components = [self.parts[0], self.second_piece]
        self.assertEqual(components[0].part_name, components[1].part_name)
        self.assertNotEqual(components[0].component_identity, components[1].component_identity)
        schedule = self.schedule_product.schedule
        schedule.record_status, schedule.voided_at, schedule.voided_by_employee = 'VOID', timezone.now(), self.employee
        schedule.void_reason = '验证未排产产品的丝印合单'
        schedule.save()
        order = self.create_group(PRINT, self.print_craft, components)
        self.assertFalse(TubeOutsourcingOrder.objects.filter(is_plan=True, schedule_product__isnull=False).exists())
        sent = [18, 27]
        order = self.issue(order, components, sent, printing=True)
        self.check_warehouse_dispatch(order, sent)
        self.receive_twice(order, sent, [[5, 9], [13, 18]], printing=True)
        for direction, expected in [('dispatch', [45]), ('receipt', [14, 31])]:
            rows = self.get_data('/api/v1/outsourcing-movements/', {
                'by_task': True, 'direction': direction, 'process': 'SCREEN_PRINTING',
            })
            self.assertCountEqual([Decimal(r['quantity']) for r in rows], expected)
            self.assertEqual(len({row['voucher_number'] for row in rows}), len(expected))
            self.assertEqual(len({row['order_number'] for row in rows}), 1)
            self.assertTrue(all(len(row['products']) == 2 for row in rows))
        tracked, = self.get_data('/api/v1/sewing-tracking/', {'by_task': True, 'task_number': self.task.task_number})
        self.assertEqual(len(tracked['products']), 2)
        self.assertEqual(Decimal(tracked['sent'][0]['quantity']), 45)

    def test_internal_sewing_uses_each_colors_own_print_returns(self):
        from apps.workshop_config.models import Craft, Workshop

        workshop = Workshop.objects.get(name='车缝车间')
        sewing = Craft.objects.create(name='合单本厂车缝', craft_type='INTERNAL', workshop=workshop, plan_category='SEWING')
        for product in self.colors:
            product.crafts.filter(craft=self.external_sewing).update(removed_at=timezone.now(), removed_by_employee=self.employee)
            product.crafts.create(craft=sewing, craft_type_snapshot='INTERNAL',
                                  craft_name_snapshot=sewing.name, plan_category='SEWING')
        pieces = [self.parts[0], self.second_piece]
        order = self.create_group(PRINT, self.print_craft, pieces)
        order = self.issue(order, pieces, [18, 27], printing=True)
        self.receive_twice(order, [18, 27], [[5, 9], [13, 18]], printing=True)
        result = self.get_data('/api/v1/material-issues/requirements/', {'production_task_id': str(self.task.pk),
            'workshop_id': str(workshop.pk), 'issue_scope': 'TASK_SEWING'})
        printed = [r for r in result['items'] if r['material_name'] == pieces[0].part_name]
        self.assertEqual(len(printed), 2)
        self.assertEqual(len({r['stock_item_id'] for r in printed}), 2)
        self.assertEqual({r['product_color_option']['id']: Decimal(r['max_issue_quantity']) for r in printed},
                         {str(self.product_line.pk): 18, str(self.second_line.pk): 27})
        self.assertTrue(all('direct_available_quantity' not in r for r in printed))

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_print_only_employee_can_see_both_colors_of_followed_task(self):
        self.scoped_actor()
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        self.task.followers.add(self.scope_employee)
        order = self.create_group(PRINT, self.print_craft, [self.parts[0], self.second_piece])
        listing = self.get_data('/api/v1/unified-outsourcing-orders/', {'search': self.task.task_number})
        members = [row['id'] for row in order['sewing_products']]
        self.assertEqual([p['id'] for p in listing[0]['sewing_products']], members)
        for member in members:
            detail = self.get_data(PRINT + member + '/')
            self.assertEqual([p['id'] for p in detail['sewing_products']], members)
            self.assertFalse(detail['permissions']['can_dispatch'])
        self.task.followers.remove(self.scope_employee)
        for member in members:
            self.assertEqual(self.client.get(PRINT + member + '/').status_code, 404)
        self.assertEqual(self.get_data('/api/v1/unified-outsourcing-orders/'), [])

    def test_direct_transfer_reserves_each_printed_color_for_its_own_sewing_product(self):
        pieces = [self.parts[0], self.second_piece]
        sewing = self.client.post(BASE, self.group_payload(), format='json')
        self.assertEqual(sewing.status_code, 201, sewing.data)
        printing = self.create_group(PRINT, self.print_craft, pieces)
        printing = self.issue(printing, pieces, [18, 27], printing=True)
        products = []
        for target, source, piece, qty in zip(sewing.data['data']['sewing_products'], printing['sewing_products'], pieces, [4, 7]):
            origin = TubeOutsourcingLine.objects.get(order_id=source['id'])
            products.append({'plan_id': target['id'], 'batches': [{'source_kind': 'PROCESSOR',
                'inputs': [{'component_identity': str(piece.component_identity), 'print_order_line_id': str(origin.pk),
                            'quantity': qty}]}]})
        before = PublicStockMovement.objects.count()
        self.write_group(sewing.data['data'], 'dispatch', actual_dispatch_date=self.date, products=products)
        self.assertEqual(PublicStockMovement.objects.count(), before)
        self.assertCountEqual(TubeOutsourcingInput.objects.filter(source_kind='PROCESSOR')
            .values_list('order__product_line_id', 'print_order_line__order__product_line_id', 'quantity'),
            [(p.product_line_id, p.product_line_id, q) for p, q in zip(self.colors, [4, 7])])
        for member, remaining in zip(printing['sewing_products'], [14, 20]):
            detail = self.get_data(BASE + member['id'] + '/')
            self.assertEqual(int(detail['lines'][0]['receivable_quantity']), remaining)
        listing = self.get_data('/api/v1/unified-outsourcing-orders/', {'search': self.task.task_number})
        summary = next(row for row in listing if row['craft']['id'] == str(self.print_craft.pk))
        self.assertEqual([[int(q['quantity']) for q in m['receivable_quantities']] for m in summary['sewing_products']],
                         [[14], [20]])
        progress = summary['plan_summary']
        self.assertEqual(progress['received_quantity'], '0')
        self.assertEqual(progress['quantity_totals'][0]['transferred_quantity'], '11')
        self.assertAlmostEqual(float(progress['receipt_progress']), 11 * 100 / int(progress['bom_quantity']))

    def check_warehouse_dispatch(self, order, sent):
        url = '/api/v1/semi-finished-receipts/'
        group = SewingGroupRecord.objects.get(kind='DISPATCH', order_id=order['id'])
        child = TubeOutsourcingOrder.objects.get(pk=group.product_records[1]['record_id'])
        movement = PublicStockMovement.objects.get(source_id=child.pk, direction='OUT')
        for search in (group.record_number, child.order_number, order['order_number']):
            result = self.get_data(url, {'direction': 'OUT', 'source': 'EXTERNAL', 'search': search, 'page_size': 1})
            self.assertEqual(result['total'], 1)
            row, = result['items']
            self.assertEqual(row['receipt_number'], group.record_number)
            self.assertEqual(row['outbound']['order_number'], order['order_number'])
            self.assertCountEqual([Decimal(line['quantity']) for line in row['outbound']['lines']], sent)
        detail = self.get_data(f'{url}{movement.pk}/', {'direction': 'OUT'})
        self.assertEqual(detail['outbound'], row['outbound'])
        self.assertEqual(self.get_data(url, {'direction': 'OUT', 'search': child.order_number,
                                             'source': 'INTERNAL'})['total'], 0)
        return row

    def test_powder_two_colors_keep_pipe_and_pricing_for_each_receipt(self):
        second_section = self.duplicate(self.metal_bom_line.section, bom=self.second_bom)
        second = self.duplicate(self.metal_bom_line, section=second_section, component_identity=uuid4(),
            raw_values={**self.metal_bom_line.raw_values, 'tube_coating_color': '白色', 'coating_unit_area_sqm': '0.1250'})
        components = [self.metal_bom_line, second]
        order = self.create_group(BASE, self.spray, components, area=True)
        lines = [TubeOutsourcingLine.objects.get(order_id=m['id']) for m in order['sewing_products']]
        self.assertEqual([line.price_unit for line in lines], ['PIECE', 'SQUARE_METER'])
        self.assertEqual(lines[1].unit_area_sqm, Decimal('0.1250'))
        sent = [30, 42]
        order = self.issue(order, components, sent, printing=False)
        outbound = self.check_warehouse_dispatch(order, sent)
        self.assertCountEqual([line['spray_color'] for line in outbound['outbound']['lines']], ['黑色', '白色'])
        self.receive_twice(order, sent, [[8, 17], [22, 25]], printing=False)
        response = self.client.get('/api/v1/powder-coating-movements/', {
            'by_task': True, 'direction': 'dispatch', 'task_number': self.task.task_number,
        })
        self.assertEqual(response.status_code, 200, response.data)
        self.assertCountEqual([Decimal(r['quantity']) for r in response.data['data']], sent)

    def assembly_context(self):
        from django.contrib.auth.models import Permission
        from apps.production_scheduling.models import ProductionScheduleProductCraft
        from apps.workshop_config.models import Craft, Workshop
        from apps.workshop_config.tests.factories import production_employee

        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="material_issues"))
        assembly, _ = Workshop.objects.get_or_create(name="装配车间", defaults={"status": "ACTIVE"})
        craft, _ = Craft.objects.get_or_create(plan_category="ASSEMBLY", defaults={
            "name": "装配合单", "craft_type": "INTERNAL", "workshop": assembly})
        specifications = ['成品宽 63 cm', '成品宽 70 cm']
        for plan, specification in zip(self.colors, specifications):
            plan.product_line.specification_snapshot = specification
            plan.product_line.save(update_fields=['specification_snapshot'])
            ProductionScheduleProductCraft.objects.get_or_create(schedule_product=plan, craft=craft,
                defaults={"craft_type_snapshot": "INTERNAL", "craft_name_snapshot": craft.name, "plan_category": "ASSEMBLY"})
        person = production_employee(workshop=assembly, position="领料员", name="装配测试")
        return dict(production_task_id=str(self.task.pk), workshop_id=str(assembly.pk)), person, specifications

    def test_assembly_draft_keeps_separate_sewing_counts_without_changing_manual_quantities(self):
        header, person, _ = self.assembly_context()
        header['issue_scope'] = 'TASK_ASSEMBLY'
        for part in (self.part, self.second_part):
            identity = build_semi_finished_identity(bom_line=part, completed_craft=self.external_sewing, unit=self.part_unit)
            credit_public_stock(identity=identity, zone=self.semi_zone, quantity=12, actor_employee=self.employee,
                                source_type='TEST_ASSEMBLY_OPENING', source_id=uuid4(), source_line_id=uuid4())
        api = '/api/v1/material-issues/'
        parts = [r for r in self.get_data(api + 'requirements/', header)['items'] if r.get('component_kind') == 'SEWN_PART']
        self.assertEqual(len(parts), 2)
        counts = [{'product_line_id': r['product_color_option']['id'], 'count': n} for r, n in zip(parts, (3, 6))]
        lines = [{'requirement_id': r['requirement_id'], 'requested_quantity': n} for r, n in zip(parts, (2, 5))]
        payload = {**header, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
                   'issue_at': timezone.now().isoformat(), 'lines': lines,
                   'assembly_set_counts': {'pipe': None, 'sewing': counts}}
        created = self.client.post(api, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        path = api + created.data['data']['id'] + '/'
        doc = self.get_data(path)
        self.assertEqual(doc['assembly_set_counts']['sewing'],
                         [dict(c, label=r['product_color_option']['label']) for c, r in zip(counts, parts)])
        self.assertEqual([Decimal(r['requested_quantity']) for r in doc['lines']], [2, 5])
        for invalid in ({'pipe': 1}, {'sewing': [counts[0], counts[0]]},
                        {'sewing': [dict(counts[0], count=0)]}, {'sewing': [{'count': 1}]},
                        {'sewing': [dict(counts[0], product_line_id=str(uuid4()))]}):
            response = self.client.patch(path, {'assembly_set_counts': invalid}, format='json', HTTP_IF_MATCH=created['ETag'])
            self.assertEqual(response.status_code, 400, response.data)
        counts[1]['count'] = 9
        edited = self.client.patch(path, {'assembly_set_counts': {'sewing': counts}}, format='json', HTTP_IF_MATCH=created['ETag'])
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual([s['count'] for s in self.get_data(path)['assembly_set_counts']['sewing']], [3, 9])
        removed = self.client.patch(path, {'lines': lines[1:]}, format='json', HTTP_IF_MATCH=edited['ETag'])
        self.assertEqual(removed.status_code, 200, removed.data)
        self.assertEqual([s['count'] for s in self.get_data(path)['assembly_set_counts']['sewing']], [9])
        self.assertEqual(Decimal(self.get_data(path)['lines'][0]['requested_quantity']), 5)

    def test_task_assembly_issues_shared_tubes_and_one_sewn_color_in_one_document(self):
        from apps.material_issues.models import MaterialIssue

        header, person, _ = self.assembly_context()
        header['issue_scope'] = 'TASK_ASSEMBLY'
        self.duplicate(self.metal_bom_line, section=self.duplicate(self.metal_bom_line.section, bom=self.second_bom),
                       component_identity=uuid4())
        tube = build_semi_finished_identity(bom_line=self.metal_bom_line, completed_craft=self.spray,
                                             unit=ProductionUnit.objects.get(unit_name='支'))
        demand = int(self.product_line.quantity * self.metal_bom_line.pieces_per_product)
        stock = demand + 30
        for identity, quantity in [(tube, stock), (build_semi_finished_identity(
                bom_line=self.part, completed_craft=self.external_sewing, unit=self.part_unit), 10)]:
            credit_public_stock(identity=identity, zone=self.semi_zone, quantity=quantity, actor_employee=self.employee,
                                source_type='TEST_ASSEMBLY_OPENING', source_id=uuid4(), source_line_id=uuid4())
        api = '/api/v1/material-issues/'

        def candidates():
            rows = self.get_data(api + 'requirements/', header)['items']
            return [r for r in rows if r['line_type'] == 'SEMI']

        rows = candidates()
        pipe, = [r for r in rows if not r.get('product_color_option')]
        self.assertEqual(pipe['color'], '黑色')
        self.assertNotIn('product_color_options', pipe)
        self.assertEqual(Decimal(pipe['quantity_per_set']), self.metal_bom_line.pieces_per_product)
        self.assertEqual(Decimal(pipe['required_quantity']), 2 * demand)
        self.assertEqual(Decimal(pipe['max_issue_quantity']), stock)
        parts = [r for r in rows if r['component_kind'] == 'SEWN_PART']
        self.assertCountEqual([r['product_color_option']['id'] for r in parts],
                              [str(self.product_line.pk), str(self.second_line.pk)])
        part = next(r for r in parts if r['product_color_option']['id'] == str(self.product_line.pk))
        self.assertEqual(part['product_color_options'], [dict(part['product_color_option'], quantity_per_set='1')])
        payload = {**header, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
                   'issue_at': timezone.now().isoformat(), 'lines': [
                       {'requirement_id': pipe['requirement_id'], 'requested_quantity': stock + 1},
                       {'requirement_id': part['requirement_id'], 'requested_quantity': 3}]}
        self.assertEqual(self.client.post(api, payload, format='json').status_code, 400)
        self.assertFalse(MaterialIssue.objects.filter(assembly_batch__kind='TASK_ASSEMBLY').exists())
        payload['lines'][0]['requested_quantity'] = 2
        payload['assembly_set_counts'] = {'pipe': 7, 'sewing': [{'product_line_id': str(self.product_line.pk), 'count': 4}]}
        created = self.client.post(api, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        doc = created.data['data']
        self.assertEqual(Decimal(doc['lines'][0]['required_quantity']), 2 * demand)
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=doc['id']).count(), 1)
        path = api + doc['id'] + '/'
        requested = demand + 3
        payload['lines'][0]['requested_quantity'] = requested
        edited = self.client.patch(path, {'lines': payload['lines']}, format='json', HTTP_IF_MATCH=created['ETag'])
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data['data']['assembly_set_counts']['pipe'], 7)
        self.assertEqual(edited.data['data']['assembly_set_counts']['sewing'][0]['count'], 4)
        pending = self.client.post(path + 'submit/', {}, format='json', HTTP_IF_MATCH=edited['ETag'])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=doc['id']).count(), 2)
        current, = [r for r in candidates() if r['requirement_id'] == pipe['requirement_id']]
        self.assertEqual(Decimal(current['pending_issue_quantity']), requested)
        self.assertEqual(Decimal(current['max_issue_quantity']), stock - requested)
        preview = self.client.post(path + 'preview-issue/', {}, format='json').data['data']
        self.assertTrue(preview['can_confirm'], preview)
        self.assertEqual(len(preview['lines']), 2)
        viewed = preview['lines'][0]
        self.assertEqual(Decimal(viewed['available_stock']), stock)
        self.assertEqual(Decimal(viewed['max_issue_quantity']), stock)
        self.assertEqual(Decimal(viewed['pending_issue_quantity']), 0)
        confirm_id = str(uuid4())
        for _ in range(2):
            issued = self.client.post(path + 'confirm-issue/', {'request_id': confirm_id}, format='json',
                                      HTTP_IF_MATCH=pending['ETag'])
            self.assertEqual(issued.status_code, 200, issued.data)
        self.assertEqual(Decimal(issued.data['data']['lines'][0]['issued_quantity']), requested)
        query = {'direction': 'OUT', 'source': 'INTERNAL', 'search': doc['issue_number']}
        history = self.get_data('/api/v1/semi-finished-receipts/', query)
        issued_row, = history['items']
        self.assertEqual(issued_row['outbound']['workshop'], '装配车间')
        self.assertEqual(issued_row['quantity'], '')
        self.assertCountEqual([(t['unit'], Decimal(t['quantity'])) for t in issued_row['quantity_totals']],
                              [('支', requested), ('个', 3)])
        tubes, = [line for line in issued_row['outbound']['lines'] if line['kind'] == 'PIPE']
        self.assertEqual(Decimal(tubes['quantity']), requested)
        self.assertEqual(len(tubes['movements']), 2)
        for movement in tubes['movements']:
            self.assertEqual(Decimal(movement['before_quantity']) - Decimal(movement['after_quantity']),
                             Decimal(movement['quantity']))
            match, = self.get_data('/api/v1/semi-finished-receipts/', {**query, 'search': movement['number']})['items']
            self.assertEqual(match['outbound'], issued_row['outbound'])
        balance = PublicStockBalance.objects.get(identity_key=tube['identity_key'])
        self.assertEqual(balance.quantity, stock - requested)
        returns = '/api/v1/material-returns/'
        choices = self.client.get(returns + 'candidates/', {'task_id': self.task.pk})
        tube_returns = [r for r in choices.data['data'] if r['unit'] == '支']
        self.assertEqual(len(tube_returns), 2)
        returned = self.client.post(returns, {'request_id': str(uuid4()), 'task_id': self.task.pk,
            'lines': [{'source_id': r['source_id'], 'quantity': '1'} for r in tube_returns]},
            format='json', HTTP_IF_MATCH=choices['ETag'])
        self.assertEqual(returned.status_code, 201, returned.data)
        balance.refresh_from_db()
        self.assertEqual(balance.quantity, stock - requested + 2)
        self.assertEqual(Decimal(self.get_data(path)['lines'][0]['net_issued_quantity']), requested - 2)

    def test_shared_powder_receipt_and_partial_assembly_debit_and_return(self):
        from apps.material_issues.models import MaterialIssue, MaterialIssueLine

        header, person, specifications = self.assembly_context()
        second = self.duplicate(self.metal_bom_line, section=self.duplicate(self.metal_bom_line.section, bom=self.second_bom),
                                component_identity=uuid4(), pieces_per_product=3)
        from apps.boms.material_flow_calculations import pipe_plan_for_line
        plan = pipe_plan_for_line(second)
        for field in ("raw_bar_length_m", "suggested_bar_count", "suggested_purchase_meters"):
            setattr(second, field, plan[field])
        second.save()
        components = [self.metal_bom_line, second]
        order = self.create_group(BASE, self.spray, components)
        saved_lines = [self.get_data(BASE + member['id'] + '/')['lines'][0] for member in order['sewing_products']]
        self.assertEqual([line['pieces_per_product'] for line in saved_lines],
                         [str(component.pieces_per_product) for component in components])
        plan_keys = [line['powder_stock_key'] for line in saved_lines]
        self.assertTrue(plan_keys[0])
        self.assertEqual(plan_keys[0], plan_keys[1])
        order = self.issue(order, components, [20, 30], printing=False)
        self.receive_twice(order, [20, 30], [[8, 12], [12, 18]], printing=False)
        for direction, expected in [('dispatch', [50]), ('receipt', [20, 30])]:
            response = self.client.get('/api/v1/powder-coating-movements/', {
                'by_task': True, 'direction': direction, 'task_number': self.task.task_number,
            })
            self.assertEqual(response.status_code, 200, response.data)
            rows = response.data['data']
            self.assertCountEqual([Decimal(r['quantity']) for r in rows], expected)
            self.assertEqual(len({row['voucher_number'] for row in rows}), len(expected))
            for row in rows:
                self.assertEqual(len(row['products']), 2)
                self.assertTrue(all(p['voucher'] for p in row['products']))
                self.assertEqual(sum(Decimal(p['quantity']) for p in row['products']), Decimal(row['quantity']))
        pool = PublicStockBalance.objects.get(identity_key=plan_keys[0], zone=self.semi_zone)
        self.assertEqual(pool.quantity, 50)
        api = '/api/v1/material-issues/'
        options = self.get_data(api + 'assembly-tube-options/', header)
        self.assertEqual(len(options), 2)
        labels = {row['schedule_product_id']: row['label'] for row in options}
        for plan, specification in zip(self.colors, specifications):
            self.assertIn(specification, labels[str(plan.pk)])
        sets = [2, 4]
        payload = {**header, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
            'issue_at': timezone.now().isoformat(), 'stock_keys': [plan_keys[0]],
            'products': [{'schedule_product_id': p['schedule_product_id'], 'revision': p['revision'], 'sets': n}
                         for p, n in zip(options, sets)]}
        # 两款分别有库存但合计超库存时，整批都不占用。
        count = MaterialIssue.objects.count()
        large = [{**p, 'sets': n} for p, n in zip(payload['products'], [20, 15])]
        failed = self.client.post(api + 'assembly-tubes/', {**payload, 'products': large}, format='json')
        self.assertEqual(failed.status_code, 400, failed.data)
        self.assertEqual(MaterialIssue.objects.count(), count)
        result = self.client.post(api + 'assembly-tubes/', payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        doc = result.data['data']
        self.assertEqual(self.client.post(api + 'assembly-tubes/', payload, format='json').data['data']['id'], doc['id'])
        self.assertEqual(MaterialIssue.objects.count(), count + 2)
        url = api + doc['id'] + '/'
        detail = self.client.get(url)
        actual = [int(component.pieces_per_product * n) for component, n in zip(components, sets)]
        self.assertEqual(Decimal(detail.data['data']['assembly_tubes'][0]['requested_quantity']), sum(actual))
        self.assertEqual((detail.data['data']['line_count'], detail.data['data']['reference_set_count']), (1, sum(sets)))
        req = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        params = dict(page=1, page_size=10)
        _, groups = board.items(req, 'issue', params)
        self.assertEqual(next(g for g in groups if g['id'] == str(self.task.pk))['document_count'], 1)
        total, docs = board.items(req, 'issue', dict(params, task_id=self.task.pk))
        self.assertEqual((total, docs[0]['id']), (1, doc['id']))
        pending, = board.detail(req, 'issue', 'issue', doc['id'])['lines']
        self.assertEqual((pending['unit'], int(pending['remaining'])), ('支', sum(actual)))
        self.assertIn('黑色', pending['name'])
        # 金工备料已有出库记录。装配整批确认后只应多出一张，不重复列出各款的凭证。
        today = timezone.localdate()
        initial_count, initial_history = board.activity(req, 'issue', today, today, 10, 0)
        pool.refresh_from_db()
        self.assertEqual(pool.quantity, 50)
        root = MaterialIssue.objects.get(pk=doc['id'])
        child = root.assembly_members.get()
        self.assertEqual(self.client.post(api + str(child.pk) + '/confirm-issue/', {'request_id': str(uuid4())},
            format='json', HTTP_IF_MATCH=detail['ETag']).status_code, 409)
        saved = {'request_id': str(uuid4())}
        self.assertEqual(self.client.post(url + 'confirm-issue/', saved, format='json', HTTP_IF_MATCH='"old"').status_code, 412)
        self.assertTrue(self.client.post(url + 'preview-issue/').data['data']['can_confirm'])
        for attempt in range(2):
            result = self.client.post(url + 'confirm-issue/', saved, format='json', HTTP_IF_MATCH=detail['ETag'])
            self.assertEqual(result.status_code, 200, result.data)
        pool.refresh_from_db()
        self.assertEqual(pool.quantity, 50 - sum(actual))
        count, history = board.activity(req, 'issue', today, today, 10, 0)
        self.assertEqual(count, initial_count + 1)
        self.assertCountEqual([row['id'] for row in history], [doc['id'], *(r['id'] for r in initial_history)])
        issued, = board.detail(req, 'issue', 'issue', doc['id'])['lines']
        self.assertEqual((int(issued['done']), int(issued['remaining'])), (sum(actual), 0))
        self.assertCountEqual(MaterialIssueLine.objects.filter(issue__in=[root, child]).values_list(
            'issue__product_line_id', 'issued_quantity'), [(p.product_line_id, q) for p, q in zip(self.colors, actual)])
        returns = '/api/v1/material-returns/'
        candidates = self.client.get(returns + 'candidates/', {'task_id': self.task.pk})
        self.assertEqual(candidates.status_code, 200, candidates.data)
        candidate = next(r for r in candidates.data['data'] if r['line_type'] == 'SEMI')
        ret = self.client.post(returns, {'request_id': str(uuid4()), 'task_id': self.task.pk,
            'lines': [{'source_id': candidate['source_id'], 'quantity': '1'}]}, format='json', HTTP_IF_MATCH=candidates['ETag'])
        self.assertEqual(ret.status_code, 201, ret.data)
        pool.refresh_from_db()
        self.assertEqual(pool.quantity, 51 - sum(actual))
        summary, = self.get_data(url)['assembly_tubes']
        self.assertEqual((summary['issued_quantity'], summary['returned_quantity']), (sum(actual), 1))

    def test_assembly_different_powder_colors_do_not_share_stock_or_returns(self):
        header, person, _ = self.assembly_context()
        second = self.duplicate(self.metal_bom_line, section=self.duplicate(self.metal_bom_line.section, bom=self.second_bom),
            component_identity=uuid4(), raw_values={**self.metal_bom_line.raw_values, 'tube_coating_color': '白色'})
        api = '/api/v1/material-issues/'
        options = self.get_data(api + 'assembly-tube-options/', header)
        tubes = [p['tubes'][0] for p in options]
        self.assertEqual([row['color'] for row in tubes], ['黑色', '白色'])
        self.assertEqual([Decimal(row['max_issue_quantity']) for row in tubes], [0, 0])
        self.assertEqual(tubes[0]['specification'], tubes[1]['specification'])
        keys = [row['stock_item_id'] for row in tubes]
        self.assertNotEqual(*keys)
        components = [self.metal_bom_line, second]
        order = self.issue(self.create_group(BASE, self.spray, components), components, [20, 10], printing=False)
        self.receive_twice(order, [20, 10], [[8, 4], [12, 6]], printing=False)

        def balances():
            return [PublicStockBalance.objects.get(identity_key=key, zone=self.semi_zone).quantity for key in keys]

        ordinary = dict(header, issue_scope='TASK_ASSEMBLY')
        rows = self.get_data(api + 'requirements/', ordinary)['items']
        pipes = {r['color']: r for r in rows if r['stock_item_id'] in keys}
        self.assertEqual({color: Decimal(row['max_issue_quantity']) for color, row in pipes.items()},
                         {'黑色': 20, '白色': 10})
        self.assertTrue(all('product_color_option' not in row for row in pipes.values()))
        excess = {**ordinary, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
                  'issue_at': timezone.now().isoformat(), 'lines': [
                      {'requirement_id': pipes['白色']['requirement_id'], 'requested_quantity': 12}]}
        self.assertEqual(self.client.post(api, excess, format='json').status_code, 400)
        self.assertEqual(balances(), [20, 10])

        payload = {**header, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
            'issue_at': timezone.now().isoformat(), 'stock_keys': keys,
            'products': [dict(schedule_product_id=p['schedule_product_id'], revision=p['revision'], sets=n)
                         for p, n in zip(options, [2, 6])]}
        # 白色需 12 支，不能拿黑色库存补足。
        failed = self.client.post(api + 'assembly-tubes/', payload, format='json')
        self.assertEqual(failed.status_code, 400, failed.data)
        self.assertIn('白色', str(failed.data))
        self.assertEqual(balances(), [20, 10])
        payload['products'][1]['sets'] = 3
        result = self.client.post(api + 'assembly-tubes/', payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        doc_id = result.data['data']['id']
        url = api + doc_id + '/'
        detail = self.client.get(url)
        self.assertEqual({r['color']: r['requested_quantity'] for r in detail.data['data']['assembly_tubes']},
                         {'黑色': 4, '白色': 6})
        req = SimpleNamespace(user=self.user, employee=self.employee, query_params={})
        lines = board.detail(req, 'issue', 'issue', doc_id)['lines']
        self.assertCountEqual([(r['name'].split('、')[-1], int(r['required'])) for r in lines], [('黑色', 4), ('白色', 6)])
        self.assertTrue(self.client.post(url + 'preview-issue/').data['data']['can_confirm'])
        confirmed = self.client.post(url + 'confirm-issue/', {'request_id': str(uuid4())}, format='json',
                                     HTTP_IF_MATCH=detail['ETag'])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(balances(), [16, 4])
        returns = '/api/v1/material-returns/'
        candidates = self.client.get(returns + 'candidates/', {'task_id': self.task.pk})
        white = next(r for r in candidates.data['data'] if r['line_type'] == 'SEMI' and r['color'] == '白色')
        returned = self.client.post(returns, {'request_id': str(uuid4()), 'task_id': self.task.pk,
            'lines': [{'source_id': white['source_id'], 'quantity': '1'}]}, format='json', HTTP_IF_MATCH=candidates['ETag'])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(balances(), [16, 5])
        self.assertEqual({r['color']: r['returned_quantity'] for r in self.get_data(url)['assembly_tubes']},
                         {'黑色': 0, '白色': 1})

        # 接着从普通装配领料申请两种实物，旧记录及退回的白管仍计入真实库存。
        normal = {**excess, 'client_request_id': str(uuid4()), 'lines': [
            {'requirement_id': pipes['黑色']['requirement_id'], 'requested_quantity': 2},
            {'requirement_id': pipes['白色']['requirement_id'], 'requested_quantity': 3}]}
        draft = self.client.post(api, normal, format='json')
        self.assertEqual(draft.status_code, 201, draft.data)
        path = api + draft.data['data']['id'] + '/'
        pending = self.client.post(path + 'submit/', {}, format='json', HTTP_IF_MATCH=draft['ETag'])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(balances(), [16, 5])
        result = self.client.post(path + 'confirm-issue/', {'request_id': str(uuid4())}, format='json',
                                  HTTP_IF_MATCH=pending['ETag'])
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual({r['color']: Decimal(r['issued_quantity']) for r in result.data['data']['lines']},
                         {'黑色': 2, '白色': 3})
        self.assertEqual(balances(), [14, 2])

    def test_assembly_different_lengths_and_uncoated_stock_cannot_substitute(self):
        from apps.material_issues.models import MaterialIssue

        header, person, _ = self.assembly_context()
        short = self.metal_bom_line
        long = self.duplicate(short, section=self.duplicate(short.section, bom=self.second_bom),
                              component_identity=uuid4(), cutting_length_mm=700)
        tube_unit = ProductionUnit.objects.get(unit_name='支')
        for pipe, craft in [(short, self.spray), (long, self.craft)]:
            identity = build_semi_finished_identity(bom_line=pipe, completed_craft=craft, unit=tube_unit)
            credit_public_stock(identity=identity, zone=self.semi_zone, quantity=30, actor_employee=self.employee,
                source_type='TEST_ASSEMBLY_OPENING', source_id=uuid4(), source_line_id=uuid4())
        api = '/api/v1/material-issues/'
        options = self.get_data(api + 'assembly-tube-options/', header)
        self.assertEqual([len(p['tubes']) for p in options], [1, 1])
        first, second = [p['tubes'][0] for p in options]
        self.assertEqual(first['color'], second['color'])
        self.assertNotEqual(first['stock_item_id'], second['stock_item_id'])
        self.assertIn('700 mm', second['specification'])
        self.assertEqual((Decimal(first['max_issue_quantity']), Decimal(second['max_issue_quantity'])), (30, 0))
        rows = self.get_data(api + 'requirements/', dict(header, issue_scope='TASK_ASSEMBLY'))['items']
        pipe_rows = [r for r in rows if r['line_type'] == 'SEMI' and not r.get('product_color_option')]
        self.assertEqual(len(pipe_rows), 4)
        self.assertEqual({r['processing_status'] for r in pipe_rows}, {'已喷塑', '未喷塑'})
        self.assertEqual({r['stock_item_id']: Decimal(r['max_issue_quantity']) for r in pipe_rows
                          if r['processing_status'] == '已喷塑'}, {first['stock_item_id']: 30, second['stock_item_id']: 0})
        payload = {**header, 'client_request_id': str(uuid4()), 'recipient_workshop_employee_id': str(person.pk),
            'issue_at': timezone.now().isoformat(), 'stock_keys': [first['stock_item_id']],
            'products': [dict(schedule_product_id=options[1]['schedule_product_id'], revision=options[1]['revision'], sets=2)]}
        count = MaterialIssue.objects.count()
        self.assertEqual(self.client.post(api + 'assembly-tubes/', payload, format='json').status_code, 400)
        payload['stock_keys'] = [second['stock_item_id']]
        long.raw_values = {**long.raw_values, 'tube_coating_color': '新喷塑色'}
        long.save(update_fields=['raw_values'])
        self.assertEqual(self.client.post(api + 'assembly-tubes/', payload, format='json').status_code, 409)
        self.assertEqual(MaterialIssue.objects.count(), count)
