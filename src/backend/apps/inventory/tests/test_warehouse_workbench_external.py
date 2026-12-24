from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.test import APITestCase

from apps.inventory import warehouse_workbench_external as board
from apps.inventory.part_flow_receipts import component_stock_craft
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.tests import test_part_flow_plan_api as plans
from apps.outsourcing.warehouse_access import DISPATCH_PERMISSION, RETURN_PERMISSION


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, PUBLIC_STOCK_ISSUES_ENABLED=True,
                   MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class WarehouseExternalTests(plans.PartFlowPlanFixture, APITestCase):
    part_context = plans.PartFlowPlanApiTests.part_context
    create_part_plan = plans.PartFlowPlanApiTests.create_part_plan
    dispatch_part = plans.PartFlowPlanApiTests.dispatch_part
    receive_part = plans.PartFlowPlanApiTests.receive_part

    def request(self, scoped=False):
        return SimpleNamespace(user=self.scope_user if scoped else self.user,
                               employee=self.scope_employee if scoped else self.employee, query_params={})

    def waiting_rows(self):
        """委外管理“只看要办的”列出的单，要和菜单角标一样多。"""
        rows = self.client.get('/api/v1/unified-outsourcing-orders/', {'warehouse_stage': 'all', 'waiting': '1'}).data['data']
        self.assertEqual(self.client.get('/api/v1/menu-todos/').data['data']['counts']['warehouse-outsourcing'], len(rows))
        return [str(row['id']) for row in rows]

    def test_waiting_filter_is_only_for_the_warehouse_list(self):
        self.assertEqual(self.client.get('/api/v1/unified-outsourcing-orders/', {'waiting': '1'}).status_code, 400)

    def test_one_document_two_partial_queues_and_actual_receipts(self):
        req = self.request()
        today = timezone.localdate()
        order = self.create_part_plan('PUBLIC_PIECE')
        self.assertEqual(board.overview(req, 'dispatch', today)['count'], 1)
        self.assertEqual(board.overview(req, 'returns', today)['count'], 0)
        identity = build_semi_finished_identity(bom_line=self.parts[0], completed_craft=component_stock_craft('CUTTING'),unit=self.piece_unit)
        credit_public_stock(identity=identity, zone=self.semi_zone, quantity=30, source_type='TEST_WAREHOUSE_BENCH',
                            source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee)
        order, _ = self.dispatch_part(order,20,'PUBLIC_PIECE')
        order, _ = self.dispatch_part(order, 4, 'CUTTING')
        self.receive_part(order,3)
        TubeOutsourcingOrder.objects.filter(pk=order['id']).update(expected_return_date=today-timedelta(days=1))
        self.assertEqual(board.overview(req,'returns',today)['breakdown']['overdue'],1)
        for key,want_done,unit in [('dispatch','20','片'),('returns','3','个')]:
            total,rows=board.items(req,key,{'page':1,'page_size':1})
            self.assertEqual((total,rows[0]['id']),(1,order['id']))
            detail=board.detail(req,key,'tube',order['id'])
            self.assertIn((want_done,unit),[(v['done'],v['unit']) for v in detail['lines']])
            if key == 'dispatch':
                material = next(line for line in detail['lines'] if line['done'] == '20')
                self.assertEqual((material['required'], material['remaining']), ('196', '176'))
                self.assertIn('另有直发 4 片', material['name'])
            self.assertEqual(len(detail['movements']),2)
            self.assertEqual(detail['related']['id'],order['id'])
            self.assertEqual(board.activity(req,key,today,today,0,0),(1,[]))
            self.assertEqual(len(board.activity(req,key,today,today,1,0)[1]),1)
        TubeOutsourcingOrder.objects.get(pk=order['id']).plan_receipts.update(voided_at=timezone.now())
        self.assertEqual(board.activity(req,'returns',today,today,2,0),(0,[]))

    def test_workshop_direct_shipment_is_not_warehouse_dispatch(self):
        today=timezone.localdate()
        request=self.request()
        order=self.create_part_plan('CUTTING')
        self.assertEqual(board.overview(request,'dispatch',today)['count'],0)
        self.assertEqual(self.waiting_rows(), [])
        self.dispatch_part(order,4)
        self.assertEqual(self.waiting_rows(), [order['id']])
        self.assertEqual(board.activity(request,'dispatch',today,today,10,0),(0,[]))
        self.assertEqual(board.overview(request,'returns',today)['count'],1)

    @override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True)
    def test_action_permission_and_actual_order_scope(self):
        order=self.create_part_plan('PUBLIC_PIECE')
        self.scoped_actor()
        self.grant(DISPATCH_PERMISSION,'CRAFT',[self.print_craft])
        req=self.request(scoped=True)
        self.assertEqual(board.overview(req,'dispatch',timezone.localdate())['count'],0)
        self.assertIsNone(board.overview(req,'returns',timezone.localdate())['count'])
        with self.assertRaises(NotFound):
            board.detail(req,'dispatch','tube',order['id'])
        with self.assertRaises(PermissionDenied):
            board.items(req,'returns',{'page':1,'page_size':20})
        self.grant(RETURN_PERMISSION,'CRAFT',[self.external_sewing])
        self.assertEqual(board.overview(self.request(scoped=True),'dispatch',timezone.localdate())['count'],0)
