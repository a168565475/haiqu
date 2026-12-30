import 'package:erp/app/shell.dart';
import 'package:erp/core/clock.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/list_page.dart';
import 'package:erp/features/outsourcing/module.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';
import '../../support/todo.dart';

void main() {
  /// 外协打开 App，用的是真的登记表。
  Future<FakeAdapter> open(
    WidgetTester tester, {
    Map<String, String> stored = const {},
  }) async {
    final server =
        signedInServer(
            who: person(
              name: '张伟',
              workbench: [
                {
                  'key': 'outsourcing',
                  'title': '外发',
                  'entries': [
                    {'key': 'outsourcing.printing', 'title': '丝印'},
                    {'key': 'outsourcing.sewing', 'title': '车缝'},
                  ],
                },
              ],
            ),
          )
          ..replace(todo, drawnTodo)
          ..on(options, craftsReply)
          ..on(orders, drawnOrders)
          ..on(printing, dataReply(printingDetail()))
          ..on(sewing, dataReply(sewingDetail()))
          ..on(pickupResult('r-1'), dataReply({'registered': true}));
    await tester.openApp(
      server,
      stored: stored,
      overrides: [
        clockProvider.overrideWithValue(() => DateTime(2026, 12, 29, 9)),
      ],
    );
    return server;
  }

  int? craft(WidgetTester tester) =>
      tester.widget<SubTabs>(find.byType(SubTabs)).selected;

  bool onlyOverdue(WidgetTester tester) =>
      tester.widget<ToggleChip>(find.byType(ToggleChip)).on;

  test('the module knows the two entries and the two targets', () {
    expect(outsourcingModule.entries.keys, [
      'outsourcing.printing',
      'outsourcing.sewing',
    ]);
    expect(outsourcingModule.targets.keys, [
      'outsourcing_list',
      'outsourcing_order',
    ]);
  });

  testWidgets('待办 looks like the drawing', (tester) async {
    await open(tester);
    await tester.settleImages();
    await expectShot(tester, find.byType(Shell), 'page_todo_outsourcing');
  });

  testWidgets(
    'the workbench shows 丝印 and 车缝 with their badges and each opens the list '
    'on its craft',
    (tester) async {
      await open(tester);
      await tester.tap(find.text('工作台'));
      await tester.settle();
      expect(
        [
          for (final tile in tester.widgetList<KeyTile>(find.byType(KeyTile)))
            (tile.title, tile.badge),
        ],
        [('丝印', 2), ('车缝', 1)],
      );
      for (final (index, name) in ['丝印', '车缝'].indexed) {
        await tester.tap(find.text(name));
        await tester.settle();
        expect(find.byType(OutsourcingListPage), findsOneWidget);
        expect(craft(tester), index);
        // 点进去不筛。
        expect(onlyOverdue(tester), isFalse);
        await tester.goBack();
      }
    },
  );

  testWidgets('tapping 超期没回 on the board opens the list with 只看超期 ticked', (
    tester,
  ) async {
    await open(tester);
    await tester.tap(find.text('超期没回').first);
    await tester.settle();
    expect(onlyOverdue(tester), isTrue);
    await tester.goBack();
    await tester.tap(find.text('本周到期').first);
    await tester.settle();
    expect(onlyOverdue(tester), isFalse);
  });

  testWidgets('tapping an outsourcing row opens the right kind of order', (
    tester,
  ) async {
    await open(tester);
    await tester.tap(find.textContaining('丝印还差 320'));
    await tester.settle();
    expect(find.byType(PrintingOrderPage), findsOneWidget);
    await tester.goBack();

    await tester.ensureVisible(find.textContaining('车缝还差 600'));
    await tester.pump();
    await tester.tap(find.textContaining('车缝还差 600'));
    await tester.settle();
    expect(find.byType(SewingOrderPage), findsOneWidget);
  });

  testWidgets('交给我的事 rows are shown but do nothing when tapped', (
    tester,
  ) async {
    await open(tester);
    await tester.tap(find.text('催永兴丝印回货'));
    await tester.settle();
    await tester.tap(find.text('交给我的事').first);
    await tester.settle();
    expect(find.byType(TodoPage), findsOneWidget);
    expect(find.byType(AppTabBar), findsOneWidget);
  });

  testWidgets('opening the app asks about a pickup without a result', (
    tester,
  ) async {
    await open(tester, stored: storedRecord(pendingPickup()));
    expect(find.text('上次那一笔已经登记上了'), findsOneWidget);
  });

  testWidgets('an order opened from the list comes back to the list', (
    tester,
  ) async {
    await open(tester);
    await tester.tap(find.text('超期没回').first);
    await tester.settle();
    await tester.tap(find.byType(OrderTicket).first);
    await tester.settle();
    expect(find.byType(PrintingOrderPage), findsOneWidget);
    await tester.goBack();
    expect(find.byType(OutsourcingListPage), findsOneWidget);
    expect(onlyOverdue(tester), isTrue);
  });
}
