from datetime import timedelta
from io import StringIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.organizations.models import Employee, RoleProfile
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.production_scheduling.models import ProductionScheduleProduct
from .test_part_flow_plan_api import BASE, PartFlowPlanFixture


PRINT = '/api/v1/cut-piece-printing-orders/'


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class CutPiecePrintingAccessTests(PartFlowPlanFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.schedule_product.crafts.filter(craft=self.print_craft).update(removed_at=timezone.now(), removed_by_employee=self.employee)
        self.scoped_actor()
        self.source = {'schedule_product_id': str(self.schedule_product.pk), 'craft_id': str(self.print_craft.pk)}
        self.task = self.schedule_product.schedule.production_task

    def test_only_dedicated_permission_opens_entry_and_only_owned_task_is_readable(self):
        self.task.followers.add(self.scope_employee)
        self.grant('outsourcing.add_outsourcingorder')
        self.assertEqual(self.client.get(PRINT + 'options/').status_code, 403)
        self.assertEqual(self.client.get(PRINT + 'options/', {'for_creation': 'true'}).status_code, 403)
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        response = self.client.get(PRINT + 'options/', {'category': 'screen_printing'})
        self.assertEqual(response.status_code, 200, response.data)
        options = response.data['data']
        self.assertEqual([row['id'] for row in options['tasks']], [str(self.task.pk)])
        self.assertEqual(options['tasks'][0]['products'][0]['craft_ids'], [str(self.print_craft.pk)])
        self.assertEqual({row['outsourcing_code'] for row in options['crafts']}, {'SCREEN_PRINTING'})
        bad_craft = {**self.source, 'craft_id': str(self.external_sewing.pk)}
        self.assertEqual(self.client.get(PRINT + 'source-context/', bad_craft).status_code, 400)
        self.assertEqual(self.client.get(PRINT + 'source-context/', {**self.source, 'source_kind': 'SEWING'}).status_code, 400)
        self.task.followers.remove(self.scope_employee)
        self.assertEqual(self.client.get(PRINT + 'options/').data['data']['tasks'], [])
        self.assertEqual(self.client.get(PRINT + 'options/', {'for_creation': 'true'}).data['data']['tasks'], [])
        self.assertEqual(self.client.get(PRINT + 'source-context/', self.source).status_code, 404)

    def test_the_whole_module_does_not_need_him_to_follow_the_task(self):
        """厂长、外协不跟单：范围是整个模块的，别人跟的单也能开、能看。"""
        self.schedule_product.crafts.filter(craft=self.print_craft).update(removed_at=None, removed_by_employee=None)
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        listed = lambda path, **params: [row.get('id') or row['task_id'] for row in self.client.get(PRINT + path, params).data['data']['tasks']]  # noqa: E731
        self.assertEqual((listed('options/', for_creation='true'), listed('unordered/')), ([], []))
        self.grant(CUT_PIECE_PRINTING, 'MODULE')
        self.assertEqual((listed('options/', for_creation='true'), listed('unordered/')), ([str(self.task.pk)], [str(self.task.pk)]))
        self.assertEqual(self.client.get(PRINT + 'source-context/', self.source).status_code, 200)

    def test_the_command_gives_it_to_the_two_jobs_only(self):
        roles = {}
        for code, name in (('FACTORY_MANAGER', '厂长'), ('OUTSOURCING', '外协'), ('PURCHASING', '采购')):
            roles[code] = RoleProfile.objects.filter(role_code=code).first() or RoleProfile.objects.create(
                auth_group=Group.objects.create(name=f'print-{code}'), role_code=code, display_name=name)
        boss = Employee.objects.create(user=get_user_model().objects.create_superuser('print-boss'), employee_code='PRINT-BOSS', display_name='管理员')
        held = lambda: {(row.role.role_code, row.scope) for row in RoleActionGrant.objects.filter(  # noqa: E731
            role__in=roles.values(), permission__codename='manage_cutpieceprinting').select_related('role')}
        run = lambda *more: call_command('grant_printing_roles', '--database-name', connection.settings_dict['NAME'], *more, stdout=StringIO())  # noqa: E731
        run()
        self.assertEqual(held(), set())  # 默认只看
        with self.assertRaises(CommandError):
            call_command('grant_printing_roles', '--database-name', 'other', '--apply', '--actor', boss.employee_code, stdout=StringIO())
        with self.assertRaises(CommandError):
            run('--apply', '--actor', self.scope_employee.employee_code)  # 不是管理员
        for _ in range(2):  # 再跑一次不重复加
            run('--apply', '--actor', boss.employee_code)
            self.assertEqual(held(), {('FACTORY_MANAGER', 'MODULE'), ('OUTSOURCING', 'MODULE')})

    def test_scheduled_printing_without_an_order_is_listed_to_who_may_open_it(self):
        def listed():
            return self.client.get(PRINT + 'unordered/')

        def badge():
            return self.client.get('/api/v1/menu-todos/').data['data']['outsourcing']

        today = timezone.localdate()
        ProductionScheduleProduct.objects.filter(pk=self.schedule_product.pk).update(sewing_return_date=today - timedelta(days=2))
        self.assertEqual(listed().status_code, 403)
        self.assertEqual(badge(), {})
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        self.task.followers.add(self.scope_employee)
        self.assertEqual(listed().data['data']['tasks'], [])  # 排产没写丝印
        self.schedule_product.crafts.filter(craft=self.print_craft).update(removed_at=None, removed_by_employee=None)
        data = listed().data['data']
        self.assertEqual((data['late'], data['as_of'], [row['task_number'] for row in data['tasks']]), (1, str(today), [self.task.task_number]))
        self.assertEqual(badge(), {'SCREEN_PRINTING': 1})
        # 列出来的都能在新建页选到
        options = self.client.get(PRINT + 'options/', {'category': 'screen_printing', 'for_creation': 'true'}).data['data']
        self.assertEqual([row['id'] for row in options['tasks']], [str(data['tasks'][0]['task_id'])])
        ProductionScheduleProduct.objects.filter(pk=self.schedule_product.pk).update(sewing_return_date=today)
        self.assertEqual(badge(), {'SCREEN_PRINTING': 0})  # 还没过车缝回货日，列着但不催
        self.assertEqual(len(listed().data['data']['tasks']), 1)
        context = self.client.get(PRINT + 'source-context/', self.source).data['data']
        payload = {**self.source, 'client_request_id': str(uuid4()), 'is_plan': True, 'source_kind': 'CUTTING',
                   'source_revision': context['source_revision'], 'planned_dispatch_date': str(today), 'expected_return_date': str(today),
                   'lines': [{'component_identity': context['rows'][0]['component_identity'], 'quantity': context['rows'][0]['order_required'],
                              'unit_price': '1.00', 'factory_id': str(self.factory.pk)}]}
        self.assertEqual(self.client.post(PRINT, payload, format='json').status_code, 201)
        self.assertEqual(listed().data['data']['tasks'], [])
        TubeOutsourcingOrder.objects.update(status='CANCELLED')
        self.assertEqual(len(listed().data['data']['tasks']), 1)
        self.task.followers.remove(self.scope_employee)
        self.assertEqual(listed().data['data']['tasks'], [])  # 不是他跟的单

    def test_create_list_detail_retry_and_warehouse_are_independently_authorized(self):
        tracker = '/api/v1/sewing-tracking/'
        self.assertEqual(self.client.get(tracker).status_code, 403)
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        self.task.followers.add(self.scope_employee)
        resp = self.client.get(PRINT + 'source-context/', self.source)
        self.assertEqual(resp.status_code, 200, resp.data)
        context = resp.data['data']
        self.assertTrue(context['screen_print_pieces'])
        self.assertEqual(context['material_rows'], [])
        row = context['rows'][0]
        payload = {**self.source, 'client_request_id': str(uuid4()), 'is_plan': True, 'source_kind': 'CUTTING',
                   'source_revision': context['source_revision'], 'planned_dispatch_date': str(timezone.localdate()),
                   'expected_return_date': str(timezone.localdate()), 'lines': [{'component_identity': row['component_identity'],
                       'quantity': row['order_required'], 'unit_price': '1.00', 'factory_id': str(self.factory.pk)}]}
        response = self.client.post(PRINT, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        detail = response.data['data']
        pk = detail['id']
        self.assertFalse(detail['permissions']['can_dispatch'])
        self.assertFalse(detail['permissions']['can_receive'])
        self.assertEqual(self.client.get(PRINT + pk + '/').status_code, 200)
        self.assertEqual(self.client.get(PRINT + 'by-request/' + payload['client_request_id'] + '/').status_code, 200)
        self.assertEqual(self.client.get(PRINT).data['meta']['total'], 1)
        tracked = self.client.get(tracker, {'task_number': self.task.task_number})
        self.assertEqual(tracked.status_code, 200, tracked.data)
        self.assertEqual([row['process'] for row in tracked.data['data']], ['SCREEN_PRINTING'])
        unified = '/api/v1/unified-outsourcing-orders/'
        options = self.client.get(unified + 'options/')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual({item['outsourcing_code'] for item in options.data['data']['crafts']}, {'SCREEN_PRINTING'})
        self.assertEqual(self.client.get(unified, {'warehouse_stage': 'all'}).status_code, 403)
        for scope in (None, 'FOLLOWED', 'MODULE'):
            if scope:
                self.grant('outsourcing.view_outsourcingorder', scope)
            listing = self.client.get(unified, {'search': self.task.task_number})
            self.assertEqual(listing.status_code, 200, listing.data)
            self.assertEqual([(r['id'], r['detail_access']) for r in listing.data['data']], [(pk, 'CUT_PIECE_PRINTING')])
        self.assertEqual(self.client.post(BASE + pk + '/plan-dispatch/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(BASE + pk + '/plan-receipt/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(BASE, payload, format='json').status_code, 403)
        self.task.followers.remove(self.scope_employee)
        self.assertEqual(self.client.get(unified).data['meta']['total'], 0)
        self.assertEqual(self.client.get(tracker).data['meta']['total'], 0)
        for path in (pk + '/', 'by-request/' + payload['client_request_id'] + '/'):
            self.assertEqual(self.client.get(PRINT + path).status_code, 404)
        self.assertEqual(self.client.post(PRINT, payload, format='json').status_code, 404)
        self.assertEqual(self.client.get(PRINT, {'warehouse_stage': 'all'}).data['meta']['total'], 0)

    def test_followed_bom_can_be_planned_before_scheduling(self):
        self.grant(CUT_PIECE_PRINTING, 'FOLLOWED')
        self.task.followers.add(self.scope_employee)
        schedule = self.schedule_product.schedule
        schedule.record_status = 'VOID'
        schedule.voided_at = timezone.now()
        schedule.voided_by_employee = self.employee
        schedule.void_reason = '测试未排产产品'
        schedule.save(update_fields=['record_status', 'voided_at', 'voided_by_employee', 'void_reason'])
        self.bom.product_color_name_snapshot = '潘通色号7716C湖蓝'
        self.bom.save(update_fields=['product_color_name_snapshot'])
        schedules = ProductionScheduleProduct.objects.count()
        product = self.client.get(PRINT + 'options/').data['data']['tasks'][0]['products'][0]
        self.assertEqual(product['id'], str(self.schedule_product.product_line_id))
        self.assertEqual(product['line_number'], self.product_line.line_number)
        self.assertEqual(product['product_color_display'], '湖蓝（7716C）')
        self.assertIsNone(product['schedule_product_id'])
        creation = self.client.get(PRINT + 'options/', {'for_creation': 'true'}).data['data']['tasks']
        self.assertEqual([p['id'] for t in creation for p in t['products']], [product['id']])
        source = {'product_line_id': product['id'], 'craft_id': str(self.print_craft.pk)}
        self.assertEqual(self.client.get(PRINT + 'source-context/', {**source, 'schedule_product_id': str(uuid4())}).status_code, 404)
        result = self.client.get(PRINT + 'source-context/', source)
        self.assertEqual(result.status_code, 200, result.data)
        context = result.data['data']
        self.assertTrue(context['ready'])
        row = next(i for i in context['rows'] if i['bom_line_id'] == str(self.parts[0].pk))
        self.assertEqual(row['order_required'], '200')
        payload = {**source, 'client_request_id': str(uuid4()), 'is_plan': True, 'source_kind': 'CUTTING',
                   'source_revision': context['source_revision'], 'planned_dispatch_date': str(timezone.localdate()),
                   'expected_return_date': str(timezone.localdate()), 'lines': [{'component_identity': row['component_identity'],
                       'quantity': row['order_required'], 'unit_price': '1.00', 'factory_id': str(self.factory.pk)}]}
        response = self.client.post(PRINT, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        detail = response.data['data']
        self.assertIsNone(detail['schedule_product_id'])
        self.assertEqual(detail['product_line_id'], product['id'])
        self.assertEqual(self.client.get(PRINT + 'options/', {'for_creation': 'true'}).data['data']['tasks'], [])
        self.assertEqual(self.client.get(PRINT + 'options/').data['data']['tasks'][0]['products'][0]['id'], product['id'])
        self.assertEqual(self.client.get(PRINT + detail['id'] + '/').status_code, 200)
        self.assertEqual(self.client.post(PRINT, payload, format='json').data['data']['id'], detail['id'])
        self.assertEqual(ProductionScheduleProduct.objects.count(), schedules)
        self.assertEqual(self.client.get(PRINT).data['meta']['total'], 1)
        self.task.followers.remove(self.scope_employee)
        self.assertEqual(self.client.get(PRINT + 'source-context/', source).status_code, 404)
        self.assertEqual(self.client.get(PRINT + detail['id'] + '/').status_code, 404)
