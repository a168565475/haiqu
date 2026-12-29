import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/search_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';

void main() {
  final input = find.byType(EditableText);

  Future<FakeAdapter> open(
    WidgetTester tester, [
    Object reply = drawnOrders,
  ]) async {
    final server = signedInServer()..on(orders, reply);
    await tester.openOver(server, const OutsourcingSearchPage());
    return server;
  }

  Future<void> type(WidgetTester tester, String text) async {
    await tester.enterText(input, text);
    await tester.settle();
  }

  List<String?> groups(WidgetTester tester) => [
    for (final list in tester.widgetList<TicketList>(find.byType(TicketList)))
      list.title,
  ];

  testWidgets('the input has the focus and nothing is searched yet', (
    tester,
  ) async {
    final server = await open(tester);
    expect(tester.testTextInput.isVisible, isTrue);
    expect(find.text('任务单号、产品、颜色'), findsOneWidget);
    expect(server.count(orders), 0);
    expect(find.byType(OrderTicket), findsNothing);
    expect(find.text('没有搜到'), findsNothing);
  });

  testWidgets('search waits for a pause, then groups results by craft', (
    tester,
  ) async {
    final server = await open(tester);
    for (final text in ['0', '01', '015', '0158']) {
      await tester.enterText(input, text);
      await tester.pump(const Duration(milliseconds: 200));
    }
    expect(server.count(orders), 0);
    await tester.settle();
    expect(server.count(orders), 1);
    expect(server.last(orders).query['search'], '0158');
    expect(groups(tester), ['丝印', '车缝']);
    expect(find.byType(OrderTicket), findsNWidgets(2));
    await tester.settleImages();
    await expectShot(
      tester,
      find.byType(OutsourcingSearchPage),
      'page_outsourcing_search',
    );
  });

  testWidgets('a craft without a result has no heading', (tester) async {
    await open(tester, pageReply([sewingRow()]));
    await type(tester, '0158');
    expect(groups(tester), ['车缝']);
  });

  testWidgets('orders of other crafts are left out', (tester) async {
    final server = await open(tester);
    final spraying = {
      ...sewingRow(id: 'x'),
      'craft': {
        'id': 'c-spray',
        'name': '喷塑',
        'outsourcing_code': 'POWDER_COATING',
      },
    };
    server
      ..replace(orders, pageReply([spraying], total: 21, pages: 2))
      ..on(orders, pageReply([sewingRow()], total: 21, page: 2, pages: 2));
    await type(tester, '0158');
    // 第一页全是别的工艺，接着取下一页，不能说没有搜到。
    expect(groups(tester), ['车缝']);
    expect(find.byType(OrderTicket), findsOneWidget);
  });

  testWidgets('results hidden behind other crafts are still fetched', (
    tester,
  ) async {
    // 第一页 20 张里只有 1 张是车缝，太短滑不动，得自己接着取。
    Map<String, Object?> spraying(int i) => {
      ...sewingRow(id: 'x-$i'),
      'craft': {
        'id': 'c-spray',
        'name': '喷塑',
        'outsourcing_code': 'POWDER_COATING',
      },
    };
    await open(tester, (SentRequest request) {
      final page = int.parse(request.query['page']!);
      return pageReply(
        page == 1
            ? [sewingRow(), for (var i = 0; i < 19; i++) spraying(i)]
            : [for (var i = 0; i < 5; i++) sewingRow(id: 's-$i')],
        total: 25,
        page: page,
        pages: 2,
      );
    });
    await type(tester, '椅');
    expect(find.byType(OrderTicket), findsNWidgets(6));
  });

  testWidgets('a finished order found by search says 已结束 where the date goes', (
    tester,
  ) async {
    await open(
      tester,
      pageReply([
        printingRow(status: 'COMPLETED', overdue: 0),
        printingRow(id: 'p-2', status: 'CANCELLED', overdue: 0),
      ]),
    );
    await type(tester, '月亮椅');
    expect(
      [
        for (final ticket in tester.widgetList<OrderTicket>(
          find.byType(OrderTicket),
        ))
          (ticket.side, ticket.tone),
      ],
      [('已结束', ''), ('已取消', '')],
    );
  });

  testWidgets('nothing found reads 没有搜到', (tester) async {
    await open(tester, pageReply([]));
    await type(tester, '9999');
    expect(find.text('没有搜到'), findsOneWidget);
  });

  testWidgets('emptying the box clears the results without searching', (
    tester,
  ) async {
    final server = await open(tester);
    await type(tester, '0158');
    await type(tester, '');
    expect(find.byType(OrderTicket), findsNothing);
    expect(find.text('没有搜到'), findsNothing);
    await type(tester, '  ');
    expect(server.count(orders), 1);
  });

  testWidgets('a failed search shows 没连上 and 再试一次 searches again', (
    tester,
  ) async {
    final server = await open(tester, const SocketException('断网'));
    await type(tester, '0158');
    expect(find.text('没连上'), findsOneWidget);
    server.replace(orders, drawnOrders);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.byType(OrderTicket), findsNWidgets(2));
  });

  testWidgets('tapping a result opens it, coming back searches again', (
    tester,
  ) async {
    final server = await open(tester);
    await type(tester, '0158');
    await tester.tap(find.byType(OrderTicket).first);
    await tester.settle();
    expect(find.text('单子 CUT_PIECE_PRINTING p-0158'), findsOneWidget);
    await tester.goBack();
    // 键盘不再弹出来挡住结果。
    expect(tester.testTextInput.isVisible, isFalse);
    expect(server.count(orders), 2);
    expect(find.byType(OrderTicket), findsNWidgets(2));
  });
}
