from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.outsourcing.quality_models import OutsourcingQualityReceipt
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture


BASE = '/api/v1/finance/outsource-payables/'


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
                   ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                   SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class OutsourcePayableApiTests(ScopedActorMixin, PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        order = self.plan()
        self.write_plan(order, 'receipt', self.receipt_payload(order, '10'))
        receipt = OutsourcingQualityReceipt.objects.get(order_id=order['id'])
        detail = f'/api/v1/outsourcing-quality-receipts/{receipt.pk}/'
        response = self.client.post(detail + 'confirm/', {'lines': [
            {'id': str(receipt.lines.get().pk), 'accepted_quantity': 10, 'defective_quantity': 0},
        ]}, format='json', HTTP_IF_MATCH=self.client.get(detail)['ETag'])
        self.assertEqual(response.status_code, 200, response.data)
        self.receipt = receipt
        self.scoped_actor()

    def test_finance_role_prices_one_original_line_with_session_and_confirms_once(self):
        self.grant('inventory.receive_material')
        self.assertEqual(self.client.get(BASE).status_code, 403)
        self.grant('finance.view_outsourcepayable')
        page = self.client.get(BASE, {'q': self.task.task_number, 'source_kind': 'QUALITY'})
        self.assertEqual(page.status_code, 200, page.data)
        self.assertEqual(page.data['meta']['total'], 1)
        row = page.data['data'][0]
        self.assertEqual(row['source_number'], self.receipt.receipt_number)
        self.assertEqual(row['business_month'], self.receipt.receipt_date.strftime('%Y-%m'))
        url = BASE + str(row['id']) + '/'
        tag = self.client.get(url)['ETag']
        self.assertEqual(self.client.patch(url+'pricing/', {'unit_price': '2'}, format='json', HTTP_IF_MATCH=tag).status_code, 403)
        self.grant('finance.change_outsourcepayable')
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.scope_user)
        self.assertEqual(client.patch(url+'pricing/', {'unit_price': '2'}, format='json', HTTP_IF_MATCH=tag).status_code, 403)
        client.get('/api/auth/me/')
        from django.conf import settings
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies[settings.CSRF_COOKIE_NAME].value)
        invalid = client.patch(url+'pricing/', {'quantity': '200', 'unit_price': '2'}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(invalid.status_code, 400, invalid.data)
        priced = client.patch(url+'pricing/', {'unit_price': '2'}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(priced.status_code, 200, priced.data)
        self.assertEqual(priced.data['data']['amount'], '20.00')
        self.assertEqual(client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag']).status_code, 403)
        self.grant('finance.confirm_outsourcepayable')
        confirmed = client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data['data']['status'], 'WAITING_PAYMENT')
        replay = client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(replay.status_code, 412)

    def test_filter_and_factory_lookup_follow_finance_permissions(self):
        self.grant('finance.view_outsourcepayable')
        self.assertEqual(self.client.get(BASE, {'month':'2026-13'}).status_code, 400)
        self.assertEqual(self.client.get(BASE, {'q':self.receipt.order_number}).data['meta']['total'], 1)
        self.assertEqual(self.client.get(BASE, {'source_kind':'DIRECT'}).data['meta']['total'], 0)
        self.assertEqual(self.client.get(BASE+'factory-options/').status_code, 403)
        self.grant('finance.change_outsourcepayable')
        options = self.client.get(BASE+'factory-options/', {'q':self.factory.factory_number})
        self.assertEqual(options.status_code, 200, options.data)
        self.assertIn(str(self.factory.pk), [str(f['id']) for f in options.data['data']])

    def matching_case(self):
        for code in ('view_outsourcepayable', 'change_outsourcepayable', 'confirm_outsourcepayable',
                     'view_purchasepayable', 'add_purchasepayable', 'confirm_purchasepayable'):
            self.grant('finance.' + code)
        page = self.client.get(BASE)
        self.assertEqual(page.status_code, 200, page.data)
        row = page.data['data'][0]
        return row, BASE + str(row['id']) + '/'

    def create_manual(self, row, quantity):
        from uuid import uuid4
        url = '/api/v1/finance/manual-payables/'
        result = self.client.post(url, {
            'request_key':str(uuid4()), 'factory_id':str(self.factory.pk), 'business_date':row['business_date'],
            'document_number':row['source_number'], 'lines':[{'line_number':1, 'item_name':row['part_name'],
                'task_number':row['production_task_number'], 'unit':row['unit'], 'quantity':quantity, 'unit_price':'2'}],
        }, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        return url + str(result.data['data']['id']) + '/', result['ETag']

    def check_factory_ledger(self, row, manual, outsource, total):
        self.grant('finance.view_supplierledger')
        base = '/api/v1/finance/supplier-ledger/'
        query = {'month': row['business_month'], 'factory_id': str(self.factory.pk)}
        summary = self.client.get(base, query)
        self.assertEqual(summary.status_code, 200, summary.data)
        self.assertEqual(summary.data['data'][0]['closing_amount'], total)
        entries = self.client.get(base + 'entries/', query)
        self.assertEqual(entries.status_code, 200, entries.data)
        self.assertCountEqual([(e['entry_kind'], e['amount']) for e in entries.data['data']],
                              [('MANUAL', manual), ('OUTSOURCE', outsource)])
        source = next(e for e in entries.data['data'] if e['entry_kind'] == 'OUTSOURCE')
        self.assertEqual((source['outsource_payable_id'], source['source_number'], source['production_task_number']),
                         (row['id'], row['source_number'], row['production_task_number']))

    def test_manual_first_partial_overlap_records_only_uncovered_amount(self):
        row, url = self.matching_case()
        manual, tag = self.create_manual(row, 4)
        post = self.client.post(manual + 'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(post.status_code, 200, post.data)
        priced = self.client.patch(url+'pricing/', {'unit_price':'2'}, format='json', HTTP_IF_MATCH=row['etag'])
        self.assertEqual(priced.status_code, 200, priced.data)
        blocked = self.client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        candidate = priced.data['data']['manual_candidates'][0]
        data = {'unit_price':'2','manual_reviews':[{'id':candidate['id'], 'manual_etag':candidate['etag'],
                                                    'decision':'COVER','quantity':'4','amount':'8'}]}
        priced = self.client.patch(url+'pricing/', data, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(priced.status_code, 200, priced.data)
        self.assertEqual(priced.data['data']['amount'], '12.00')
        result = self.client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(self.client.get(manual).data['data']['amount'], '8.00')
        self.check_factory_ledger(row, '8.00', '12.00', '20.00')

    def test_outsource_first_late_manual_deducts_overlap_once(self):
        row, url = self.matching_case()
        priced = self.client.patch(url+'pricing/', {'unit_price':'2'}, format='json', HTTP_IF_MATCH=row['etag'])
        posted = self.client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(posted.status_code, 200, posted.data)
        manual, tag = self.create_manual(row, 6)
        blocked = self.client.post(manual+'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(blocked.status_code, 409, blocked.data)
        detail = self.client.get(url)
        candidate = detail.data['data']['manual_candidates'][0]
        data = {'manual_reviews':[{'id':candidate['id'], 'manual_etag':candidate['etag'], 'decision':'COVER','quantity':'4','amount':'8'}]}
        saved = self.client.patch(url+'manual-review/', data, format='json', HTTP_IF_MATCH=detail['ETag'])
        self.assertEqual(saved.status_code, 200, saved.data)
        manual_post = self.client.post(manual+'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(manual_post.status_code, 200, manual_post.data)
        self.assertEqual(manual_post.data['data']['amount'], '4.00')
        self.assertEqual(manual_post.data['data']['lines'][0]['amount'], '12.00')
        self.assertEqual(self.client.get(url).data['data']['amount'], '20.00')
        self.check_factory_ledger(row, '4.00', '20.00', '24.00')

    def test_equal_value_independent_work_keeps_both_bills_and_rejects_stale_review(self):
        row, url = self.matching_case()
        manual, tag = self.create_manual(row, 10)
        previous = self.client.get(url).data['data']['manual_candidates'][0]
        manual_result = self.client.post(manual+'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(manual_result.status_code, 200, manual_result.data)
        decision = {'id':previous['id'], 'manual_etag':previous['etag'], 'decision':'INDEPENDENT'}
        review = {'unit_price':'2','manual_reviews':[decision]}
        outdated = self.client.patch(url+'pricing/', review, format='json', HTTP_IF_MATCH=row['etag'])
        self.assertEqual(outdated.status_code, 412, outdated.data)
        current = self.client.get(url).data['data']['manual_candidates'][0]
        decision['manual_etag'] = current['etag']
        priced = self.client.patch(url+'pricing/', review, format='json', HTTP_IF_MATCH=row['etag'])
        self.assertEqual(priced.status_code, 200, priced.data)
        confirmed = self.client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=priced['ETag'])
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data['data']['amount'], '20.00')
        self.assertEqual(self.client.get(manual).data['data']['amount'], '20.00')
        self.check_factory_ledger(row, '20.00', '20.00', '40.00')

    def test_reversed_source_keeps_trace_and_requires_review_before_late_manual_posts(self):
        row, url = self.matching_case()
        price = self.client.patch(url+'pricing/', {'unit_price':'2'}, format='json', HTTP_IF_MATCH=row['etag'])
        self.assertEqual(self.client.post(url+'confirm/', {}, format='json', HTTP_IF_MATCH=price['ETag']).status_code, 200)
        manual, tag = self.create_manual(row, 6)
        detail = self.client.get(url)
        candidate = detail.data['data']['manual_candidates'][0]
        decision = {'id':candidate['id'], 'manual_etag':candidate['etag'], 'decision':'COVER','quantity':'4','amount':'8'}
        save = self.client.patch(url+'manual-review/', {'manual_reviews':[decision]}, format='json', HTTP_IF_MATCH=detail['ETag'])
        self.assertEqual(save.status_code, 200, save.data)
        self.grant('outsourcing.confirm_outsourcingqualityreceipt')
        qc_url = f'/api/v1/outsourcing-quality-receipts/{self.receipt.pk}/'
        reopened = self.client.post(qc_url+'reopen/', {}, format='json', HTTP_IF_MATCH=self.client.get(qc_url)['ETag'])
        self.assertEqual(reopened.status_code, 200, reopened.data)
        offset = self.client.get(BASE, {'status':'WAITING_FINANCE_CONFIRM'}).data['data'][0]
        self.assertEqual(offset['amount'], '-20.00')
        offset_url = BASE + str(offset['id']) + '/confirm/'
        self.assertEqual(self.client.post(offset_url, {}, format='json', HTTP_IF_MATCH=offset['etag']).status_code, 200)
        conflict = self.client.post(manual+'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(conflict.status_code, 409, conflict.data)
        detail = self.client.get(url)
        self.assertEqual(detail.data['data']['manual_candidates'][0]['decision'], 'COVER')
        decision.update(decision='INDEPENDENT', quantity=0, amount=0)
        corrected = self.client.patch(url+'manual-review/', {'manual_reviews':[decision]}, format='json', HTTP_IF_MATCH=detail['ETag'])
        self.assertEqual(corrected.status_code, 200, corrected.data)
        posted = self.client.post(manual+'confirm/', {}, format='json', HTTP_IF_MATCH=tag)
        self.assertEqual(posted.status_code, 200, posted.data)
        self.assertEqual(posted.data['data']['amount'], '12.00')
