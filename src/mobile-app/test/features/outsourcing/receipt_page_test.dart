import 'dart:async';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/receipt_page.dart';
import 'package:erp/features/outsourcing/record_done_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/field.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

void main() {
  Map<String, dynamic> bodyOf(SentRequest request) =>
      {...request.body! as Map<String, dynamic>}..remove('client_request_id');

  testWidgets('looks like the drawing', (tester) async {
    await tester.openReceipt();
    await tester.fillAt({2: 200, 3: 450});
    await tester.showKeyboard(tester.boxAt(3));
    await tester.pump();
    await tester.settleImages();
    await expectShot(tester, find.byType(ReceiptPage), 'page_receipt');
  });

  testWidgets('it lists every part with what is still to come back', (
    tester,
  ) async {
    await tester.openReceipt();
    expect(tester.titleBlock, ('露营椅', '卡其', 'SC-2612-0158'));
    expect(tester.values, {'入库': '成品布面仓', '回货日期': '12-30 今天'});
    expect(
      [
        for (final row in tester.widgetList<QtyRow>(find.byType(QtyRow)))
          (row.label, row.note, row.limit, row.unit),
      ],
      [
        ('坐布', '还差', 0, '件'),
        ('靠背', '还差', 0, '件'),
        ('扶手套', '还差', 200, '件'),
        ('收纳袋', '还差', 400, '件'),
      ],
    );
  });

  testWidgets('全部填上 fills only what is still to come back', (tester) async {
    await tester.openReceipt();
    expect(tester.canSubmit, isFalse);
    await tester.fillAt({0: 5});
    await tester.tap(find.text('全部填上'));
    await tester.pump();
    expect(tester.filled, [5, 0, 200, 400]);
    expect((tester.sum, tester.canSubmit), (605, true));
  });

  group('入库', () {
    testWidgets('another warehouse can be chosen, and is remembered for next '
        'time', (tester) async {
      final server = await tester.openReceipt();
      await tester.open('入库');
      expect(tester.widget<PickSheet>(find.byType(PickSheet)).title, '入库');
      expect(
        [
          for (final row in tester.widgetList<PickRow>(find.byType(PickRow)))
            (row.title, row.selected),
        ],
        [('裁剪布面仓', false), ('成品布面仓', true)],
      );
      await tester.open('裁剪布面仓');
      expect(tester.valueOf('入库'), ['裁剪布面仓']);
      // 只有一个库区的，不用选。
      expect(find.text('库区'), findsNothing);

      await tester.goBack();
      await tester.pressButton('回货');
      expect(tester.valueOf('入库'), ['裁剪布面仓']);
      server.on(receipt, dataReply({}));
      await tester.fillAt({2: 1});
      await tester.submit();
      final body = bodyOf(server.last(receipt));
      expect(body['warehouse_id'], 'w-cloth');
      expect((body['lines'] as List).single['zone_id'], 'z-cloth');
    });

    testWidgets(
      'a remembered warehouse that is gone gives way to the default',
      (tester) async {
        final server = await tester.openReceipt();
        await tester.open('入库');
        await tester.open('裁剪布面仓');
        await tester.goBack();
        server.replace(
          receiptTargets,
          receiptTargetsReply(warehouses: [drawnWarehouses.last]),
        );
        await tester.pressButton('回货');
        expect(tester.valueOf('入库'), ['成品布面仓']);
        // 只有一个仓，没什么可选的。
        expect(tester.row('入库').onTap, isNull);
        expect(tester.row('入库').arrow, isFalse);
      },
    );

    testWidgets('a warehouse with several zones asks which one', (
      tester,
    ) async {
      final server = await tester.openReceipt(
        receiptTargetsReply(
          warehouses: [
            {
              'id': 'w-done',
              'name': '成品布面仓',
              'zones': [
                {'id': 'z-1', 'name': '一区'},
                {'id': 'z-2', 'name': '二区'},
              ],
            },
          ],
          zone: null,
        ),
      );
      server.on(receipt, dataReply({}));
      await tester.fillAt({2: 1});
      expect(tester.valueOf('库区'), isEmpty);
      expect(tester.canSubmit, isFalse);
      await tester.open('库区');
      await tester.open('二区');
      expect(tester.valueOf('库区'), ['二区']);
      await tester.submit();
      expect(
        (bodyOf(server.last(receipt))['lines'] as List).single['zone_id'],
        'z-2',
      );
    });

    testWidgets('with no warehouse to put it in nothing can be sent', (
      tester,
    ) async {
      await tester.openReceipt(
        receiptTargetsReply(warehouses: [], warehouse: null, zone: null),
      );
      await tester.fillAt({2: 1});
      expect(tester.valueOf('入库'), isEmpty);
      expect(tester.canSubmit, isFalse);
    });
  });

  group('比还差的多', () {
    testWidgets('it asks first, like the drawing', (tester) async {
      await tester.openReceipt();
      await tester.fillAt({2: 200, 3: 450});
      await tester.submit();
      await tester.settleImages();
      await expectShot(tester, screen, 'page_receipt_over');
      expect(tester.dialog.strong, '收纳袋　多 50 件');
    });

    testWidgets('回去改 sends nothing, 照这个登记 sends it as it is', (tester) async {
      final server = await tester.openReceipt();
      server.on(receipt, dataReply({}));
      await tester.fillAt({0: 10, 3: 450});
      await tester.submit();
      expect(tester.dialog.strong, '坐布　多 10 件\n收纳袋　多 50 件');
      await tester.open('回去改');
      expect(server.count(receipt), 0);
      expect(tester.filled, [10, 0, 0, 450]);

      await tester.submit();
      await tester.open('照这个登记');
      expect(server.count(receipt), 1);
      expect(find.byType(RecordDonePage), findsOneWidget);
      expect(tester.widget<DoneHeader>(find.byType(DoneHeader)).total, 460);
    });

    testWidgets('three are named, more are only counted', (tester) async {
      await tester.openReceipt();
      await tester.fillAt({0: 1, 1: 2, 2: 203, 3: 404});
      await tester.submit();
      expect(tester.dialog.strong, '坐布　多 1 件\n靠背　多 2 件\n扶手套　多 3 件\n等 4 个部位');
    });

    testWidgets('nothing is asked when it is not more', (tester) async {
      final server = await tester.openReceipt();
      server.on(receipt, dataReply({}));
      await tester.fillAt({2: 200});
      await tester.submit();
      expect(find.byType(AppDialog), findsNothing);
      expect(find.byType(RecordDonePage), findsOneWidget);
    });
  });

  testWidgets('submitting sends the parts filled in, shows what came back and '
      'goes back to 车缝单', (tester) async {
    final server = await tester.openReceipt();
    server.on(receipt, dataReply({}));
    await tester.fillAt({2: 200, 3: 100});
    await tester.submit();
    final sent = server.last(receipt);
    expect(sent.headers['If-Match'], '"s-0158-v3"');
    expect(bodyOf(sent), {
      'receipt_date': '2026-12-30',
      'warehouse_id': 'w-done',
      'remark': '',
      'lines': [
        for (final (name, quantity) in [('扶手套', 200), ('收纳袋', 100)])
          {
            'order_line_id': 'l-卡其$name',
            'received_quantity': quantity,
            'zone_id': 'z-done',
          },
      ],
    });

    final header = tester.widget<DoneHeader>(find.byType(DoneHeader));
    expect((header.label, header.total, header.unit), ('已登记', 300, '件'));
    expect(tester.values, {'入库': '成品布面仓', '回货日期': '12-30'});
    final before = server.count(sewing);
    await tester.tap(find.text('完成'));
    await tester.settle();
    expect(find.byType(SewingOrderPage), findsOneWidget);
    expect(server.count(sewing), greaterThan(before));
  });

  group('合单', () {
    Future<FakeAdapter> openWhole(WidgetTester tester) async {
      final server = await tester.openMerged();
      server.on(
        receiptTargetsOf('s-1'),
        receiptTargetsReply(colors: drawnColorParts),
      );
      await tester.pressButton('回货');
      return server;
    }

    testWidgets('looks like the drawing', (tester) async {
      await openWhole(tester);
      await tester.fillAt({2: 250, 3: 250, 4: 200, 5: 200});
      await tester.showKeyboard(tester.boxAt(5));
      await tester.pump();
      await tester.settleImages();
      await expectShot(tester, find.byType(ReceiptPage), 'page_receipt_group');
    });

    testWidgets('only the colours filled in are sent', (tester) async {
      final server = await openWhole(tester);
      server.on(receiptOf('s-2'), dataReply({}));
      await tester.fillAt({2: 250, 5: 20});
      await tester.submit();
      final sent = server.last(receiptOf('s-2'));
      expect(sent.headers['If-Match'], '"s-2-v3"');
      expect(bodyOf(sent), {
        'receipt_date': '2026-12-30',
        'warehouse_id': 'w-done',
        'remark': '',
        'products': [
          for (final (plan, line, quantity) in [
            ('s-2', 'l-墨绿坐布', 250),
            ('s-3', 'l-黑靠背', 20),
          ])
            {
              'plan_id': plan,
              'lines': [
                {
                  'order_line_id': line,
                  'received_quantity': quantity,
                  'zone_id': 'z-done',
                },
              ],
            },
        ],
      });
      expect(
        [
          for (final line in tester.widgetList<TableLine>(
            find.byType(TableLine),
          ))
            (line.name, line.sub, line.values.single),
        ],
        [('坐布', '墨绿', 250), ('靠背', '黑', 20)],
      );
    });

    testWidgets('a part that is over says which colour', (tester) async {
      await openWhole(tester);
      await tester.fillAt({0: 3, 4: 501});
      await tester.submit();
      expect(tester.dialog.strong, '卡其 坐布　多 3 件\n黑 坐布　多 1 件');
    });

    testWidgets('全部填上 fills every colour', (tester) async {
      await openWhole(tester);
      await tester.tap(find.text('全部填上'));
      await tester.pump();
      expect(tester.filled, [0, 0, 250, 250, 500, 500, 500, 500]);
      expect(tester.sum, 2500);
    });
  });

  testWidgets('a refusal says why and asks again what is missing', (
    tester,
  ) async {
    final server = await tester.openReceipt();
    server.on(receipt, FakeReply(412, json: errorBody('这张单刚被别人改过。')));
    await tester.fillAt({2: 200});
    await tester.submit();
    expect((tester.dialog.title, tester.dialog.text), ('没登记上', '这张单刚被别人改过。'));
    await tester.tap(find.text('知道了'));
    await tester.settle();
    expect(server.count(receiptTargets), 2);
    expect(tester.filled, [0, 0, 200, 0]);
  });

  testWidgets('while it asks again after a refusal nothing can be sent', (
    tester,
  ) async {
    // 不然“比还差的多”问的是旧的数，发出去却带着新的版本号，会多入一遍库。
    final server = await tester.openReceipt();
    server.on(receipt, FakeReply(412, json: errorBody('这张单刚被别人改过。')));
    await tester.fillAt({3: 450});
    await tester.submit();
    await tester.open('照这个登记');
    final answer = Completer<Object>();
    server.replace(receiptTargets, answer.future);
    await tester.tap(find.text('知道了'));
    await tester.settle();
    expect(tester.canSubmit, isFalse);
    await tester.submit();
    expect(find.byType(AppDialog), findsNothing);

    answer.complete(
      receiptTargetsReply(
        parts: [('坐布', 0), ('靠背', 0), ('扶手套', 0), ('收纳袋', 0)],
      ),
    );
    await tester.settle();
    expect(tester.canSubmit, isTrue);
    await tester.submit();
    expect(tester.dialog.strong, '收纳袋　多 450 件');
  });

  testWidgets('a merged order with one colour sewn outside still names it', (
    tester,
  ) async {
    // 别的颜色都在本厂做：头上写着几色，下面得让人看清登的是哪一色。
    final server = await tester.openMerged();
    server
      ..on(
        receiptTargetsOf('s-1'),
        receiptTargetsReply(
          colors: {
            '墨绿': [('坐布', 10)],
          },
        ),
      )
      ..on(receiptOf('s-1'), dataReply({}));
    await tester.pressButton('回货');
    expect(find.text('墨绿'), findsOneWidget);
    await tester.fillAt({0: 11});
    await tester.submit();
    expect(tester.dialog.strong, '墨绿 坐布　多 1 件');
    await tester.open('照这个登记');
    expect(tester.widget<TableLine>(find.byType(TableLine)).sub, '墨绿');
  });
}
