"""同一生产任务的两个颜色合单，按产品凭证追溯每次收发。"""
from decimal import Decimal
from uuid import uuid4

from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.inventory.models import PublicStockMovement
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
        self.receive_twice(order, sent, [[5, 9], [13, 18]], printing=True)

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
        self.receive_twice(order, sent, [[8, 17], [22, 25]], printing=False)

    def test_shared_powder_receipt_and_partial_assembly_debit_and_return(self):
        from django.contrib.auth.models import Permission
        from apps.inventory.models import PublicStockBalance
        from apps.material_issues.models import MaterialIssue, MaterialIssueLine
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
        pool = PublicStockBalance.objects.get(identity_key=plan_keys[0], zone=self.semi_zone)
        self.assertEqual(pool.quantity, 50)
        api = '/api/v1/material-issues/'
        header = dict(production_task_id=str(self.task.pk), workshop_id=str(assembly.pk))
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
