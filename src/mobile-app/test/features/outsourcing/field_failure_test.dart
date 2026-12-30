import 'dart:async';
import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/cut_dispatch_page.dart';
import 'package:erp/features/outsourcing/module.dart';
import 'package:erp/features/outsourcing/outsourcing_api.dart';
import 'package:erp/features/outsourcing/pending_record.dart';
import 'package:erp/features/outsourcing/receipt_page.dart';
import 'package:erp/features/outsourcing/record_done_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/features.dart';
import '../../support/field.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

const offline = SocketException('断网');
const red = '没收到结果，再按一次不会登记重复';

/// 发料、回货没收到结果时，和登记拉货一样办。
void main() {
  Future<PendingRecord?> stored() => PendingRecordStore().read('7');

  Map<String, dynamic> bodyOf(SentRequest request) =>
      request.body! as Map<String, dynamic>;

  for (final (name, kind, button, page, address, what, where) in [
    (
      '发料',
      RecordKind.dispatch,
      '发料',
      CutDispatchPage,
      cutDispatch,
      '露营椅 卡其　发出 300 片',
      '裁床 送到 顺发车缝、陈师傅　12-30',
    ),
    (
      '回货',
      RecordKind.receipt,
      '回货',
      ReceiptPage,
      receipt,
      '露营椅 卡其　回货 300 件',
      '入库 成品布面仓　12-30',
    ),
  ]) {
    group(name, () {
      /// 填 300，按登记，得到 [reply]。
      Future<FakeAdapter> submit(WidgetTester tester, Object reply) async {
        final server = kind == RecordKind.dispatch
            ? await tester.openCutDispatch()
            : await tester.openReceipt();
        server.on(address, reply);
        await tester.fillAt({2: 100, kind == RecordKind.dispatch ? 0 : 3: 200});
        await tester.submit();
        return server;
      }

      void answerAsk(FakeAdapter server, Object reply) => server.replace(
        requestResult(
          bodyOf(server.all(address).first)['client_request_id'] as String,
        ),
        reply,
      );

      /// 杀掉 App 再打开，用的是真的登记表。
      Future<void> restart(WidgetTester tester, FakeAdapter server) async {
        await tester.reopenApp(
          server,
          overrides: [
            withModules([outsourcingModule]),
          ],
        );
        await tester.settle();
      }

      testWidgets('no answer keeps the page, locks it and says so', (
        tester,
      ) async {
        await submit(tester, offline);
        expect(find.byType(page), findsOneWidget);
        expect((tester.note, tester.sum, tester.canSubmit), (red, 300, true));
        for (final row in tester.widgetList<QtyRow>(find.byType(QtyRow))) {
          expect(row.locked, isTrue);
        }
        for (final row in tester.widgetList<KvRow>(find.byType(KvRow))) {
          expect(row.onTap, isNull);
        }
        expect(tester.widget<InputRow>(find.byType(InputRow)).locked, isTrue);
        await tester.tap(find.text('全部填上'), warnIfMissed: false);
        await tester.pump();
        expect(tester.sum, 300);
        final kept = (await stored())!;
        expect((kept.draft.kind, kept.orderId), (kind, 's-0158'));
      });

      testWidgets('pressing again sends the very same one', (tester) async {
        final server = await submit(tester, const FakeReply(502, html: '忙'));
        server.replace(address, dataReply({}));
        await tester.submit();
        final [first, second] = server.all(address);
        expect(second.body, first.body);
        expect(second.headers['If-Match'], first.headers['If-Match']);
        expect(find.byType(RecordDonePage), findsOneWidget);
        expect(await stored(), isNull);
      });

      testWidgets('after closing the app it is asked about first: it landed', (
        tester,
      ) async {
        final server = await submit(tester, offline);
        answerAsk(server, dataReply({'registered': true}));
        await restart(tester, server);
        final asked = server.sent.lastWhere(
          (request) => request.path.contains('request-result'),
        );
        expect(asked.query, {'kind': kind.name});
        expect(tester.dialog.title, '上次那一笔已经登记上了');
        expect((tester.dialog.strong, tester.dialog.text), (what, where));
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(await stored(), isNull);
        expect(server.count(address), 1);
      });

      testWidgets('it did not land: 再登记一次 sends the same one, then 完成 goes '
          'to 车缝单', (tester) async {
        final server = await submit(tester, offline);
        answerAsk(server, dataReply({'registered': false}));
        server.replace(address, dataReply({}));
        await restart(tester, server);
        expect(tester.dialog.title, '上次那一笔没登记上');
        expect((tester.dialog.strong, tester.dialog.text), (what, where));
        await tester.tap(find.text('再登记一次'));
        await tester.settle();
        final [first, second] = server.all(address);
        expect(second.body, first.body);
        expect(find.byType(RecordDonePage), findsOneWidget);
        await tester.tap(find.text('完成'));
        await tester.settle();
        expect(find.byType(SewingOrderPage), findsOneWidget);
        await tester.goBack();
        expect(find.byType(TodoPage), findsOneWidget);
        expect(await stored(), isNull);
      });

      testWidgets('leaving while it is on its way: 车缝单 says how it ended', (
        tester,
      ) async {
        final answer = Completer<Object>();
        final server = await submit(tester, answer.future);
        await tester.goBack();
        expect(find.byType(SewingOrderPage), findsOneWidget);
        answerAsk(server, dataReply({'registered': true}));
        final before = server.count(sewing);
        answer.complete(dataReply({}));
        await tester.settle();
        expect(tester.dialog.title, '上次那一笔已经登记上了');
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(server.count(sewing), greaterThan(before));
      });

      testWidgets('one voided meanwhile does not count as registered', (
        tester,
      ) async {
        const voided = '这一笔已被作废，请重新登记。';
        final server = await submit(tester, offline);
        answerAsk(server, dataReply({'registered': false}));
        server.replace(address, FakeReply(409, json: errorBody(voided)));
        await tester.submit();
        expect((tester.dialog.title, tester.dialog.text), ('没登记上', voided));
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect((tester.note, tester.sum), (null, 300));

        server.replace(address, dataReply({}));
        await tester.submit();
        final ids = [
          for (final request in server.all(address))
            bodyOf(request)['client_request_id'],
        ];
        expect(ids[1], ids[0]);
        expect(ids[2], isNot(ids[0]));
      });

      testWidgets('a pickup without an answer is settled before a new one can '
          'be filled in', (tester) async {
        final server = await tester.openSewing(pending: pendingPickup());
        server
          ..on(cutTargets, cutTargetsReply())
          ..on(receiptTargets, receiptTargetsReply())
          ..on(pickupResult('r-1'), dataReply({'registered': true}));
        await tester.pressButton(button);
        expect(tester.dialog.strong, '露营椅 卡其　拉走 1000 件');
        expect(find.byType(QtyRow), findsNothing);
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(find.byType(QtyRow), findsNWidgets(4));
        expect(await stored(), isNull);
      });
    });
  }

  testWidgets('回货 sent again is not asked about 比还差的多 a second time', (
    tester,
  ) async {
    final server = await tester.openReceipt();
    server.on(receipt, offline);
    await tester.fillAt({3: 450});
    await tester.submit();
    await tester.tap(find.text('照这个登记'));
    await tester.settle();
    expect(tester.note, red);
    server.replace(receipt, dataReply({}));
    await tester.submit();
    expect(find.byType(AppDialog), findsNothing);
    expect(find.byType(RecordDonePage), findsOneWidget);
  });

  testWidgets('a merged one is asked about and sent again just as well', (
    tester,
  ) async {
    final server = await tester.openMerged();
    server
      ..on(
        receiptTargetsOf('s-1'),
        receiptTargetsReply(colors: drawnColorParts),
      )
      ..on(receiptOf('s-2'), offline);
    await tester.pressButton('回货');
    await tester.fillAt({2: 250, 4: 200});
    await tester.submit();
    expect(tester.note, red);
    final id = bodyOf(server.last(receiptOf('s-2')))['client_request_id'];
    server
      ..on(requestResult('$id'), dataReply({'registered': false}))
      ..replace(receiptOf('s-2'), dataReply({}));

    // 返回再进来：先问上一笔，不会登记两遍。
    await tester.goBack();
    expect(tester.dialog.strong, '露营椅 4 色　回货 450 件');
    await tester.tap(find.text('再登记一次'));
    await tester.settle();
    final [first, second] = server.all(receiptOf('s-2'));
    expect(second.body, first.body);
    expect(find.byType(RecordDonePage), findsOneWidget);
    await tester.settleImages();
    await expectShot(
      tester,
      find.byType(RecordDonePage),
      'page_receipt_done_group',
    );
  });

  testWidgets('a receipt without an answer is settled before 登记拉货 too', (
    tester,
  ) async {
    final receiving = await tester.openReceipt();
    receiving.on(receipt, offline);
    await tester.fillAt({2: 100});
    await tester.submit();
    final pending = (await stored())!;

    final server = await tester.openPickup(
      [pickupTarget()],
      pending: pending,
      setUp: (server) => server.on(
        requestResult(pending.draft.requestId),
        dataReply({'registered': true}),
      ),
    );
    expect(tester.dialog.strong, '露营椅 卡其　回货 100 件');
    expect(server.count(targets), 0);
    await tester.tap(find.text('知道了'));
    await tester.settle();
    expect(server.count(targets), 1);
  });
}
