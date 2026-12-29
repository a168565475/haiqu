import 'dart:async';
import 'dart:io';

import 'package:erp/app/feature_registry.dart';
import 'package:erp/app/routes.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pending_pickup.dart';
import 'package:erp/features/outsourcing/pickup_done_page.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/features.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';
import '../../support/todo.dart';

const offline = SocketException('断网');

void main() {
  final store = PendingPickupStore();

  test(
    'the store keeps one pending pickup across restarts and clears it',
    () async {
      TestWidgetsFlutterBinding.ensureInitialized();
      FlutterSecureStorage.setMockInitialValues({});
      expect(await store.read(), isNull);
      await store.write(pendingPickup(person: '3'));
      await store.write(pendingPickup());
      final read = (await PendingPickupStore().read())!;
      expect(read.toJson(), pendingPickup().toJson());
      expect(read.draft.toBody(), pendingPickup().draft.toBody());
      // 只删说的那一笔：后来又存了一笔的，不能被上一笔的结果删掉。
      await store.clear('别的编号');
      expect(await store.read(), isNotNull);
      await store.clear('r-1');
      expect(await store.read(), isNull);
      expect(await PendingPickupStore().read(), isNull);
    },
  );

  test('a damaged record counts as none', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    for (final damaged in ['', '{', '[]', '{"person": 7}']) {
      FlutterSecureStorage.setMockInitialValues({'pending_pickup': damaged});
      expect(await store.read(), isNull);
    }
  });

  /// 打开 App，手机上存着 [pending]，问结果得到 [result]。
  Future<FakeAdapter> open(
    WidgetTester tester,
    Object result, {
    PendingPickup? pending,
  }) async {
    final server = signedInServer()
      ..on(printing, dataReply(printingDetail()))
      ..replace(todo, drawnTodo)
      ..on(pickupResult('r-1'), result);
    await tester.openApp(
      server,
      stored: storedPickup(pending ?? pendingPickup()),
      overrides: [
        clockProvider.overrideWithValue(() => DateTime(2026, 12, 29, 9)),
        withModules([
          fakeModule(kinds: ['outsourcing_list', 'outsourcing_order']),
          const FeatureModule(id: 'pickup', onShellReady: resolvePendingPickup),
        ]),
      ],
    );
    return server;
  }

  AppDialog dialog(WidgetTester tester) =>
      tester.widget<AppDialog>(find.byType(AppDialog));

  testWidgets('with nothing stored nothing is asked', (tester) async {
    final server = signedInServer();
    await tester.openApp(
      server,
      overrides: [
        withModules([
          const FeatureModule(id: 'pickup', onShellReady: resolvePendingPickup),
        ]),
      ],
    );
    expect(find.byType(AppDialog), findsNothing);
    expect(server.log.where((request) => request.contains('pickup')), isEmpty);
  });

  testWidgets(
    'on opening the app a pending pickup that landed says 上次那一笔已经登记上了',
    (tester) async {
      await open(tester, dataReply({'registered': true}));
      expect(dialog(tester).title, '上次那一笔已经登记上了');
      expect(dialog(tester).strong, '露营椅 卡其　拉走 1000 件');
      expect(dialog(tester).text, '永兴丝印 送到 顺发车缝　12-29');
      expect((dialog(tester).accept, dialog(tester).reject), ('知道了', null));
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read(), isNull);
    },
  );

  testWidgets('one that did not land looks like the drawing', (tester) async {
    await open(tester, dataReply({'registered': false}));
    await tester.settleImages();
    await expectShot(tester, screen, 'page_todo_pending_pickup');
  });

  testWidgets(
    'one that did not land offers 不登记了 and 再登记一次; the latter resends the '
    'stored body',
    (tester) async {
      final server = await open(tester, dataReply({'registered': false}));
      server.on(dispatch, dataReply({}));
      expect(dialog(tester).title, '上次那一笔没登记上');
      expect(dialog(tester).reject, '不登记了');
      await tester.tap(find.text('再登记一次'));
      await tester.settle();

      final sent = server.last(dispatch);
      expect(sent.body, pendingPickup().draft.toBody());
      expect(sent.headers['If-Match'], '"s-0101-v3"');
      expect(await store.read(), isNull);
      expect(find.byType(PickupDonePage), findsOneWidget);

      // 完成回丝印单，再返回才是待办。
      await tester.tap(find.text('完成'));
      await tester.settle();
      expect(find.byType(PrintingOrderPage), findsOneWidget);
      await tester.goBack();
      expect(find.byType(TodoPage), findsOneWidget);
    },
  );

  testWidgets('不登记了 forgets it', (tester) async {
    final server = await open(tester, dataReply({'registered': false}));
    await tester.tap(find.text('不登记了'));
    await tester.settle();
    expect(find.byType(AppDialog), findsNothing);
    expect(await store.read(), isNull);
    expect(server.count(dispatch), 0);
  });

  testWidgets('without an answer again it stays stored and nothing is shown', (
    tester,
  ) async {
    final server = await open(tester, dataReply({'registered': false}));
    server.on(dispatch, offline);
    await tester.tap(find.text('再登记一次'));
    await tester.settle();
    expect(find.byType(AppDialog), findsNothing);
    expect(find.byType(TodoPage), findsOneWidget);
    expect(await store.read(), isNotNull);
  });

  testWidgets('a refusal says why and forgets it', (tester) async {
    final server = await open(tester, dataReply({'registered': false}));
    server.on(dispatch, FakeReply(409, json: errorBody('不够拉了。')));
    await tester.tap(find.text('再登记一次'));
    await tester.settle();
    expect((dialog(tester).title, dialog(tester).text), ('没登记上', '不够拉了。'));
    await tester.tap(find.text('知道了'));
    await tester.settle();
    expect(find.byType(AppDialog), findsNothing);
    expect(await store.read(), isNull);
  });

  testWidgets(
    'if the check itself cannot connect nothing is shown and the pickup stays '
    'stored',
    (tester) async {
      final server = await open(tester, offline);
      expect(server.count(pickupResult('r-1')), 1);
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read(), isNotNull);
    },
  );

  testWidgets('the form waits for the question asked on opening the app', (
    tester,
  ) async {
    final answer = Completer<Object>();
    final server = await open(tester, answer.future);
    server.on(targets, targetsReply([pickupTarget()]));
    tester
        .element(find.byType(TodoPage))
        .openPage(const PickupPage(printingOrderId: 'p-0147'))
        .ignore();
    await tester.settle();
    expect(server.count(pickupResult('r-1')), 1);
    expect(find.byType(QtyRow), findsNothing);

    answer.complete(dataReply({'registered': false}));
    await tester.settle();
    expect(find.byType(AppDialog), findsOneWidget);
    await tester.tap(find.text('不登记了'));
    await tester.settle();
    expect(find.byType(AppDialog), findsNothing);
    expect(find.byType(QtyRow), findsNWidgets(4));
    expect(server.count(pickupResult('r-1')), 1);
  });

  testWidgets(
    'another person signed in is not asked about it and it stays stored',
    (tester) async {
      final server = await open(
        tester,
        dataReply({'registered': false}),
        pending: pendingPickup(person: '8'),
      );
      expect(server.count(pickupResult('r-1')), 0);
      expect(find.byType(AppDialog), findsNothing);
      expect((await store.read())?.person, '8');
    },
  );
}
