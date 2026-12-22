from urllib.parse import unquote

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin

from .test_plan_orders_api import PlanApiFixture


SCOPES = dict(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
              SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True, **SCOPES)
class TubePdfDownloadTests(ScopedActorMixin, PlanApiFixture, APITestCase):
    def test_download_both_formats_with_the_existing_view_scope(self):
        order = self.plan('METAL')
        self.scoped_actor()
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [self.spray])
        url = f"/api/v1/tube-outsourcing-orders/{order['id']}/"
        detail_before = self.client.get(url).data['data']
        for kind, label in (('processing', '委外加工单'), ('spray', '管材喷塑计划')):
            with self.subTest(kind=kind):
                response = self.client.get(url + 'print-pdf/', {'kind': kind})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Content-Type'], 'application/pdf')
                self.assertIn(f"{order['order_number']}_{label}.pdf", unquote(response['Content-Disposition']))
                self.assertIn('no-store', response['Cache-Control'])
                self.assertTrue(b''.join(response.streaming_content).startswith(b'%PDF-'))
        self.assertEqual(self.client.get(url).data['data'], detail_before)
        self.assertEqual(self.client.get(url + 'print-pdf/', {'kind': 'invalid'}).status_code, 400)

    def test_warehouse_download_uses_its_own_existing_read_scope(self):
        order = self.plan('METAL')
        self.scoped_actor()
        self.grant('outsourcing.confirm_dispatch_outsourcingorder', 'MODULE')
        url = f"/api/v1/tube-outsourcing-orders/{order['id']}/print-pdf/"
        self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.get(url, {'warehouse_stage': 'all'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b''.join(response.streaming_content).startswith(b'%PDF-'))
