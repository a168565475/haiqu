from decimal import Decimal

from apps.outsourcing.models import TubeOutsourcingOrder


def verify_group_warehouse(test, stage):
    number = TubeOutsourcingOrder.objects.get(pk=test.ids[0]).public_order_number
    board = '/api/v1/warehouse-workbench/'
    result = test.client.get(board + 'items/', {'queue': 'returns'})
    test.assertEqual(result.status_code, 200, result.data)
    queue = [row for row in result.data['data'] if row['number'] == number]
    test.assertLessEqual(len(queue), 1)
    if stage in ('sent', 'first'):
        test.assertEqual(len(queue), 1)
        test.assertEqual(queue[0]['status'], '部分回货' if stage == 'first' else '待回货')
        test.assertIn('湖蓝', queue[0]['product'])
    if stage == 'sent':
        result = test.client.get(board + 'activity/', {'queue': 'dispatch'})
        test.assertEqual(result.status_code, 200, result.data)
        records = [r for r in result.data['data']['records'] if number in r['description']]
        test.assertEqual(len(records), 1)
        test.assertIn('共用扣件 3', records[0]['description'])
        result = test.client.get('/api/v1/material-stock-records/', {'direction': 'OUT', 'section': 'AUXILIARY', 'q': number})
        test.assertEqual(result.status_code, 200, result.data)
        entries = result.data['data']
        test.assertEqual(len(entries), 1)
        test.assertEqual((entries[0]['voucher_number'], entries[0]['item_name']), (number, '共用扣件'))
        test.assertEqual(Decimal(entries[0]['actual_quantity']), 3)
    else:
        result = test.client.get(board + 'activity/', {'queue': 'returns'})
        test.assertEqual(result.status_code, 200, result.data)
        records = [r for r in result.data['data']['records'] if number in r['description']]
        test.assertEqual(len(records), 1 if stage == 'first' else 2)
        for product, actual in zip(test.ids, (4, 0 if stage == 'first' else 7)):
            plan = test.client.get(f'/api/v1/tube-outsourcing-orders/{product}/').data['data']
            test.assertEqual(Decimal(plan['plan_summary']['received_quantity']), actual)
            if actual:
                test.assertEqual(Decimal(plan['plan_summary']['received_amount']), actual * 2)
