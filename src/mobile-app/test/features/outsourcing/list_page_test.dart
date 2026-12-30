import 'dart:async';
import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/features/outsourcing/list_page.dart';
import 'package:erp/features/outsourcing/outsourcing_api.dart';
import 'package:erp/features/outsourcing/search_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';

void main() {
  final search = find.byWidgetPredicate(
    (widget) => widget is AppIcon && widget.name == AppIcons.search,
  );

  FakeAdapter serve([Object list = drawnOrders]) => signedInServer()
    ..on(options, craftsReply)
    ..on(orders, list);

  List<(String, int?)> tabs(WidgetTester tester) => [
    for (final item in tester.widget<SubTabs>(find.byType(SubTabs)).items)
      (item.title, item.count),
  ];

  int? selected(WidgetTester tester) =>
      tester.widget<SubTabs>(find.byType(SubTabs)).selected;

  bool chipOn(WidgetTester tester) =>
      tester.widget<ToggleChip>(find.byType(ToggleChip)).on;

  Finder craftTab(String name) =>
      find.descendant(of: find.byType(SubTabs), matching: find.text(name));

  testWidgets('looks like the drawing', (tester) async {
    await tester.openOver(serve(), const OutsourcingListPage());
    await tester.settleImages();
    await expectShot(
      tester,
      find.byType(OutsourcingListPage),
      'page_outsourcing_list',
    );
  });

  testWidgets('opens on the craft it was told to and shows each craft count', (
    tester,
  ) async {
    await tester.openOver(
      serve(),
      const OutsourcingListPage(initialCode: sewingCode),
    );
    expect(tabs(tester), [('丝印', 6), ('车缝', 4)]);
    expect(selected(tester), 1);
    expect(find.textContaining('露营椅'), findsOneWidget);
    expect(find.textContaining('月亮椅'), findsNothing);
  });

  testWidgets('without being told it opens on the first craft', (tester) async {
    await tester.openOver(serve(), const OutsourcingListPage());
    expect(selected(tester), 0);
    expect(find.byType(OrderTicket), findsNWidgets(6));
    expect(chipOn(tester), isFalse);
  });

  testWidgets('a craft this person cannot see falls back to the first', (
    tester,
  ) async {
    final server = serve()
      ..replace(
        options,
        dataReply({
          'crafts': [
            {
              'id': 'c-print',
              'name': '丝印',
              'outsourcing_code': 'SCREEN_PRINTING',
            },
          ],
        }),
      );
    await tester.openOver(
      server,
      const OutsourcingListPage(initialCode: sewingCode),
    );
    expect(tabs(tester), [('丝印', 6)]);
    expect(selected(tester), 0);
    expect(find.byType(OrderTicket), findsNWidgets(6));
  });

  testWidgets('switching the craft shows its orders from the top', (
    tester,
  ) async {
    await tester.openOver(serve(), const OutsourcingListPage());
    await tester.drag(find.byType(AppPage), const Offset(0, -60));
    await tester.tap(craftTab('车缝'));
    await tester.settle();
    expect(selected(tester), 1);
    expect(find.byType(OrderTicket), findsOneWidget);
    expect(find.textContaining('/ 2400'), findsOneWidget);
  });

  testWidgets('ticking 只看超期 reloads the list and the counts with overdue', (
    tester,
  ) async {
    final server = serve();
    await tester.openOver(server, const OutsourcingListPage());
    await tester.tap(find.text('只看超期'));
    await tester.settle();
    expect(chipOn(tester), isTrue);
    expect(tabs(tester), [('丝印', 2), ('车缝', 1)]);
    expect(find.byType(OrderTicket), findsNWidgets(2));
    expect(server.last(orders).query['overdue'], 'true');

    await tester.tap(find.text('只看超期'));
    await tester.settle();
    expect(tabs(tester), [('丝印', 6), ('车缝', 4)]);
    expect(server.last(orders).query, isNot(contains('overdue')));
  });

  testWidgets('it can open with 只看超期 already ticked', (tester) async {
    await tester.openOver(serve(), const OutsourcingListPage(overdue: true));
    expect(chipOn(tester), isTrue);
    expect(tabs(tester), [('丝印', 2), ('车缝', 1)]);
  });

  group('from 超期没回 on the board', () {
    /// 只有车缝有超期的；[printing] 为真时丝印也有了。
    ReplyTo late({bool Function()? printing}) => (request) {
      final has =
          request.query['craft_id'] == 'c-sew' || (printing?.call() ?? false);
      return pageReply([if (has) sewingRow(overdue: 2)]);
    };

    testWidgets('it opens on the first craft that has overdue orders', (
      tester,
    ) async {
      await tester.openOver(
        serve(late()),
        const OutsourcingListPage(overdue: true),
      );
      expect(tabs(tester), [('丝印', 0), ('车缝', 1)]);
      expect(selected(tester), 1);
      expect(chipOn(tester), isTrue);
      expect(find.byType(OrderTicket), findsOneWidget);
    });

    testWidgets('when printing has some it stays on printing', (tester) async {
      await tester.openOver(serve(), const OutsourcingListPage(overdue: true));
      expect(tabs(tester), [('丝印', 2), ('车缝', 1)]);
      expect(selected(tester), 0);
    });

    testWidgets('when none has any it is the first craft', (tester) async {
      await tester.openOver(
        serve(pageReply([])),
        const OutsourcingListPage(overdue: true),
      );
      expect(selected(tester), 0);
      expect(find.text('没有超期的'), findsOneWidget);
    });

    testWidgets('no craft is underlined before it is known which', (
      tester,
    ) async {
      final answer = Completer<Object>();
      await tester.openOver(
        serve(answer.future),
        const OutsourcingListPage(overdue: true),
      );
      expect(selected(tester), isNull);
      // 等不及先点了的，听他的。
      await tester.tap(craftTab('丝印'));
      await tester.pump();
      answer.complete(pageReply([]));
      await tester.settle();
      expect(selected(tester), 0);
    });

    testWidgets('it does not jump to another craft later', (tester) async {
      var printing = false;
      await tester.openOver(
        serve(late(printing: () => printing)),
        const OutsourcingListPage(overdue: true),
      );
      printing = true;
      await tester.tap(find.byType(OrderTicket));
      await tester.settle();
      await tester.goBack();
      expect(tabs(tester), [('丝印', 1), ('车缝', 1)]);
      expect(selected(tester), 1);
    });
  });

  testWidgets('an answer that comes late does not undo a newer one', (
    tester,
  ) async {
    final late = Completer<Object>();
    var asked = 0;
    final server = serve((SentRequest request) {
      if (request.query['overdue'] == 'true') return late.future;
      asked++;
      return drawnOrders(request);
    });
    await tester.openOver(server, const OutsourcingListPage());
    await tester.tap(find.text('只看超期'));
    await tester.pump();
    await tester.tap(find.text('只看超期'));
    await tester.settle();
    expect(asked, 4);
    late.complete(pageReply([]));
    await tester.settle();
    expect(tabs(tester), [('丝印', 6), ('车缝', 4)]);
  });

  testWidgets(
    'an overdue order shows the red plate, another shows its due date',
    (tester) async {
      await tester.openOver(serve(), const OutsourcingListPage());
      final tickets = tester
          .widgetList<OrderTicket>(find.byType(OrderTicket))
          .toList();
      expect((tickets[0].side, tickets[0].tone), ('超 3 天', 'danger'));
      expect((tickets[2].side, tickets[2].tone), ('12-30 交', ''));
      expect(tickets[1].factories, '永兴丝印、宏达印花');
    },
  );

  testWidgets('an order without a due date shows none', (tester) async {
    await tester.openOver(
      serve(
        pageReply([
          {...printingRow(overdue: 0), 'delivery_date': null},
        ]),
      ),
      const OutsourcingListPage(),
    );
    expect(tester.widget<OrderTicket>(find.byType(OrderTicket)).side, '');
  });

  testWidgets('tapping a printing order opens 丝印单, a sewing order opens 车缝单', (
    tester,
  ) async {
    await tester.openOver(serve(), const OutsourcingListPage());
    await tester.tap(find.byType(OrderTicket).first);
    await tester.settle();
    expect(find.text('单子 CUT_PIECE_PRINTING p-0147'), findsOneWidget);
    await tester.goBack();

    await tester.tap(craftTab('车缝'));
    await tester.settle();
    await tester.tap(find.byType(OrderTicket));
    await tester.settle();
    expect(find.text('单子 TUBE s-0158'), findsOneWidget);
  });

  testWidgets('a printing order of sewn parts opens the way the server says', (
    tester,
  ) async {
    // 拿部位去印的单不是裁片丝印单，丝印单那个接口里没有它。
    final row = printingRow();
    (row['plan_summary']! as Map<String, Object?>)
      ..remove('receivable_quantity')
      ..remove('transferred_quantity')
      ..['quantity_totals'] = [
        {'unit': '件', 'dispatched_quantity': '1200'},
      ];
    await tester.openOver(
      serve(
        pageReply([
          {...row, 'detail_access': 'TUBE'},
        ]),
      ),
      const OutsourcingListPage(),
    );
    await tester.tap(find.byType(OrderTicket));
    await tester.settle();
    expect(find.text('单子 TUBE p-0147'), findsOneWidget);
  });

  testWidgets('a printing order opens 丝印单 also for an administrator', (
    tester,
  ) async {
    // 超级管理员看丝印单，接口给的 detail_access 是 TUBE。
    await tester.openOver(
      serve(
        pageReply([
          {...printingRow(), 'detail_access': 'TUBE'},
        ]),
      ),
      const OutsourcingListPage(),
    );
    await tester.tap(find.byType(OrderTicket));
    await tester.settle();
    expect(find.text('单子 CUT_PIECE_PRINTING p-0147'), findsOneWidget);
  });

  group('more pages', () {
    /// 丝印 30 张，一页 20；车缝没有。
    Object paged(SentRequest request) {
      if (request.query['craft_id'] != 'c-print') return pageReply([]);
      final page = int.parse(request.query['page']!);
      return pageReply(
        [
          for (var i = 20 * (page - 1); i < (page == 1 ? 20 : 30); i++)
            printingRow(id: 'p-$i', task: 'SC-2612-${1000 + i}'),
        ],
        total: 30,
        page: page,
        pages: 2,
      );
    }

    int pages(FakeAdapter server, int page) => server
        .all(orders)
        .where(
          (request) =>
              request.query['craft_id'] == 'c-print' &&
              request.query['page'] == '$page',
        )
        .length;

    testWidgets('reaching the end loads the next page once', (tester) async {
      final server = serve(paged);
      await tester.openOver(server, const OutsourcingListPage());
      expect(find.byType(OrderTicket), findsNWidgets(20));
      expect(pages(server, 2), 0);

      await tester.fling(find.byType(AppPage), const Offset(0, -3000), 8000);
      await tester.settle();
      await tester.settle();
      expect(find.byType(OrderTicket), findsNWidgets(30));
      expect(pages(server, 2), 1);

      await tester.fling(find.byType(AppPage), const Offset(0, -3000), 8000);
      await tester.settle();
      expect(pages(server, 2), 1);
      expect(pages(server, 3), 0);
    });

    testWidgets('a page of the old list does not replace the fresh one', (
      tester,
    ) async {
      final late = Completer<Object>();
      var fresh = false;
      final server = serve((SentRequest request) {
        if (request.query['craft_id'] != 'c-print') return pageReply([]);
        if (request.query['page'] == '2') return late.future;
        return pageReply(
          [
            for (var i = 0; i < 20; i++)
              printingRow(id: 'p-$i', transferred: fresh ? 900 : 580),
          ],
          total: 40,
          pages: 2,
        );
      });
      await tester.openOver(server, const OutsourcingListPage());
      final controller = tester.widget<AppPage>(find.byType(AppPage));
      fresh = true;
      // 重取刚开始就滑到底：下一页接在旧的后面，却比重取的晚回来。
      unawaited(controller.onRefresh!());
      controller.onNearEnd!();
      await tester.settle();
      expect(find.text('1200'), findsNWidgets(20));
      late.complete(pageReply([], total: 40, page: 2, pages: 2));
      await tester.settle();
      expect(find.text('1200'), findsNWidgets(20));
      expect(find.text('880'), findsNothing);
    });

    testWidgets('coming back keeps as many orders as were loaded', (
      tester,
    ) async {
      await tester.openOver(serve(paged), const OutsourcingListPage());
      await tester.fling(find.byType(AppPage), const Offset(0, -3000), 8000);
      await tester.settle();
      await tester.settle();
      await tester.tap(find.byType(OrderTicket).at(26), warnIfMissed: false);
      await tester.settle();
      await tester.goBack();
      expect(find.byType(OrderTicket), findsNWidgets(30));
    });
  });

  testWidgets('no orders shows 没有外发单; with the chip on, 没有超期的', (tester) async {
    await tester.openOver(serve(pageReply([])), const OutsourcingListPage());
    expect(find.text('没有外发单'), findsOneWidget);
    await tester.tap(find.text('只看超期'));
    await tester.settle();
    expect(find.text('没有超期的'), findsOneWidget);
    expect(find.text('没有外发单'), findsNothing);
  });

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = serve()..replace(options, const SocketException('断网'));
    await tester.openOver(server, const OutsourcingListPage());
    expect(find.text('没连上'), findsOneWidget);
    expect(find.text('没有外发单'), findsNothing);

    server.replace(options, craftsReply);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('没连上'), findsNothing);
    expect(find.byType(OrderTicket), findsNWidgets(6));
  });

  testWidgets('a list that failed to load keeps the tabs', (tester) async {
    final server = serve()..replace(orders, const SocketException('断网'));
    await tester.openOver(server, const OutsourcingListPage());
    expect(find.text('没连上'), findsOneWidget);
    expect(tabs(tester), [('丝印', null), ('车缝', null)]);
  });

  testWidgets('an answer that makes no sense also reads 没连上', (tester) async {
    await tester.openOver(serve(dataReply(null)), const OutsourcingListPage());
    expect(find.text('没连上'), findsOneWidget);
  });

  testWidgets('coming back to the list reloads it', (tester) async {
    final server = serve();
    await tester.openOver(server, const OutsourcingListPage());
    expect(server.count(orders), 2);
    await tester.tap(find.byType(OrderTicket).first);
    await tester.settle();
    server.replace(orders, pageReply([printingRow(transferred: 900)]));
    await tester.goBack();
    expect(find.text('1200'), findsOneWidget);
    expect(server.count(orders), 4);
  });

  testWidgets('pulling down reloads', (tester) async {
    final server = serve();
    await tester.openOver(server, const OutsourcingListPage());
    await tester.fling(find.byType(AppPage), const Offset(0, 300), 1000);
    await tester.settle();
    await tester.settle();
    expect(server.count(orders), 4);
  });

  testWidgets('the magnifier opens the search', (tester) async {
    await tester.openOver(serve(), const OutsourcingListPage());
    await tester.tap(search);
    await tester.settle();
    expect(find.byType(OutsourcingSearchPage), findsOneWidget);
  });
}
