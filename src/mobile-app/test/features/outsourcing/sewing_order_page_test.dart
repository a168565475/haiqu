import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/field.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';

void main() {
  Future<FakeAdapter> open(WidgetTester tester, [Object? reply]) async {
    final server = signedInServer()
      ..on(sewing, reply ?? dataReply(sewingDetail()));
    await tester.openOver(server, const SewingOrderPage('s-0158'));
    return server;
  }

  DetailTable table(WidgetTester tester, int index) =>
      tester.widgetList<DetailTable>(find.byType(DetailTable)).elementAt(index);

  testWidgets('looks like the drawing, at the top and scrolled down', (
    tester,
  ) async {
    await open(tester);
    await tester.settleImages();
    await expectShot(tester, find.byType(SewingOrderPage), 'page_sewing_order');

    // 稿子上第二张是“发出的裁片”滚到顶部下面。
    await Scrollable.ensureVisible(
      tester.element(
        find.ancestor(
          of: find.text('发出的裁片'),
          matching: find.byType(SectionBlock),
        ),
      ),
    );
    await tester.pump();
    await expectShot(
      tester,
      find.byType(SewingOrderPage),
      'page_sewing_order_scrolled',
    );
  });

  testWidgets('the head reads 已回, 计划 and 还差', (tester) async {
    await open(tester);
    final hero = tester.widget<OrderHero>(find.byType(OrderHero));
    expect((hero.done, hero.doneLabel), (1800, '已回'));
    expect((hero.outOf, hero.outOfLabel), (2400, '计划'));
    expect(hero.missing, 600);
    expect((hero.factories, hero.side), ('顺发车缝、陈师傅', '01-02 交'));
  });

  testWidgets(
    '车缝单 shows the factory under a part only when parts go to different '
    'factories',
    (tester) async {
      await open(tester);
      expect(table(tester, 0).columns, ['', '计划', '已回', '还差']);
      expect(
        [for (final row in table(tester, 0).rows) row.sub],
        ['顺发车缝', '顺发车缝', '陈师傅', '陈师傅'],
      );
      await open(
        tester,
        dataReply(sewingDetail(factories: List.filled(4, '顺发车缝'))),
      );
      expect(
        [for (final row in table(tester, 0).rows) row.sub],
        ['', '', '', ''],
      );
    },
  );

  testWidgets('a cut piece sent short is not red', (tester) async {
    await open(tester);
    expect(table(tester, 1).columns, ['', '应发', '已发']);
    final short = table(tester, 1).rows.last;
    expect((short.name, short.sub), ('袋身', '收纳袋'));
    expect(short.values, [600, 400]);
    expect(short.missing, isNull);
  });

  testWidgets('回货记录 and 发料记录 count their batches', (tester) async {
    await open(tester);
    final titles = [
      for (final section in tester.widgetList<SectionBlock>(
        find.byType(SectionBlock),
      ))
        (section.title, section.count),
    ];
    expect(titles, [('部位', null), ('发出的裁片', null), ('回货记录', 2), ('发料记录', 3)]);
  });

  testWidgets('blocks without anything in them are left out', (tester) async {
    await open(
      tester,
      dataReply({
        ...sewingDetail(),
        'inputs': <Object>[],
        'receipt_records': <Object>[],
        'dispatch_records': <Object>[],
      }),
    );
    expect(find.byType(SectionBlock), findsOneWidget);
    expect(find.text('回货记录'), findsNothing);
    expect(find.text('发料记录'), findsNothing);
  });

  testWidgets('车缝单 has no bottom button', (tester) async {
    await open(tester);
    expect(find.byType(BottomBar), findsNothing);
    expect(find.byType(PrimaryButton), findsNothing);
  });

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = await open(tester, const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    server.replace(sewing, dataReply(sewingDetail()));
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
    expect(server.count(sewing), 2);
  });

  group('底下的按钮', () {
    /// 稿 `14` 左：两样都能办，还没有发料、回货记录。
    Future<void> openWith(
      WidgetTester tester, {
      required bool canDispatchCut,
      required bool canReceive,
    }) => open(
      tester,
      dataReply({
        ...sewingDetail(canDispatchCut: canDispatchCut, canReceive: canReceive),
        'inputs': <Object>[],
        'receipt_records': <Object>[],
        'dispatch_records': <Object>[],
      }),
    ).then((_) {});

    List<(String, bool)> buttons(WidgetTester tester) => [
      for (final button in tester.widgetList<PrimaryButton>(
        find.byType(PrimaryButton),
      ))
        (button.label, button.light),
    ];

    testWidgets('someone who can do both has both, like the drawing', (
      tester,
    ) async {
      await openWith(tester, canDispatchCut: true, canReceive: true);
      expect(buttons(tester), [('发料', true), ('回货', false)]);
      await tester.settleImages();
      await expectShot(
        tester,
        find.byType(SewingOrderPage),
        'page_sewing_actions',
      );
    });

    testWidgets('one of them alone is a full main button', (tester) async {
      for (final (dispatch, label) in [(true, '发料'), (false, '回货')]) {
        await openWith(tester, canDispatchCut: dispatch, canReceive: !dispatch);
        expect(buttons(tester), [(label, false)]);
        expect(tester.getSize(find.byType(PrimaryButton)).width, 390 - 32);
      }
    });

    testWidgets('nobody else has a bar at the bottom', (tester) async {
      await openWith(tester, canDispatchCut: false, canReceive: false);
      expect(find.byType(BottomBar), findsNothing);
    });

    testWidgets('a merged order looks like the drawing', (tester) async {
      await tester.openMerged();
      expect(buttons(tester), [('发料', true), ('回货', false)]);
      await tester.settleImages();
      await expectShot(
        tester,
        find.byType(SewingOrderPage),
        'page_sewing_group_actions',
      );
    });

    testWidgets('a merged order has them when one colour allows it', (
      tester,
    ) async {
      final server = signedInServer()..onShades(drawnShades, doable: {'s-3'});
      await tester.openOver(server, const SewingOrderPage('s-1'));
      expect(buttons(tester).length, 2);
      await tester.tap(find.text('卡其'));
      await tester.settle();
      expect(find.byType(BottomBar), findsNothing);
      await tester.goBack();
      await tester.tap(find.text('黑'));
      await tester.settle();
      expect(buttons(tester).length, 2);
    });
  });
}
