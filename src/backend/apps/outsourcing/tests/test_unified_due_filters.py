"""外发列表给手机用的几样：按交期排、只看没结束的、只看超期、超几天；不带参数时和原来一样。"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.unified_selectors import unified_order_candidates, workshop_crafts
from apps.workshop_config.models import Craft

from . import test_part_flow_plan_api as part_flow
from .test_part_flow_plan_api import BASE
from .test_pickup_flow import DISPATCH, SETTINGS, VIEW
from .test_sewing_group import SewingGroupFixture

URL = '/api/v1/unified-outsourcing-orders/'


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
    MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class UnifiedDueFilterTests(SewingGroupFixture, APITestCase):
    dispatch_part = part_flow.PartFlowPlanApiTests.dispatch_part

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.template = self.create_part_plan()
        TubeOutsourcingOrder.objects.filter(pk=self.template['id']).update(status='CANCELLED')

    def order(self, days, status='PROCESSING', **changes):
        """交期是今天加几天的一张车缝单。"""
        number = TubeOutsourcingOrder.objects.count()
        source, due = TubeOutsourcingOrder.objects.get(pk=self.template['id']), self.today + timedelta(days=days)
        line = self.duplicate(self.product_line, line_number=10 + number)
        order = self.duplicate(source, product_line=line, order_number=f'CF-2612-{number:04}', client_request_id=uuid4(),
                               planned_dispatch_date=due, expected_return_date=due, status=status, **changes)
        for row in source.lines.all():
            self.duplicate(row, order=order)
        return str(order.pk)

    def rows(self, **filters):
        response = self.client.get(URL, filters)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['meta']['total'], len(response.data['data']))
        return {row['id']: row for row in response.data['data']}

    def test_open_only_drops_finished_and_cancelled(self):
        waiting, working = self.order(1, 'PENDING_DISPATCH'), self.order(2)
        self.order(1, 'COMPLETED')
        self.order(1, 'CANCELLED')
        self.assertEqual(set(self.rows(open_only='true')), {waiting, working})

    def test_overdue_means_due_before_today_and_not_finished(self):
        late, not_sent = self.order(-1), self.order(-1, 'PENDING_DISPATCH')
        self.order(0)
        self.order(1)
        self.order(-1, 'COMPLETED')
        self.assertEqual(set(self.rows(overdue='true')), {late, not_sent})

    def test_ordering_by_due_date_puts_the_oldest_first(self):
        last, first, middle = self.order(6), self.order(-9), self.order(-1)
        self.assertEqual(list(self.rows(open_only='true', ordering='delivery_date')), [first, middle, last])

    def test_the_printing_list_takes_the_same_parameters(self):
        snapshot = {**TubeOutsourcingOrder.objects.get(pk=self.template['id']).source_snapshot,
                    'sewing_inputs': False, 'screen_print_pieces': True}
        first, last = (self.order(days, craft=self.print_craft, source_snapshot=snapshot) for days in (-9, 6))
        self.order(-1, 'COMPLETED', craft=self.print_craft, source_snapshot=snapshot)

        def listed(**params):
            return [row['id'] for row in self.client.get('/api/v1/cut-piece-printing-orders/', params).data['data']]
        self.assertEqual(listed(open_only='true', ordering='delivery_date'), [first, last])
        self.assertEqual(listed(overdue='true'), [first])

    def test_the_same_day_is_ordered_by_id_so_pages_do_not_repeat(self):
        ids = [self.order(1) for _ in range(5)]
        pages = [self.client.get(URL, {'open_only': 'true', 'ordering': 'delivery_date', 'page': page, 'page_size': 2})
                 .data['data'] for page in (1, 2, 3)]
        self.assertEqual([row['id'] for page in pages for row in page], sorted(ids))

    def test_without_the_new_parameters_nothing_changes(self):
        ids = [self.order(3), self.order(-3, 'COMPLETED'), self.order(-5)]
        self.assertEqual(list(self.rows()), [*reversed(ids), self.template['id']])  # 还是最近改过的在前，结束的也在
        self.assertEqual(self.client.get(URL, {'ordering': 'updated_at'}).status_code, 400)

    def test_rows_say_how_many_days_overdue(self):
        late, today, done = self.order(-3), self.order(0), self.order(-3, 'COMPLETED')
        rows = self.rows()
        self.assertEqual([rows[pk]['overdue_days'] for pk in (late, today, done)], [3, 0, 0])
        for pk, days in ((late, 3), (today, 0), (done, 0)):
            self.assertEqual(self.client.get(f'{BASE}{pk}/').data['data']['overdue_days'], days)

    def test_rows_carry_the_craft_code(self):
        self.assertEqual(self.rows()[self.template['id']]['craft'], {
            'id': str(self.external_sewing.pk), 'name': self.external_sewing.name, 'outsourcing_code': 'SEWING'})

    sewing_assignment = part_flow.PartFlowPlanApiTests.sewing_assignment

    def heading(self, pk):
        """手机上单子那一页的头：产品名、颜色、各行的加工厂。"""
        data = self.client.get(f'{BASE}{pk}/').data['data']
        return data['product_name'], data['color'], list(dict.fromkeys(line['factory_name'] for line in data['lines']))

    def shown(self, pk):
        row = self.rows()[pk]
        return row['current_product']['product_name'], row['current_product']['color_name'], row['line_factory_names']

    def test_rows_carry_the_names_the_detail_shows(self):
        """排产以后产品改了名、补了色名：行上另带一份现在的，和点进去看到的一样；电脑端用的那份不动。"""
        self.schedule_product.product_snapshot = {'product_name': '旧名椅', 'color_name': ''}
        self.schedule_product.save(update_fields=['product_snapshot'])
        type(self.product_line).objects.filter(pk=self.product_line.pk).update(product_name_snapshot='露营椅', color_name_snapshot='墨绿')
        self.product_line.refresh_from_db()
        created = self.sewing_assignment(external=True)  # 一个部位外发，一个本厂做
        self.assertEqual(created.status_code, 201, created.data)
        order = TubeOutsourcingOrder.objects.get(pk=created.data['data']['id'])
        order.source_snapshot['planned_materials'] = [{'factory_id': str(uuid4()), 'factory_name': '只收辅料的厂'}]
        order.save(update_fields=['source_snapshot'])
        pk = str(order.pk)
        self.assertEqual(self.shown(pk), ('露营椅', '墨绿', [self.factory.name]))
        self.assertEqual(self.shown(pk), self.heading(pk))
        row = self.rows()[pk]
        self.assertEqual((row['product']['product_name'], row['product']['color_name']), ('旧名椅', ''))
        self.assertEqual(row['factory_names'], sorted(['本厂', '只收辅料的厂', self.factory.name]))

    def test_a_merged_row_carries_every_colour_and_factory(self):
        root = self.order(1)
        member = self.order(1, sewing_group_id=root)
        for pk, color, factory in ((root, '墨绿', '顺发车缝'), (member, '卡其', '永兴车缝')):
            order = TubeOutsourcingOrder.objects.get(pk=pk)
            type(self.product_line).objects.filter(pk=order.product_line_id).update(product_name_snapshot='露营椅', color_name_snapshot=color)
            for line in order.lines.all():
                line.snapshot['factory_name'] = factory
                line.save(update_fields=['snapshot'])
        row = self.rows()[root]
        self.assertEqual(row['line_factory_names'], ['顺发车缝', '永兴车缝'])
        self.assertEqual([(item['product_name'], item['color_name']) for item in row['sewing_products']], [('露营椅', '墨绿'), ('露营椅', '卡其')])
        for item in row['sewing_products']:
            self.assertEqual((item['product_name'], item['color_name']), self.heading(item['id'])[:2])

    def test_a_merged_order_goes_by_the_row_shown_and_is_open_while_any_colour_is(self):
        late = self.order(-2, 'COMPLETED')
        self.order(4, sewing_group_id=late)
        later = self.order(4)
        self.order(-2, sewing_group_id=later)
        done = self.order(-2, 'COMPLETED')
        self.order(-2, 'COMPLETED', sewing_group_id=done)
        self.assertEqual(set(self.rows(open_only='true')), {late, later})
        rows = self.rows(overdue='true')
        self.assertEqual({pk: (str(row['delivery_date']), row['overdue_days']) for pk, row in rows.items()},
                         {late: (str(self.today - timedelta(days=2)), 2)})
        self.assertEqual([self.rows()[pk]['overdue_days'] for pk in (later, done)], [0, 0])

    def in_house(self, *ids):
        """这几张改成全部在本厂做。"""
        for order in TubeOutsourcingOrder.objects.filter(pk__in=ids):
            order.source_snapshot['sewing_part_assignments'] = {'internal': [], 'has_external': False, 'internal_factory_id': None}
            order.save(update_fields=['source_snapshot'])

    def test_a_sewing_order_done_in_house_is_not_waited_for(self):
        """全在本厂做的车缝单没有货要回，状态却一直是“待外发”：不算没结束，也不算超期。"""
        inside, outside = self.order(-3, 'PENDING_DISPATCH'), self.order(-3, 'PENDING_DISPATCH')
        self.in_house(inside)
        self.assertEqual(set(self.rows(open_only='true')), {outside})
        self.assertEqual(set(self.rows(overdue='true')), {outside})
        self.assertEqual([self.rows()[pk]['overdue_days'] for pk in (inside, outside)], [0, 3])  # 不筛的时候还列着
        self.assertEqual(self.client.get(f'{BASE}{inside}/').data['data']['overdue_days'], 0)

    def test_a_merged_order_is_waited_for_while_an_outside_colour_is_due(self):
        """在本厂做的那几款不算：没有一款还在等外厂回货，整张就不算没结束。"""
        def merged(inside_status, *others):
            root = self.order(-2, inside_status)
            for status, inside in others:
                member = self.order(-2, status, sewing_group_id=root)
                if inside:
                    self.in_house(member)
            self.in_house(root)
            return root
        all_inside = merged('PENDING_DISPATCH', ('PENDING_DISPATCH', True))
        waiting = merged('PENDING_DISPATCH', ('PENDING_DISPATCH', False), ('COMPLETED', False))
        all_back = merged('PENDING_DISPATCH', ('COMPLETED', False), ('COMPLETED', False))
        for filters in ({'open_only': 'true'}, {'overdue': 'true'}):
            self.assertEqual(set(self.rows(**filters)), {waiting})
        rows = self.rows()
        self.assertEqual([rows[pk]['overdue_days'] for pk in (all_inside, waiting, all_back)], [0, 2, 0])

    def test_internal_keys_narrow_by_date_and_craft(self):
        early, middle, late = self.order(-1), self.order(0), self.order(5)
        TubeOutsourcingOrder.objects.filter(pk=early).update(craft=self.print_craft)
        request = SimpleNamespace(user=self.user, employee=self.employee, query_params={}, META={}, headers={}, method='GET')

        def found(**filters):
            return {str(row['id']) for row in unified_order_candidates(request, {'open_only': True, **filters})}
        self.assertEqual(found(due_from=self.today), {middle, late})
        self.assertEqual(found(due_to=self.today), {early, middle})
        self.assertEqual(found(due_from=self.today, due_to=self.today), {middle})
        self.assertEqual(found(outsourcing_codes=['SCREEN_PRINTING']), {early})
        self.assertEqual(found(outsourcing_codes=['SCREEN_PRINTING', 'SEWING']), {early, middle, late})
        # 只在代码里传：从网址上传进来不起作用
        self.assertEqual(set(self.rows(open_only='true', due_to=str(self.today))), {early, middle, late})

    def test_dispatch_records_do_not_query_once_per_batch(self):
        plan = self.template
        TubeOutsourcingOrder.objects.filter(pk=plan['id']).update(status='PENDING_DISPATCH')

        def queries():
            self.client.get(f"{BASE}{plan['id']}/")
            with CaptureQueriesContext(connection) as captured:
                response = self.client.get(f"{BASE}{plan['id']}/")
            return len(response.data['data']['dispatch_records']), len(captured)
        plan, _ = self.dispatch_part(plan, 2)
        one = queries()
        for _ in range(2):
            plan, _ = self.dispatch_part(plan, 2)
        three = queries()
        self.assertEqual((one[0], three[0]), (1, 3))
        self.assertEqual(three[1], one[1])


@override_settings(**SETTINGS)
class WorkshopCraftsTests(SewingGroupFixture, APITestCase):
    def options(self, **params):
        return [row['id'] for row in self.client.get(URL + 'options/', params).data['data']['crafts']]

    def names(self, **only):
        return [str(pk) for pk in Craft.objects.filter(craft_type='EXTERNAL', status='ACTIVE', outsourcing_code__isnull=False, **only)
                .order_by('name', 'id').values_list('pk', flat=True)]

    def check(self, scope, expected):
        self.scoped_actor()
        self.grant(VIEW, scope)
        self.grant(CUT_PIECE_PRINTING, scope)
        request = SimpleNamespace(user=get_user_model().objects.get(pk=self.scope_user.pk), employee=self.scope_employee,
                                  query_params={}, META={}, headers={}, method='GET')
        self.assertEqual(self.options(), expected)
        self.assertEqual([str(craft.pk) for craft in workshop_crafts(request)], expected)

    def test_options_still_lists_the_same_crafts(self):
        """搬出来以后，外协看到的工艺和原来一样。"""
        self.assertGreater(len(self.names()), 1)
        self.check('MODULE', self.names())

    def test_the_merchandiser_still_sees_printing_only(self):
        self.check('FOLLOWED', self.names(outsourcing_code='SCREEN_PRINTING'))

    def test_the_warehouse_still_goes_by_its_own_rights(self):
        self.scoped_actor()
        self.grant(DISPATCH)
        self.assertEqual(self.options(warehouse_stage='all'), self.names())
