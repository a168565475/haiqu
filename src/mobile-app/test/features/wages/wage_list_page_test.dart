import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/wages/wage_card_page.dart';
import 'package:erp/features/wages/wage_list_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/phone.dart';
import '../../support/wages.dart';

void main() {
  Future<FakeAdapter> open(WidgetTester tester, [Object? reply]) async {
    final server = signedInServer()..on(wageInbox, reply ?? inboxReply());
    await tester.openOver(server, const WageListPage());
    return server;
  }

  List<PriceRow> rows(WidgetTester tester) =>
      tester.widgetList<PriceRow>(find.byType(PriceRow)).toList();

  testWidgets('looks like the drawing', (tester) async {
    await open(tester);
    await tester.settleImages();
    await expectShot(tester, find.byType(WageListPage), 'page_wage_list');
  });

  testWidgets('a row says what, whose, when and how much', (tester) async {
    await open(tester);
    expect(
      [
        for (final row in rows(tester))
          (row.title, row.soft, row.number, row.sub, row.price, row.mark),
      ],
      [
        ('月亮椅', '车缝', 'SC-2612-0147', '李娜　12-28', '4.65', ''),
        ('露营椅', '裁剪', 'SC-2612-0158', '赵敏　12-28', '1.30', ''),
        ('折叠椅', '金工', 'SC-2612-0152', '周涛　12-29', '6.20', '改工价'),
        ('沙滩椅', '车缝', 'SC-2612-0155', '李娜　12-29', '5.10', ''),
        ('折叠桌布套', '车缝', 'SC-2612-0161', '李娜　12-30', '2.40', ''),
      ],
    );
  });

  testWidgets('with nothing waiting it says so', (tester) async {
    await open(tester, inboxReply([]));
    expect(find.text('没有待批的工价'), findsOneWidget);
    expect(find.byType(PriceRow), findsNothing);
  });

  testWidgets('a row opens that wage; coming back loads the list again', (
    tester,
  ) async {
    final server = await open(tester);
    server
      ..on(wageCard, cardReply())
      ..replace(wageInbox, inboxReply(drawnWages.sublist(1)));
    await tester.tap(find.textContaining('月亮椅'));
    await tester.settle();
    expect(find.byType(WageCardPage), findsOneWidget);
    await tester.goBack();
    expect(find.byType(WageListPage), findsOneWidget);
    expect(server.count(wageInbox), 2);
    expect(rows(tester).length, 4);
  });

  testWidgets('pulling down loads it again', (tester) async {
    final server = await open(tester);
    server.replace(wageInbox, inboxReply([]));
    await tester.fling(find.byType(PriceRow).first, const Offset(0, 300), 1000);
    await tester.settle();
    await tester.settle();
    expect(find.text('没有待批的工价'), findsOneWidget);
  });

  testWidgets('without a connection it says so and can try again', (
    tester,
  ) async {
    final server = await open(tester, const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    server.replace(wageInbox, inboxReply());
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(rows(tester).length, 5);
  });

  testWidgets('a very long name still fits', (tester) async {
    await open(
      tester,
      inboxReply([wageRow(product: '露营椅、折叠桌布套、沙滩椅、月亮椅、折叠椅、收纳袋', change: true)]),
    );
    tester.view.physicalSize = const Size(360 * 2, 640 * 2);
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.settle();
    expect(tester.takeException(), isNull);
    expect(tester.getSize(find.byType(PriceRow)).height, lessThan(100));
  });
}
