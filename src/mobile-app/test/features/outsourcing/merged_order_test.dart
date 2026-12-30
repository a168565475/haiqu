import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/list_page.dart';
import 'package:erp/features/outsourcing/order_detail.dart';
import 'package:erp/features/outsourcing/outsourcing_api.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

void main() {
  OrderHero hero(WidgetTester tester) =>
      tester.widget<OrderHero>(find.byType(OrderHero));

  List<OrderTicket> tickets(WidgetTester tester) =>
      tester.widgetList<OrderTicket>(find.byType(OrderTicket)).toList();

  testWidgets('a merged order in the list looks right', (tester) async {
    final server = signedInServer()
      ..on(options, craftsReply)
      ..on(
        orders,
        pageReply([
          mergedRow(
            sewingRow(planned: 4400, received: 2400, overdue: 1),
            sewingShades,
          ),
          sewingRow(
            id: 's-9',
            task: 'SC-2612-0163',
            product: '月亮椅',
            color: '黑',
            factories: ['顺发车缝'],
            planned: 1800,
            received: 1800,
          ),
        ]),
      );
    await tester.openOver(
      server,
      const OutsourcingListPage(initialCode: sewingCode),
    );
    expect(
      (tickets(tester).first.name, tickets(tester).first.soft),
      ('露营椅', '3 色'),
    );
    await tester.settleImages();
    await expectShot(
      tester,
      find.byType(OutsourcingListPage),
      'page_outsourcing_list_merged',
    );
  });

  group('车缝单', () {
    Future<FakeAdapter> open(
      WidgetTester tester, {
      List<Shade>? shades,
      String id = 's-1',
    }) async {
      final server = signedInServer()..onShades(shades ?? sewingShades);
      await tester.openOver(server, SewingOrderPage(id));
      return server;
    }

    testWidgets('looks right', (tester) async {
      await open(tester);
      await tester.settleImages();
      await expectShot(
        tester,
        find.byType(SewingOrderPage),
        'page_sewing_order_merged',
      );
    });

    testWidgets('shows the whole order and one ticket for each colour', (
      tester,
    ) async {
      await open(tester);
      final head = hero(tester);
      expect((head.name, head.soft), ('露营椅', '3 色'));
      expect((head.done, head.outOf, head.missing), (2400, 4400, 2000));
      expect((head.factories, head.side), ('顺发车缝、陈师傅', '超 1 天'));

      expect(find.text('颜色'), findsOneWidget);
      expect(
        [
          for (final ticket in tickets(tester))
            '${ticket.name}|${ticket.soft}|${ticket.number}|'
                '${ticket.factories}|${ticket.done}/${ticket.outOf}|'
                '${ticket.side}',
        ],
        [
          '卡其|||顺发车缝、陈师傅|1800/2400|01-02 交',
          '军绿|||顺发车缝|600/1200|超 1 天',
          '黑|||陈师傅|0/800|01-06 交',
        ],
      );
      // 部位表和记录在每个颜色自己的页里。
      expect(find.byType(RecordSection), findsNothing);
      expect(find.byType(DetailTable), findsNothing);
    });

    testWidgets('what every colour shares is only in the head', (tester) async {
      await open(
        tester,
        shades: [
          shade('s-1', '卡其', 10, 10, factories: ['顺发车缝']),
          shade('s-2', '墨绿', 5, 10, factories: ['顺发车缝']),
        ],
      );
      expect((hero(tester).factories, hero(tester).side), ('顺发车缝', '01-02 交'));
      expect(
        [for (final one in tickets(tester)) (one.factories, one.side)],
        [('', ''), ('', '')],
      );
    });

    testWidgets('different products are named on every ticket', (tester) async {
      await open(
        tester,
        shades: [
          sewingShades.first,
          shade('s-2', '灰', 0, 10, product: '折叠桌布套'),
        ],
      );
      expect((hero(tester).name, hero(tester).soft), ('露营椅', '等 2 款'));
      expect(
        [for (final ticket in tickets(tester)) (ticket.name, ticket.soft)],
        [('露营椅', '卡其'), ('折叠桌布套', '灰')],
      );
    });

    testWidgets('it is the same whichever colour it was opened by', (
      tester,
    ) async {
      final server = await open(tester, id: 's-2');
      expect(
        [for (final ticket in tickets(tester)) ticket.name],
        ['卡其', '军绿', '黑'],
      );
      for (final shade in sewingShades) {
        expect(server.count(sewingOf(shade.id)), 1);
      }
    });

    testWidgets('a colour opens its own page, back returns to the whole', (
      tester,
    ) async {
      await open(tester);
      await tester.tap(find.text('军绿'));
      await tester.settle();
      expect((hero(tester).name, hero(tester).soft), ('露营椅', '军绿'));
      expect((hero(tester).done, hero(tester).outOf), (600, 1200));
      expect(find.byType(OrderTicket), findsNothing);
      expect(find.text('部位'), findsOneWidget);
      expect(find.text('回货记录'), findsOneWidget);
      await tester.goBack();
      expect(hero(tester).soft, '3 色');
    });

    testWidgets('one colour that cannot be loaded is 没连上 for the page', (
      tester,
    ) async {
      final server = signedInServer()
        ..onShades(sewingShades)
        ..replace(sewingOf('s-3'), const SocketException('断网'));
      await tester.openOver(server, const SewingOrderPage('s-1'));
      expect(find.text('没连上'), findsOneWidget);
      expect(find.byType(OrderHero), findsNothing);

      server.replace(
        sewingOf('s-3'),
        dataReply(shadeDetail(sewingShades[2], sewingShades)),
      );
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(find.text('没连上'), findsNothing);
      expect(tickets(tester).length, 3);
    });

    testWidgets('pulling down reloads every colour', (tester) async {
      final server = await open(tester);
      server.replace(
        sewingOf('s-3'),
        dataReply(shadeDetail(shade('s-3', '黑', 800, 800), sewingShades)),
      );
      await tester.fling(find.byType(OrderHero), const Offset(0, 300), 1000);
      await tester.settle();
      await tester.settle();
      expect(hero(tester).done, 3200);
      for (final shade in sewingShades) {
        expect(server.count(sewingOf(shade.id)), 2);
      }
    });
  });

  group('丝印单', () {
    Future<FakeAdapter> open(
      WidgetTester tester, {
      Set<String> pickable = const {'p-2'},
    }) async {
      final server = signedInServer()
        ..onShades(printingShades, printing: true, pickable: pickable);
      await tester.openOver(server, const PrintingOrderPage('p-1'));
      return server;
    }

    testWidgets('looks right', (tester) async {
      await open(tester);
      expect((hero(tester).name, hero(tester).soft), ('露营椅', '3 色'));
      expect((hero(tester).doneLabel, hero(tester).outOfLabel), ('已回', '已发'));
      expect((hero(tester).done, hero(tester).outOf), (2650, 5000));
      await tester.settleImages();
      await expectShot(
        tester,
        find.byType(PrintingOrderPage),
        'page_printing_order_merged',
      );
    });

    testWidgets('登记拉货 is there when one of the colours allows it', (
      tester,
    ) async {
      await open(tester);
      expect(find.text('登记拉货'), findsOneWidget);
      await open(tester, pickable: {});
      expect(find.byType(BottomBar), findsNothing);
    });

    testWidgets('a colour opens its own page with its own button', (
      tester,
    ) async {
      await open(tester);
      await tester.tap(find.text('卡其'));
      await tester.settle();
      expect(hero(tester).soft, '卡其');
      expect(find.text('裁片'), findsOneWidget);
      expect(find.text('登记拉货'), findsNothing);
      await tester.goBack();
      await tester.tap(find.text('军绿'));
      await tester.settle();
      expect(find.text('登记拉货'), findsOneWidget);
    });

    testWidgets('after a pickup the whole order is up to date', (tester) async {
      final server = await open(tester);
      server
        ..on(
          'GET /api/v1/cut-piece-printing-orders/p-1/pickup-targets/',
          targetsReply([pickupTarget(color: '军绿')]),
        )
        ..on(dispatch, dataReply({}));
      await tester.tap(find.text('登记拉货'));
      await tester.settle();
      expect(find.byType(PickupPage), findsOneWidget);
      await tester.fill({'坐布': 400});
      server.replace(
        printingOf('p-3'),
        dataReply(
          shadeDetail(
            shade('p-3', '黑', 400, 800, factories: ['宏达印花']),
            printingShades,
            printing: true,
          ),
        ),
      );
      await tester.submit();
      await tester.tap(find.text('完成'));
      await tester.settle();
      expect(hero(tester).soft, '3 色');
      expect(hero(tester).done, 3050);
    });

    testWidgets('a pickup from one colour also updates the whole', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(
          'GET /api/v1/cut-piece-printing-orders/p-2/pickup-targets/',
          targetsReply([pickupTarget(color: '军绿')]),
        )
        ..on(dispatch, dataReply({}));
      await tester.tap(find.text('军绿'));
      await tester.settle();
      await tester.tap(find.text('登记拉货'));
      await tester.settle();
      await tester.fill({'坐布': 100});
      server.replace(
        printingOf('p-2'),
        dataReply(
          shadeDetail(
            shade('p-2', '军绿', 1200, 1300, factories: ['永兴丝印']),
            printingShades,
            printing: true,
          ),
        ),
      );
      await tester.submit();
      await tester.tap(find.text('完成'));
      await tester.settle();
      expect((hero(tester).soft, hero(tester).outOf), ('军绿', 1300));
      await tester.goBack();
      expect((hero(tester).soft, hero(tester).outOf), ('3 色', 5100));
    });
  });
}
