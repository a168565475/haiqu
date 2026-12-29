import 'dart:async';
import 'dart:io';

import 'package:erp/core/session.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pending_pickup.dart';
import 'package:erp/features/outsourcing/pickup_done_page.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

const offline = SocketException('断网');
const words = '“扶手套”只剩 180 件可拉。';

void main() {
  /// 手机上存着的那一笔。
  Future<PendingPickup?> stored() => PendingPickupStore().read();

  /// 填好 1000 件，按“登记拉货”，得到 [reply]。
  Future<FakeAdapter> submitDrawn(WidgetTester tester, Object reply) async {
    final server = await tester.openPickup(drawnTargets);
    server.on(dispatch, reply);
    await tester.choose('卡其');
    await tester.fill({'坐布': 400, '靠背': 400, '扶手套': 200});
    await tester.submit();
    return server;
  }

  group('没收到结果', () {
    testWidgets('a timeout keeps the page, shows the red line and locks every '
        'input', (tester) async {
      await submitDrawn(tester, offline);
      expect(find.byType(PickupPage), findsOneWidget);
      expect(tester.note, '没收到结果，再按一次不会登记重复');
      expect(tester.sum, 1000);
      expect(tester.canSubmit, isTrue);

      for (final row in tester.widgetList<QtyRow>(find.byType(QtyRow))) {
        expect(row.locked, isTrue);
      }
      for (final label in ['从', '送到', '拉货日期']) {
        expect(tester.row(label).onTap, isNull);
        // 样子不变，箭头还在。
        expect(tester.row(label).arrow, isTrue);
      }
      expect(tester.widget<InputRow>(find.byType(InputRow)).locked, isTrue);
      await tester.tap(find.text('全部填上'), warnIfMissed: false);
      await tester.pump();
      expect(tester.sum, 1000);

      await tester.settleImages();
      await expectShot(tester, find.byType(PickupPage), 'page_pickup_unknown');
    });

    for (final status in [500, 502, 408, 429]) {
      testWidgets('a $status is no answer either', (tester) async {
        await submitDrawn(tester, FakeReply(status, html: '<p>忙</p>'));
        expect(tester.note, isNotNull);
        expect(find.byType(AppDialog), findsNothing);
        expect(await stored(), isNotNull);
      });
    }

    testWidgets('pressing again sends the same request id and body', (
      tester,
    ) async {
      final server = await submitDrawn(tester, offline);
      server.replace(dispatch, dataReply({}));
      await tester.submit();
      final [first, second] = server.all(dispatch);
      expect(second.body, first.body);
      expect(second.headers['If-Match'], first.headers['If-Match']);
      expect(find.byType(PickupDonePage), findsOneWidget);
      expect(find.text('400'), findsNWidgets(2));
    });

    testWidgets('a refusal after no answer unlocks the form', (tester) async {
      final server = await submitDrawn(tester, offline);
      server.replace(dispatch, FakeReply(409, json: errorBody(words)));
      await tester.submit();
      expect(find.text('没登记上'), findsOneWidget);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(tester.note, isNull);
      expect(
        tester.widgetList<QtyRow>(find.byType(QtyRow)).first.locked,
        isFalse,
      );
      // 再登记就是另一笔。
      await tester.submit();
      final bodies = [
        for (final request in server.all(dispatch))
          (request.body! as Map<String, dynamic>)['client_request_id'],
      ];
      expect(bodies[1], bodies[0]);
      expect(bodies[2], isNot(bodies[0]));
    });
  });

  group('不让登记', () {
    testWidgets(
      'a 409 shows 没登记上 with the server sentence, then reloads what can be '
      'picked and keeps the numbers',
      (tester) async {
        final server = await submitDrawn(
          tester,
          FakeReply(409, json: errorBody(words)),
        );
        final dialog = tester.widget<AppDialog>(find.byType(AppDialog));
        expect((dialog.title, dialog.text), ('没登记上', words));
        expect((dialog.accept, dialog.reject), ('知道了', null));
        await tester.settleImages();
        await expectShot(tester, screen, 'page_pickup_refused');

        server.replace(
          targets,
          targetsReply([
            pickupTarget(
              lines: [
                pickupLine('坐布', 400),
                pickupLine('靠背', 400),
                pickupLine('扶手套', 180),
                pickupLine('收纳袋', 150),
              ],
            ),
          ]),
        );
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(server.count(targets), 2);
        expect(find.byType(AppDialog), findsNothing);
        expect(tester.quantities, {'坐布': 400, '靠背': 400, '扶手套': 200, '收纳袋': 0});
        final limits = [
          for (final row in tester.widgetList<QtyRow>(find.byType(QtyRow)))
            row.limit,
        ];
        expect(limits, [400, 400, 180, 150]);
        expect(tester.canSubmit, isFalse);
        await tester.fill({'扶手套': 180});
        expect(tester.canSubmit, isTrue);
      },
    );

    testWidgets('a 412 is handled the same way', (tester) async {
      final server = await submitDrawn(
        tester,
        FakeReply(412, json: errorBody('这张单刚被别人改过。')),
      );
      expect(find.text('没登记上'), findsOneWidget);
      expect(find.textContaining('刚被别人改过'), findsOneWidget);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(server.count(targets), 2);
      expect(tester.sum, 1000);
    });

    testWidgets('a refusal without words has only the title', (tester) async {
      await submitDrawn(tester, const FakeReply(404, html: '<h1>404</h1>'));
      final dialog = tester.widget<AppDialog>(find.byType(AppDialog));
      expect((dialog.title, dialog.text), ('没登记上', null));
    });

    testWidgets('the new version is what goes out next time', (tester) async {
      final server = await submitDrawn(
        tester,
        FakeReply(412, json: errorBody('这张单刚被别人改过。')),
      );
      server
        ..replace(
          targets,
          targetsReply([
            {...drawnTargets.first, 'etag': '"s-0101-v4"'},
          ]),
        )
        ..replace(dispatch, dataReply({}));
      await tester.tap(find.text('知道了'));
      await tester.settle();
      await tester.submit();
      expect(server.last(dispatch).headers['If-Match'], '"s-0101-v4"');
    });

    testWidgets('when the chosen order is gone it asks where to again', (
      tester,
    ) async {
      final server = await submitDrawn(
        tester,
        FakeReply(409, json: errorBody('车缝单已取消。')),
      );
      server.replace(
        targets,
        targetsReply([
          pickupTarget(planId: null, reason: '还没有车缝单', lines: []),
          drawnTargets[1],
          pickupTarget(planId: 's-0103', color: '灰'),
        ]),
      );
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(find.byType(PickSheet), findsOneWidget);
    });
  });

  group('存着的那一笔', () {
    testWidgets(
      'success and a refusal both clear the stored pickup; a timeout keeps it',
      (tester) async {
        await submitDrawn(tester, dataReply({}));
        expect(await stored(), isNull);
        await submitDrawn(tester, FakeReply(409, json: errorBody(words)));
        expect(await stored(), isNull);
        await submitDrawn(tester, offline);
        final kept = (await stored())!;
        expect((kept.person, kept.printingOrderId), ('7', 'p-0147'));
        expect(kept.summary.total, 1000);
      },
    );

    testWidgets('it is stored before the request goes out', (tester) async {
      PendingPickup? then;
      await submitDrawn(tester, (SentRequest request) async {
        then = await stored();
        return dataReply({}) as Object;
      });
      expect(then?.summary.total, 1000);
    });

    testWidgets('signing out while waiting for the answer keeps it', (
      tester,
    ) async {
      final answer = Completer<Object>();
      final server = await submitDrawn(tester, answer.future);
      server.on(me, signedOutReply);
      tester.container.read(sessionProvider.notifier).expire();
      await tester.settle();
      answer.complete(dataReply({}));
      await tester.settle();
      expect(await stored(), isNotNull);
    });
  });

  group('带着没结果的一笔再进登记拉货', () {
    testWidgets(
      'entering 登记拉货 with a pending pickup resolves it before loading the '
      'form',
      (tester) async {
        final server = await tester.openPickup(
          [pickupTarget()],
          pending: pendingPickup(),
          pendingResult: dataReply({'registered': true}),
        );
        expect(find.text('上次那一笔已经登记上了'), findsOneWidget);
        expect(server.count(targets), 0);
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(server.count(targets), 1);
        expect(find.byType(QtyRow), findsNWidgets(4));
        expect(await stored(), isNull);
      },
    );

    testWidgets('while it cannot be checked no new one can be filled in', (
      tester,
    ) async {
      final server = await tester.openPickup(
        [pickupTarget()],
        pending: pendingPickup(),
        pendingResult: offline,
      );
      expect(find.text('没连上'), findsOneWidget);
      expect(find.byType(QtyRow), findsNothing);
      expect(server.count(targets), 0);
      expect(await stored(), isNotNull);

      server.replace(pickupResult('r-1'), dataReply({'registered': false}));
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      await tester.tap(find.text('不登记了'));
      await tester.settle();
      expect(await stored(), isNull);
      expect(find.byType(QtyRow), findsNWidgets(4));
    });

    testWidgets('registering it again leads to the done page, then 丝印单', (
      tester,
    ) async {
      final server = await tester.openPickup(
        [pickupTarget()],
        pending: pendingPickup(),
        pendingResult: dataReply({'registered': false}),
      );
      server.on(dispatch, dataReply({}));
      await tester.tap(find.text('再登记一次'));
      await tester.settle();
      expect(server.last(dispatch).body, pendingPickup().draft.toBody());
      expect(find.byType(PickupDonePage), findsOneWidget);
      await tester.tap(find.text('完成'));
      await tester.settle();
      expect(find.byType(PrintingOrderPage), findsOneWidget);
      expect(find.byType(PickupPage), findsNothing);
    });

    testWidgets('leaving while it is still on its way waits for the answer', (
      tester,
    ) async {
      final server = await tester.openPickup([pickupTarget()]);
      final answer = Completer<Object>();
      server.on(dispatch, answer.future);
      await tester.fill({'坐布': 400});
      await tester.submit();
      await tester.goBack();
      await tester.tap(find.text('登记拉货'));
      await tester.settle();
      // 还不知道登上没有，不去问，也不让填新的。
      expect(find.byType(QtyRow), findsNothing);
      expect(find.byType(AppDialog), findsNothing);

      answer.complete(dataReply({}));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(find.byType(QtyRow), findsNWidgets(4));
      expect(tester.sum, 0);
      expect(await stored(), isNull);
    });
  });
}
