import 'dart:async';
import 'dart:io';

import 'package:erp/core/session.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/outsourcing/pending_pickup.dart';
import 'package:erp/features/outsourcing/pickup_done_page.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

const offline = SocketException('断网');
const words = '“扶手套”只剩 180 件可拉。';

extension on FakeAdapter {
  /// 发出去的第一笔的编号。
  String get requestId =>
      (all(dispatch).first.body! as Map<String, dynamic>)['client_request_id']
          as String;
}

void main() {
  /// 手机上存着的那一笔。
  Future<PendingPickup?> stored() => PendingPickupStore().read('7');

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
      server
        ..replace(dispatch, FakeReply(409, json: errorBody(words)))
        ..on(pickupResult(server.requestId), dataReply({'registered': false}));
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

    testWidgets('when others took it all another order can still be chosen', (
      tester,
    ) async {
      final server = await submitDrawn(
        tester,
        FakeReply(409, json: errorBody(words)),
      );
      server.replace(
        targets,
        targetsReply([
          pickupTarget(reason: '没有可拉的', lines: [pickupLine('坐布', 0)]),
          drawnTargets[1],
        ]),
      );
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(tester.canSubmit, isFalse);
      expect(tester.row('送到').arrow, isTrue);
      await tester.tap(find.text('送到'));
      await tester.settle();
      await tester.choose('军绿');
      expect(tester.titleBlock.$2, '军绿');
    });

    testWidgets('when the limits cannot be reloaded it says so', (
      tester,
    ) async {
      final server = await submitDrawn(
        tester,
        FakeReply(409, json: errorBody(words)),
      );
      server.replace(targets, offline);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      // 旧的可拉数不能当真，先重取。
      expect(find.text('没连上'), findsOneWidget);
      expect(find.byType(BottomBar), findsNothing);
      server.replace(targets, targetsReply(drawnTargets));
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(tester.sum, 1000);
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

    testWidgets('while it cannot be checked, pressing 再试一次 twice asks once', (
      tester,
    ) async {
      final server = await tester.openPickup(
        [pickupTarget()],
        pending: pendingPickup(),
        pendingResult: offline,
      );
      final answer = Completer<Object>();
      server.replace(pickupResult('r-1'), answer.future);
      await tester.tap(find.text('再试一次'));
      await tester.pump();
      await tester.tap(find.text('再试一次'));
      await tester.pump();
      answer.complete(dataReply({'registered': false}));
      await tester.settle();
      expect(find.byType(AppDialog), findsOneWidget);
      await tester.tap(find.text('不登记了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
    });
  });

  group('还在路上就离开了', () {
    /// 填 400 件，按了登记，没等结果就返回丝印单。
    Future<(FakeAdapter, Completer<Object>)> leave(WidgetTester tester) async {
      final server = await tester.openPickup([pickupTarget()]);
      final answer = Completer<Object>();
      server.on(dispatch, answer.future);
      await tester.fill({'坐布': 400});
      await tester.submit();
      await tester.goBack();
      expect(find.byType(PrintingOrderPage), findsOneWidget);
      expect(find.byType(AppDialog), findsNothing);
      return (server, answer);
    }

    void answerAsk(FakeAdapter server, bool registered) => server.on(
      pickupResult(server.requestId),
      dataReply({'registered': registered}),
    );

    testWidgets('it says so when it was registered, and reloads 丝印单', (
      tester,
    ) async {
      final (server, answer) = await leave(tester);
      answerAsk(server, true);
      final before = server.count(printing);
      answer.complete(dataReply({}));
      await tester.settle();
      expect(find.text('上次那一笔已经登记上了'), findsOneWidget);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(server.count(printing), greaterThan(before));
      expect(await stored(), isNull);
    });

    testWidgets('it says so when it was refused', (tester) async {
      final (server, answer) = await leave(tester);
      answerAsk(server, false);
      answer.complete(FakeReply(409, json: errorBody(words)));
      await tester.settle();
      expect(find.text('上次那一笔没登记上'), findsOneWidget);
      await tester.tap(find.text('再登记一次'));
      await tester.settle();
      expect(find.text(words, findRichText: true), findsNothing);
      expect(tester.widget<AppDialog>(find.byType(AppDialog)).text, words);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(await stored(), isNull);
    });

    testWidgets('going in again before the answer asks before the form', (
      tester,
    ) async {
      final (server, answer) = await leave(tester);
      await tester.tap(find.text('登记拉货'));
      await tester.settle();
      expect(find.byType(QtyRow), findsNothing);
      answerAsk(server, true);
      answer.complete(dataReply({}));
      await tester.settle();
      expect(find.text('上次那一笔已经登记上了'), findsOneWidget);
      expect(find.byType(QtyRow), findsNothing);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(find.byType(QtyRow), findsNWidgets(4));
      expect(server.count(dispatch), 1);
    });

    testWidgets('a dead connection keeps it for the next time', (tester) async {
      final (server, answer) = await leave(tester);
      server.on(pickupResult(server.requestId), offline);
      answer.complete(offline);
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(await stored(), isNotNull);
    });
  });

  group('登录过期', () {
    testWidgets('a 401 keeps it, after signing in again it is asked about', (
      tester,
    ) async {
      await submitDrawn(tester, FakeReply(401, json: errorBody('没登录')));
      expect(find.byType(LoginPage), findsOneWidget);
      expect((await stored())?.summary.total, 1000);
    });
  });

  group('没收到结果以后又被拒', () {
    testWidgets(
      'a pickup voided meanwhile says so, then a new one can go out',
      (tester) async {
        const voided = '这一笔已被作废，请重新登记。';
        final server = await submitDrawn(tester, offline);
        server
          ..replace(dispatch, FakeReply(409, json: errorBody(voided)))
          ..on(
            pickupResult(server.requestId),
            dataReply({'registered': false}),
          );
        await tester.submit();
        expect(tester.widget<AppDialog>(find.byType(AppDialog)).text, voided);
        expect(await stored(), isNull);
        await tester.tap(find.text('知道了'));
        await tester.settle();

        server.replace(dispatch, dataReply({}));
        await tester.submit();
        final ids = [
          for (final request in server.all(dispatch))
            (request.body! as Map<String, dynamic>)['client_request_id'],
        ];
        expect(ids[1], ids[0]);
        expect(ids[2], isNot(ids[0]));
        expect(find.byType(PickupDonePage), findsOneWidget);
      },
    );

    testWidgets('it asks whether the first one landed before believing it', (
      tester,
    ) async {
      final server = await submitDrawn(tester, offline);
      server
        ..replace(dispatch, FakeReply(403, json: errorBody('没有权限')))
        ..on(pickupResult(server.requestId), dataReply({'registered': true}));
      await tester.submit();
      expect(find.byType(AppDialog), findsNothing);
      expect(find.byType(PickupDonePage), findsOneWidget);
      expect(await stored(), isNull);
    });

    testWidgets('when that cannot be answered it is still unknown', (
      tester,
    ) async {
      final server = await submitDrawn(tester, offline);
      server
        ..replace(dispatch, FakeReply(403, json: errorBody('没有权限')))
        ..on(pickupResult(server.requestId), offline);
      await tester.submit();
      expect(tester.note, isNotNull);
      expect(await stored(), isNotNull);
    });
  });

  testWidgets('a phone that cannot store still does not register twice', (
    tester,
  ) async {
    final server = await submitDrawn(tester, offline);
    // 密钥库坏了的手机：写的时候没报错，读出来什么都没有。
    FlutterSecureStorage.setMockInitialValues({});
    server.on(pickupResult(server.requestId), offline);
    await tester.goBack();
    await tester.tap(find.text('登记拉货'));
    await tester.settle();
    expect(find.text('没连上'), findsOneWidget);
    expect(find.byType(QtyRow), findsNothing);
  });

  testWidgets('a start without a session still asks about the stored one', (
    tester,
  ) async {
    // 打开时 me 没问到，工作台却取到了：先问清是谁，再问那一笔。
    final server = await tester.openPickup(
      [pickupTarget()],
      pending: pendingPickup(),
      pendingResult: dataReply({'registered': true}),
      sessionKnown: false,
    );
    expect(find.text('上次那一笔已经登记上了'), findsOneWidget);
    await tester.tap(find.text('知道了'));
    await tester.settle();
    server.on(dispatch, dataReply({}));
    await tester.fill({'坐布': 1});
    await tester.submit();
    expect(find.byType(PickupDonePage), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
