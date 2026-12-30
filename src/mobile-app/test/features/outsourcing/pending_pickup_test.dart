import 'dart:async';
import 'dart:io';

import 'package:erp/app/feature_registry.dart';
import 'package:erp/app/routes.dart';
import 'package:erp/core/clock.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pending_record.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:erp/features/outsourcing/record_done_page.dart';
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
  late PendingRecordStore store;

  setUp(() {
    TestWidgetsFlutterBinding.ensureInitialized();
    FlutterSecureStorage.setMockInitialValues({});
    store = PendingRecordStore();
  });

  test(
    'the store keeps a pending pickup across restarts and clears it',
    () async {
      expect(await store.read('7'), isNull);
      await store.write(pendingPickup());
      final read = (await PendingRecordStore().read('7'))!;
      expect(read.toJson(), pendingPickup().toJson());
      expect(read.draft.toBody(), pendingPickup().draft.toBody());
      // 只删说的那一笔：后来又存了一笔的，不能被上一笔的结果删掉。
      await store.clear(pendingPickup(requestId: '别的编号'));
      expect(await store.read('7'), isNotNull);
      await store.clear(pendingPickup());
      expect(await store.read('7'), isNull);
      expect(await PendingRecordStore().read('7'), isNull);
    },
  );

  test(
    'one stored by the version that only knew pickups still reads',
    () async {
      // 第 2 步的 App 存下来的原样。
      FlutterSecureStorage.setMockInitialValues({
        'pending_pickup:7':
            '{"person":"7","printing_order_id":"p-0147","draft":{'
            '"request_id":"r-1","plan_id":"s-0101","etag":"\\"s-0101-v3\\"",'
            '"merged":false,"date":"2026-12-29","remark":"",'
            '"quantities":{"c-1":800,"c-2":200},'
            '"print_line_ids":{"c-1":"l-1","c-2":"l-2"}},"summary":{'
            '"product_name":"露营椅","color_name":"卡其",'
            '"task_number":"SC-2612-0158","from_factory":"永兴丝印",'
            '"to_factories":"顺发车缝","order_number":"CF-2612-0101",'
            '"unit":"件","date":"2026-12-29","total":1000,"lines":['
            '{"name":"坐布","quantity":800},{"name":"扶手套","quantity":200}]}}',
      });
      final read = (await store.read('7'))!;
      expect(read.toJson(), pendingPickup().toJson());
      expect(read.draft.toBody(), pendingPickup().draft.toBody());
    },
  );

  test('everybody has their own', () async {
    await store.write(pendingPickup());
    await store.write(pendingPickup(person: '8', requestId: 'r-8'));
    for (final phone in [store, PendingRecordStore()]) {
      expect((await phone.read('7'))?.draft.requestId, 'r-1');
      expect((await phone.read('8'))?.draft.requestId, 'r-8');
      expect(await phone.read('9'), isNull);
    }
    await store.clear(pendingPickup(person: '8', requestId: 'r-8'));
    expect(await store.read('8'), isNull);
    expect(await store.read('7'), isNotNull);
  });

  test('a damaged record counts as none', () async {
    for (final damaged in ['', '{', '[]', '{"person": 7}']) {
      FlutterSecureStorage.setMockInitialValues({'pending_pickup:7': damaged});
      expect(await store.read('7'), isNull);
    }
  });

  /// 打开 App，手机上存着 [pending]，问结果得到 [result]。
  Future<FakeAdapter> open(
    WidgetTester tester,
    Object result, {
    PendingRecord? pending,
  }) async {
    final server = signedInServer()
      ..on(printing, dataReply(printingDetail()))
      ..replace(todo, drawnTodo)
      ..on(pickupResult('r-1'), result);
    await tester.openApp(
      server,
      stored: storedRecord(pending ?? pendingPickup()),
      overrides: [
        clockProvider.overrideWithValue(() => DateTime(2026, 12, 29, 9)),
        withModules([
          fakeModule(kinds: ['outsourcing_list', 'outsourcing_order']),
          const FeatureModule(id: 'pickup', onShellReady: resolvePending),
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
          const FeatureModule(id: 'pickup', onShellReady: resolvePending),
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
      expect(await store.read('7'), isNull);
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
      expect(await store.read('7'), isNull);
      expect(find.byType(RecordDonePage), findsOneWidget);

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
    expect(await store.read('7'), isNull);
    expect(server.count(dispatch), 0);
  });

  group('no answer again', () {
    const red = '没收到结果，再按一次不会登记重复';

    /// 打开 App，弹出来以后按“再登记一次”，又没收到结果。
    Future<FakeAdapter> again(WidgetTester tester) async {
      final server = await open(tester, dataReply({'registered': false}));
      server.on(dispatch, offline);
      await tester.tap(find.text('再登记一次'));
      await tester.settle();
      return server;
    }

    testWidgets(
      'the dialog stays with the red line, and can be pressed again',
      (tester) async {
        final server = await again(tester);
        expect(dialog(tester).title, '上次那一笔没登记上');
        expect(dialog(tester).note, red);
        expect(await store.read('7'), isNotNull);
        await tester.settleImages();
        await expectShot(tester, screen, 'page_todo_pending_pickup_unknown');

        server.replace(dispatch, dataReply({}));
        await tester.tap(find.text('再登记一次'));
        await tester.settle();
        expect(find.byType(AppDialog), findsNothing);
        expect(find.byType(RecordDonePage), findsOneWidget);
        final bodies = [for (final sent in server.all(dispatch)) sent.body];
        expect(bodies, [
          pendingPickup().draft.toBody(),
          pendingPickup().draft.toBody(),
        ]);
        expect(await store.read('7'), isNull);
      },
    );

    testWidgets('neither button works while it is on its way', (tester) async {
      final server = await open(tester, dataReply({'registered': false}));
      final answer = Completer<Object>();
      server.on(dispatch, answer.future);
      await tester.tap(find.text('再登记一次'));
      await tester.pump();
      await tester.tap(find.text('再登记一次'), warnIfMissed: false);
      await tester.tap(find.text('不登记了'), warnIfMissed: false);
      await tester.settle();
      expect(server.count(dispatch), 1);
      expect(find.byType(AppDialog), findsOneWidget);
      answer.complete(dataReply({}));
      await tester.settle();
      expect(find.byType(RecordDonePage), findsOneWidget);
    });

    testWidgets('不登记了 forgets it when it really did not land', (tester) async {
      await again(tester);
      await tester.tap(find.text('不登记了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read('7'), isNull);
    });

    testWidgets('不登记了 says so when it had landed after all', (tester) async {
      final server = await again(tester);
      server.replace(pickupResult('r-1'), dataReply({'registered': true}));
      await tester.tap(find.text('不登记了'));
      await tester.settle();
      expect(dialog(tester).title, '上次那一笔已经登记上了');
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read('7'), isNull);
    });

    testWidgets('不登记了 without a connection keeps it for the next time', (
      tester,
    ) async {
      final server = await again(tester);
      server.replace(pickupResult('r-1'), offline);
      await tester.tap(find.text('不登记了'));
      await tester.settle();
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read('7'), isNotNull);
    });
  });

  testWidgets('a pickup voided meanwhile says so and is forgotten', (
    tester,
  ) async {
    const voided = '这一笔已被作废，请重新登记。';
    final server = await open(tester, dataReply({'registered': false}));
    server.on(dispatch, FakeReply(409, json: errorBody(voided)));
    await tester.tap(find.text('再登记一次'));
    await tester.settle();
    expect((dialog(tester).title, dialog(tester).text), ('没登记上', voided));
    expect(dialog(tester).reject, isNull);
    await tester.tap(find.text('知道了'));
    await tester.settle();
    expect(find.byType(AppDialog), findsNothing);
    expect(await store.read('7'), isNull);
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
    expect(await store.read('7'), isNull);
  });

  testWidgets(
    'if the check itself cannot connect nothing is shown and the pickup stays '
    'stored',
    (tester) async {
      final server = await open(tester, offline);
      expect(server.count(pickupResult('r-1')), 1);
      expect(find.byType(AppDialog), findsNothing);
      expect(await store.read('7'), isNotNull);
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
      expect(await store.read('8'), isNotNull);
    },
  );
}
