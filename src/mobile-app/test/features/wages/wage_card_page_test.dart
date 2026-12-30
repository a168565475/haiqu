import 'dart:async';
import 'dart:io';

import 'package:erp/core/strings.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/wages/wage_card_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/phone.dart';
import '../../support/wages.dart';

const offline = SocketException('断网');
const taken = '这份工价刚被别人改过，请重新看过再批。';
final approvedCard = cardReply(
  canDecide: false,
  standing: '待总经理审批',
  version: 'v2',
  events: [wageEvent('王强', '批准', '2026-12-30'), submitted],
);
final returnedCard = cardReply(
  canDecide: false,
  standing: '已退回',
  version: 'v2',
  events: [
    wageEvent('王强', '退回', '2026-12-30', comment: '合袋的价高了，按 0.5 算'),
    submitted,
  ],
);

void main() {
  Future<FakeAdapter> open(WidgetTester tester, [Object? reply]) async {
    final server = signedInServer()..on(wageCard, reply ?? cardReply());
    await tester.openOver(server, const WageCardPage('w-0147'));
    return server;
  }

  /// 底下那一条：两个按钮，或者一句话。
  List<String> bottom(WidgetTester tester) => [
    for (final button in tester.widgetList<PrimaryButton>(
      find.descendant(
        of: find.byType(BottomBar),
        matching: find.byType(PrimaryButton),
      ),
    ))
      button.label,
    for (final said in tester.widgetList<SaidText>(find.byType(SaidText)))
      said.text,
  ];

  List<(String, String, String)> events(WidgetTester tester) => [
    for (final row in tester.widgetList<ListRow>(find.byType(ListRow)))
      (row.title, row.side, row.sub),
  ];

  Finder button(String label) => find.widgetWithText(PrimaryButton, label);
  Finder inSheet(Finder finder) =>
      find.descendant(of: find.byType(TextSheet), matching: finder);
  bool sheetReady(WidgetTester tester) =>
      tester.widget<PrimaryButton>(inSheet(button('退回'))).onPressed != null;

  Future<void> press(WidgetTester tester, String label) async {
    await tester.tap(button(label));
    await tester.settle();
  }

  /// 打开退回那张纸，写上 [reason]。
  Future<void> write(WidgetTester tester, String reason) async {
    await press(tester, '退回');
    await tester.enterText(inSheet(find.byType(EditableText)), reason);
    await tester.pump();
  }

  Future<void> sendBack(WidgetTester tester) async {
    await tester.tap(inSheet(button('退回')));
    await tester.settle();
  }

  group('一份工价', () {
    testWidgets('looks like the drawing', (tester) async {
      await open(tester);
      await tester.settleImages();
      await expectShot(tester, find.byType(WageCardPage), 'page_wage_card');
    });

    testWidgets('says whose it is, and the remark when there is one', (
      tester,
    ) async {
      await open(tester, cardReply(remark: '按上次的价'));
      final block = tester.widget<TitleBlock>(find.byType(TitleBlock));
      expect(
        (block.name, block.soft, block.number),
        ('月亮椅', '车缝', 'SC-2612-0147'),
      );
      expect(block.notes, ['李娜　12-28 提交', '按上次的价']);
      await open(tester);
      expect(tester.widget<TitleBlock>(find.byType(TitleBlock)).notes, [
        '李娜　12-28 提交',
      ]);
    });

    testWidgets('every step has its price and what is behind it', (
      tester,
    ) async {
      await open(
        tester,
        cardReply(
          lines: [
            ...drawnWageLines,
            wageLine('锁边', '', '0.30', unit: '0.15', times: 2, before: '0.20'),
            wageLine('质检', '', '0.10'),
          ],
        ),
      );
      expect(
        [
          for (final row in tester.widgetList<PriceRow>(find.byType(PriceRow)))
            (row.title, row.sub, row.price),
        ],
        [
          ('车前幅', '前幅', '0.85'),
          ('车后幅', '后幅', '0.85'),
          ('车侧片', '侧片　0.60 × 2 次', '1.20'),
          ('合袋', '收纳袋　以前 0.50', '0.60'),
          ('包边', '整件', '0.75'),
          ('打枣', '整件　0.10 × 4 次', '0.40'),
          ('锁边', '0.15 × 2 次　以前 0.20', '0.30'),
          ('质检', '', '0.10'),
        ],
      );
    });

    testWidgets('the price before is never cut off', (tester) async {
      await open(
        tester,
        cardReply(
          lines: [
            wageLine(
              '车侧片',
              '前幅片-牛津布（墨绿、卡其）、后幅片-牛津布（墨绿）',
              '1.20',
              unit: '0.60',
              times: 2,
              before: '0.90',
            ),
          ],
        ),
      );
      final sub = tester.widget<Text>(find.textContaining('以前 0.90'));
      expect(sub.maxLines, isNull);
    });

    testWidgets('the whole order is left out when it cannot be worked out', (
      tester,
    ) async {
      Map<String, String> sums() => {
        for (final row in tester.widgetList<KvRow>(find.byType(KvRow)))
          row.label: [for (final part in row.value!) part.text].join(' '),
      };
      await open(tester);
      expect(sums(), {'做一件合计': '4.65 元', '整单合计': '5580 元'});
      await open(tester, cardReply(orderTotal: null));
      expect(sums(), {'做一件合计': '4.65 元'});
    });

    testWidgets('the records come as given, with why it was returned', (
      tester,
    ) async {
      await open(tester, returnedCard);
      expect(events(tester), [
        ('王强　退回', '12-30', '合袋的价高了，按 0.5 算'),
        ('李娜　提交', '12-28', ''),
      ]);
    });

    testWidgets('a long reason is read in full', (tester) async {
      final reason = '合袋的价高了，按 0.5 算；车侧片做两次的单价也要再核一遍。' * 3;
      await open(
        tester,
        cardReply(
          canDecide: false,
          standing: '已退回',
          events: [wageEvent('王强', '退回', '2026-12-30', comment: reason)],
        ),
      );
      expect(tester.widget<Text>(find.text(reason)).maxLines, isNull);
      expect(tester.takeException(), isNull);
    });

    testWidgets('without a connection it says so and can try again', (
      tester,
    ) async {
      final server = await open(tester, offline);
      expect(find.text('没连上'), findsOneWidget);
      expect(find.byType(BottomBar), findsNothing);
      server.replace(wageCard, cardReply());
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(bottom(tester), ['退回', '批准']);
    });
  });

  testWidgets('whoever has the turn has two buttons, the others one sentence', (
    tester,
  ) async {
    await open(tester);
    expect(bottom(tester), ['退回', '批准']);
    await open(tester, cardReply(canDecide: false, standing: '待厂长审批'));
    expect(bottom(tester), ['待厂长审批']);
  });

  group('批准', () {
    testWidgets('it says what comes next, and the record is there', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageApprove, decidedReply('PENDING_FINAL'))
        ..replace(wageCard, approvedCard);
      await press(tester, '批准');
      expect(find.byType(AppDialog), findsNothing);
      expect(bottom(tester), ['已批准，接下来等总经理批准']);
      expect(events(tester).first, ('王强　批准', '12-30', ''));
      expect(server.count(wageApprove), 1);
      await tester.settleImages();
      await expectShot(tester, find.byType(WageCardPage), 'page_wage_approved');
    });

    testWidgets('one that takes effect at once is just 已批准', (tester) async {
      final server = await open(tester);
      server
        ..on(wageApprove, decidedReply('APPROVED'))
        ..replace(wageCard, cardReply(canDecide: false, standing: '已批准'));
      await press(tester, '批准');
      expect(bottom(tester), ['已批准']);
    });

    testWidgets('it stays said even when the card cannot be loaded again', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageApprove, decidedReply('APPROVED'))
        ..replace(wageCard, offline);
      await press(tester, '批准');
      expect(bottom(tester), ['已批准']);
      expect(find.byType(PriceRow), findsNWidgets(6));
    });

    testWidgets('neither button works while it is on its way', (tester) async {
      final server = await open(tester);
      final answer = Completer<Object>();
      server.on(wageApprove, answer.future);
      await press(tester, '批准');
      await tester.tap(button('批准'), warnIfMissed: false);
      await tester.tap(button('退回'), warnIfMissed: false);
      await tester.settle();
      expect(server.count(wageApprove), 1);
      expect(find.byType(TextSheet), findsNothing);
      server.replace(wageCard, approvedCard);
      answer.complete(decidedReply('PENDING_FINAL'));
      await tester.settle();
      expect(bottom(tester), ['已批准，接下来等总经理批准']);
    });

    testWidgets('no answer is not sent again: it looks where the wage stands', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageApprove, offline)
        ..replace(wageCard, approvedCard);
      await press(tester, '批准');
      expect(server.count(wageApprove), 1);
      expect(server.count(wageCard), 2);
      expect(bottom(tester), ['待总经理审批']);
      expect(events(tester).length, 2);
    });

    testWidgets('no answer and still his turn: the buttons are there again', (
      tester,
    ) async {
      final server = await open(tester);
      server.on(wageApprove, const FakeReply(502, html: '忙'));
      await press(tester, '批准');
      expect(bottom(tester), ['退回', '批准']);
      expect(
        tester.widget<BottomBar>(find.byType(BottomBar)).note,
        CommonStrings.notConnected,
      );
      server
        ..replace(wageApprove, decidedReply('APPROVED'))
        ..replace(wageCard, cardReply(canDecide: false, standing: '已批准'));
      await press(tester, '批准');
      expect(bottom(tester), ['已批准']);
      expect(tester.widget<BottomBar>(find.byType(BottomBar)).note, isNull);
    });

    testWidgets('no answer, but it did land and the next step is his too', (
      tester,
    ) async {
      // 超级管理员两级都能批：不能让他以为没批上，再点一次把第二级也批了。
      final server = await open(tester);
      server
        ..on(wageApprove, offline)
        ..replace(
          wageCard,
          cardReply(
            version: 'v2',
            events: [wageEvent('王强', '批准', '2026-12-30'), submitted],
          ),
        );
      await press(tester, '批准');
      expect(bottom(tester), ['已批准，接下来等总经理批准']);
    });

    testWidgets('an old answer that comes late does not undo it', (
      tester,
    ) async {
      final server = await open(tester);
      final old = Completer<Object>();
      server.replace(wageCard, old.future);
      await tester.fling(find.byType(TitleBlock), const Offset(0, 300), 1000);
      await tester.settle();
      server
        ..replace(wageCard, approvedCard)
        ..on(wageApprove, decidedReply('PENDING_FINAL'));
      await press(tester, '批准');
      old.complete(cardReply());
      await tester.settle();
      expect(bottom(tester), ['已批准，接下来等总经理批准']);
      expect(events(tester).length, 2);
    });

    testWidgets('no connection at all: 没连上, then what it is by then', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageApprove, offline)
        ..replace(wageCard, offline);
      await press(tester, '批准');
      expect(find.text('再试一次'), findsOneWidget);
      expect(find.byType(BottomBar), findsNothing);
      server.replace(wageCard, approvedCard);
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(bottom(tester), ['待总经理审批']);
      expect(server.count(wageApprove), 1);
    });

    for (final status in [412, 409, 403]) {
      testWidgets('a $status says the words, then shows how it is now', (
        tester,
      ) async {
        final server = await open(tester);
        server
          ..on(wageApprove, FakeReply(status, json: errorBody(taken)))
          ..replace(wageCard, returnedCard);
        await press(tester, '批准');
        final dialog = tester.widget<AppDialog>(find.byType(AppDialog));
        expect(
          (dialog.title, dialog.accept, dialog.reject),
          (taken, '知道了', null),
        );
        await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(server.count(wageCard), 2);
        expect(bottom(tester), ['已退回']);
      });
    }

    testWidgets('the numbers on 待办 are asked for again', (tester) async {
      final server = await open(tester);
      server
        ..on(wageApprove, decidedReply('APPROVED'))
        ..replace(wageCard, cardReply(canDecide: false, standing: '已批准'));
      final before = server.count(todo);
      await press(tester, '批准');
      expect(server.count(todo), before + 1);
    });

    testWidgets('also when it turns out later that it is no longer his turn', (
      tester,
    ) async {
      // 批准了没回话、被别人先办了：重取以后才知道，数字照样要减。
      for (final reply in [
        offline as Object,
        FakeReply(409, json: errorBody(taken)),
      ]) {
        final server = await open(tester);
        server
          ..on(wageApprove, reply)
          ..replace(wageCard, approvedCard);
        final before = server.count(todo);
        await press(tester, '批准');
        if (reply is FakeReply) await tester.tap(find.text('知道了'));
        await tester.settle();
        expect(bottom(tester), ['待总经理审批']);
        expect(server.count(todo), before + 1);
      }
    });

    testWidgets('pulling down asks where it stands now', (tester) async {
      final server = await open(tester);
      server
        ..on(wageApprove, decidedReply('PENDING_FINAL'))
        ..replace(wageCard, approvedCard);
      await press(tester, '批准');
      server.replace(wageCard, cardReply(canDecide: false, standing: '已批准'));
      await tester.fling(find.byType(TitleBlock), const Offset(0, 300), 1000);
      await tester.settle();
      await tester.settle();
      expect(bottom(tester), ['已批准']);
    });
  });

  group('退回', () {
    testWidgets('the sheet looks like the drawing', (tester) async {
      await open(tester);
      await write(tester, '合袋的价高了，按 0.5 算');
      await tester.settleImages();
      await expectShot(tester, screen, 'page_wage_return');
    });

    testWidgets('it can be typed in at once, and needs two characters', (
      tester,
    ) async {
      await open(tester);
      await press(tester, '退回');
      expect(find.text('退回原因'), findsOneWidget);
      expect(tester.testTextInput.isVisible, isTrue);
      final input = tester.widget<TextField>(inSheet(find.byType(TextField)));
      expect(input.maxLines, isNull);
      expect(sheetReady(tester), isFalse);
      for (final (text, ready) in [
        ('   ', false),
        (' 高 ', false),
        ('高 了', true),
        ('高了', true),
        ('高\n\n', false),
      ]) {
        await tester.enterText(inSheet(find.byType(EditableText)), text);
        await tester.pump();
        expect(sheetReady(tester), ready, reason: text);
      }
    });

    testWidgets('no more than 200 characters', (tester) async {
      await open(tester);
      await write(tester, '价' * 250);
      final input = tester.widget<EditableText>(
        inSheet(find.byType(EditableText)),
      );
      expect(input.controller.text.length, 200);
    });

    testWidgets('the sheet stays above the keyboard', (tester) async {
      await open(tester);
      await press(tester, '退回');
      tester.view.viewInsets = const FakeViewPadding(bottom: 300 * 2);
      await tester.settle();
      expect(
        tester.getBottomLeft(inSheet(button('退回'))).dy,
        lessThanOrEqualTo(844 - 300),
      );
      expect(tester.takeException(), isNull);
    });

    testWidgets('it is sent, the sheet goes and it says 已退回', (tester) async {
      final server = await open(tester);
      server
        ..on(wageReturn, decidedReply('RETURNED'))
        ..replace(wageCard, returnedCard);
      await write(tester, ' 合袋的价高了，按 0.5 算 ');
      await sendBack(tester);
      expect(server.last(wageReturn).body, {'comment': '合袋的价高了，按 0.5 算'});
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['已退回']);
      expect(events(tester).first.$3, '合袋的价高了，按 0.5 算');
    });

    testWidgets('no answer keeps the sheet and what was written', (
      tester,
    ) async {
      final server = await open(tester);
      server.on(wageReturn, const FakeReply(504, html: '忙'));
      await write(tester, '价高了');
      await sendBack(tester);
      expect(inSheet(find.text('价高了')), findsOneWidget);
      expect(inSheet(find.text('没连上')), findsOneWidget);
      expect(sheetReady(tester), isTrue);

      server
        ..replace(wageReturn, decidedReply('RETURNED'))
        ..replace(wageCard, returnedCard);
      await sendBack(tester);
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['已退回']);
    });

    testWidgets('no answer but it had been returned: the sheet goes', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageReturn, offline)
        ..replace(wageCard, returnedCard);
      await write(tester, '价高了');
      await sendBack(tester);
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['已退回']);
      expect(server.count(wageReturn), 1);
    });

    testWidgets('with no connection it first looks before sending again', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageReturn, offline)
        ..replace(wageCard, offline);
      await write(tester, '价高了');
      await sendBack(tester);
      expect(inSheet(find.text('价高了')), findsOneWidget);
      expect(inSheet(find.text('没连上')), findsOneWidget);
      // 其实退回成功了，只是没回话：再按一次先看，不再发。
      server.replace(wageCard, returnedCard);
      await sendBack(tester);
      expect(server.count(wageReturn), 1);
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['已退回']);
    });

    testWidgets('returned, but the card makes no sense: the sheet still goes', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageReturn, decidedReply('RETURNED'))
        ..replace(wageCard, const FakeReply(200, json: {'data': {}}));
      await write(tester, '价高了');
      await sendBack(tester);
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['已退回']);
    });

    testWidgets('someone was first: the words, then the sheet goes', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageReturn, FakeReply(412, json: errorBody(taken)))
        ..replace(wageCard, approvedCard);
      await write(tester, '价高了');
      await sendBack(tester);
      expect(tester.widget<AppDialog>(find.byType(AppDialog)).title, taken);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(find.byType(TextSheet), findsNothing);
      expect(bottom(tester), ['待总经理审批']);
    });

    testWidgets('changed but still his turn: the sheet and reason stay', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(wageReturn, FakeReply(412, json: errorBody(taken)))
        ..replace(wageCard, cardReply(version: 'v2'));
      await write(tester, '价高了');
      await sendBack(tester);
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(inSheet(find.text('价高了')), findsOneWidget);
      server.replace(wageReturn, decidedReply('RETURNED'));
      await sendBack(tester);
      expect(server.last(wageReturn).headers['If-Match'], '"w-0147-v2"');
    });

    testWidgets('closing the sheet keeps the words for next time', (
      tester,
    ) async {
      final server = await open(tester);
      await write(tester, '价高了');
      await tester.goBack();
      expect(find.byType(TextSheet), findsNothing);
      expect(find.byType(WageCardPage), findsOneWidget);
      expect(server.count(wageReturn), 0);
      await press(tester, '退回');
      expect(inSheet(find.text('价高了')), findsOneWidget);
    });

    testWidgets('the sheet cannot be closed while it is on its way', (
      tester,
    ) async {
      final server = await open(tester);
      final answer = Completer<Object>();
      server.on(wageReturn, answer.future);
      await write(tester, '价高了');
      await sendBack(tester);
      expect(sheetReady(tester), isFalse);
      await tester.goBack();
      expect(find.byType(TextSheet), findsOneWidget);
      server.replace(wageCard, returnedCard);
      answer.complete(decidedReply('RETURNED'));
      await tester.settle();
      expect(find.byType(TextSheet), findsNothing);
    });
  });

  testWidgets('nothing bursts on a small phone with big letters', (
    tester,
  ) async {
    final server = await open(tester, cardReply(remark: '按上次的价，合袋加了一道' * 4));
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    tester.view.physicalSize = const Size(360 * 2, 640 * 2);
    await tester.settle();
    expect(tester.takeException(), isNull);
    await write(tester, '合袋的价高了，按 0.5 算。' * 12);
    tester.view.viewInsets = const FakeViewPadding(bottom: 280 * 2);
    await tester.settle();
    expect(tester.takeException(), isNull);
    expect(sheetReady(tester), isTrue);

    server.on(wageReturn, FakeReply(412, json: errorBody(taken * 2)));
    await sendBack(tester);
    expect(tester.takeException(), isNull);
  });
}
