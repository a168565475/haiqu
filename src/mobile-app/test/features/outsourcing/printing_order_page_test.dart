import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';

void main() {
  Future<FakeAdapter> open(WidgetTester tester, [Object? reply]) async {
    final server = signedInServer()
      ..on(printing, reply ?? dataReply(printingDetail()));
    await tester.openOver(server, const PrintingOrderPage('p-0147'));
    return server;
  }

  testWidgets('looks like the drawing', (tester) async {
    await open(tester);
    await tester.settleImages();
    await expectShot(
      tester,
      find.byType(PrintingOrderPage),
      'page_printing_order',
    );
  });

  testWidgets('丝印单 shows 880 已回, 1200 已发 and 还差 320 in red', (tester) async {
    await open(tester);
    final hero = tester.widget<OrderHero>(find.byType(OrderHero));
    expect((hero.done, hero.doneLabel), (880, '已回'));
    expect((hero.outOf, hero.outOfLabel), (1200, '已发'));
    expect((hero.missing, hero.missingLabel), (320, '还差'));
    expect((hero.side, hero.tone), ('超 3 天', 'danger'));

    final table = tester.widget<DetailTable>(find.byType(DetailTable));
    expect(table.columns, ['部位', '已发', '已回', '还差']);
    expect(
      [
        for (final row in table.rows)
          '${row.name} ${row.values} ${row.missing}',
      ],
      ['前幅 [300, 300] 0', '后幅 [300, 300] 0', '侧片 [600, 280] 320'],
    );
  });

  testWidgets('拉货记录 counts them and says who took them where', (tester) async {
    await open(tester);
    final section = tester
        .widgetList<SectionBlock>(find.byType(SectionBlock))
        .last;
    expect((section.title, section.count), ('拉货记录', 2));
    final row = section.children.first as ListRow;
    expect(
      (row.title, row.sub, row.subNumber, row.side),
      ('拉走 580 件', '张伟　送到顺发车缝', 'CF-2612-0093', '12-27'),
    );
  });

  testWidgets('the 登记拉货 button is there only when the server allows it', (
    tester,
  ) async {
    await open(tester);
    expect(find.byType(PrimaryButton), findsOneWidget);
    expect(find.text('登记拉货'), findsOneWidget);
    await open(tester, dataReply(printingDetail(canPickup: false)));
    expect(find.byType(BottomBar), findsNothing);
  });

  testWidgets('a printing order with no pickups has no 拉货记录 block', (
    tester,
  ) async {
    await open(tester, dataReply(printingDetail(pickedUp: false)));
    expect(find.text('裁片'), findsOneWidget);
    expect(find.text('拉货记录'), findsNothing);
  });

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = await open(tester, const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    expect(find.text('丝印单'), findsOneWidget);
    expect(find.byType(OrderHero), findsNothing);
    server.replace(printing, dataReply(printingDetail()));
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('没连上'), findsNothing);
    expect(find.byType(OrderHero), findsOneWidget);
  });

  testWidgets('pulling down reloads', (tester) async {
    final server = await open(tester);
    await tester.fling(find.byType(OrderHero), const Offset(0, 300), 1000);
    await tester.settle();
    await tester.settle();
    expect(server.count(printing), 2);
  });

  testWidgets('登记拉货 opens the form, coming back reloads the order', (
    tester,
  ) async {
    final server = await open(tester);
    server.on(targets, targetsReply([pickupTarget()]));
    await tester.tap(find.text('登记拉货'));
    await tester.settle();
    expect(find.byType(PickupPage), findsOneWidget);
    await tester.goBack();
    expect(find.byType(PrintingOrderPage), findsOneWidget);
    expect(server.count(printing), 2);
  });
}
