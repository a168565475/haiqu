import 'dart:async';
import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pickup_done_page.dart';
import 'package:erp/features/outsourcing/pickup_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

void main() {
  testWidgets('looks like the drawing', (tester) async {
    await tester.openPickup(drawnTargets);
    await tester.choose('卡其');
    await tester.fill({'坐布': 400, '靠背': 400, '扶手套': 200});
    await tester.showKeyboard(tester.quantityOf('扶手套'));
    await tester.pump();
    await tester.settleImages();
    await expectShot(tester, find.byType(PickupPage), 'page_pickup');

    await tester.tap(find.text('送到'));
    await tester.settle();
    await tester.settleImages();
    await expectShot(tester, screen, 'page_pickup_pick');
  });

  testWidgets('a quantity over the limit looks like the drawing', (
    tester,
  ) async {
    await tester.openPickup([
      pickupTarget(
        lines: [
          pickupLine('坐布', 400),
          pickupLine('靠背', 400),
          pickupLine('扶手套', 280),
          pickupLine('收纳袋', 0),
          pickupLine('坐布', 0, factory: '宏达印花'),
        ],
      ),
      pickupTarget(planId: 's-0102', color: '军绿'),
    ]);
    await tester.choose('卡其');
    await tester.fill({'坐布': 400, '靠背': 400, '扶手套': 300});
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pump();
    await tester.settleImages();
    await expectShot(tester, find.byType(PickupPage), 'page_pickup_over');
  });

  group('送到', () {
    testWidgets('a single possible sewing order is chosen without asking', (
      tester,
    ) async {
      await tester.openPickup([
        pickupTarget(),
        pickupTarget(planId: null, color: '黑', reason: '还没有车缝单', lines: []),
      ]);
      expect(find.byType(PickSheet), findsNothing);
      expect(tester.titleBlock, ('露营椅', '卡其', 'SC-2612-0158'));
      expect(tester.valueOf('送到'), ['顺发车缝', 'CF-2612-0101']);
      // 没有别的能选，这一行就不能点。
      expect(tester.row('送到').onTap, isNull);
      expect(tester.row('送到').arrow, isFalse);
      expect(tester.row('从').arrow, isFalse);
    });

    testWidgets(
      'several possible orders open the 送到 sheet first; closing it goes back',
      (tester) async {
        await tester.openPickup(drawnTargets);
        expect(find.byType(PickSheet), findsOneWidget);
        expect(find.byType(PickRow), findsNWidgets(3));
        expect(find.byType(TitleBlock), findsNothing);
        await tester.tapAt(const Offset(195, 100));
        await tester.settle();
        expect(find.byType(PickSheet), findsNothing);
        expect(find.byType(PickupPage), findsNothing);
        expect(find.byType(PrintingOrderPage), findsOneWidget);
      },
    );

    testWidgets(
      'an order that cannot be chosen is grey, shows its reason and ignores '
      'taps',
      (tester) async {
        await tester.openPickup(drawnTargets);
        final rows = tester.widgetList<PickRow>(find.byType(PickRow)).toList();
        expect(
          [for (final row in rows) (row.soft, row.sub, row.number, row.value)],
          [
            ('卡其', '顺发车缝', 'CF-2612-0101', 1230),
            ('军绿', '顺发车缝、陈师傅', 'CF-2612-0102', 600),
            ('黑', '还没有车缝单', '', null),
          ],
        );
        expect(rows.last.onTap, isNull);
        await tester.tap(find.byWidget(rows.last), warnIfMissed: false);
        await tester.settle();
        expect(find.byType(PickSheet), findsOneWidget);
      },
    );

    testWidgets('when none can be chosen the sheet still says why', (
      tester,
    ) async {
      await tester.openPickup([
        pickupTarget(planId: null, reason: '还没有车缝单', lines: []),
      ]);
      expect(find.text('还没有车缝单'), findsOneWidget);
      await tester.goBack();
      expect(find.byType(PrintingOrderPage), findsOneWidget);
    });

    testWidgets(
      'choosing another sewing order changes the title and the rows',
      (tester) async {
        await tester.openPickup(drawnTargets);
        await tester.choose('卡其');
        await tester.fill({'坐布': 400});
        await tester.tap(find.text('送到'));
        await tester.settle();
        expect(
          tester.widget<PickRow>(find.byType(PickRow).first).selected,
          isTrue,
        );
        await tester.choose('军绿');
        expect(tester.titleBlock, ('露营椅', '军绿', 'SC-2612-0158'));
        expect(tester.valueOf('送到'), ['顺发车缝、陈师傅', 'CF-2612-0102']);
        expect(tester.quantities, {'坐布': 0});
        expect(tester.sum, 0);
      },
    );

    testWidgets('choosing the same order again keeps what was filled in', (
      tester,
    ) async {
      await tester.openPickup(drawnTargets);
      await tester.choose('卡其');
      await tester.fill({'坐布': 400});
      await tester.tap(find.text('送到'));
      await tester.settle();
      await tester.choose('卡其');
      expect(tester.sum, 400);
      // 填数时弹着的键盘，选完不再弹回来。
      expect(tester.testTextInput.isVisible, isFalse);
      await tester.tap(find.text('送到'));
      await tester.settle();
      await tester.goBack();
      expect(find.byType(PickupPage), findsOneWidget);
      expect(tester.sum, 400);
    });
  });

  group('从', () {
    final twoPrinters = [
      pickupTarget(
        lines: [
          pickupLine('坐布', 0, factory: '宏达印花'),
          pickupLine('坐布', 400),
          pickupLine('靠背', 100),
          pickupLine('袋身', 50, factory: '新光印花'),
        ],
      ),
    ];

    testWidgets('starts on the first printer that has something to pick', (
      tester,
    ) async {
      await tester.openPickup(twoPrinters);
      expect(tester.valueOf('从'), ['永兴丝印']);
      expect(tester.quantities.keys, ['坐布', '靠背']);
      expect(tester.row('从').arrow, isTrue);
    });

    testWidgets('choosing another printer shows its pieces', (tester) async {
      await tester.openPickup(twoPrinters);
      await tester.fill({'坐布': 10});
      await tester.tap(find.text('从'));
      await tester.settle();
      expect(
        [
          for (final row in tester.widgetList<PickRow>(find.byType(PickRow)))
            (row.title, row.value, row.valueLabel, row.selected),
        ],
        [
          ('宏达印花', 0, '可拉', false),
          ('永兴丝印', 500, '可拉', true),
          ('新光印花', 50, '可拉', false),
        ],
      );
      await tester.tap(find.text('新光印花'));
      await tester.settle();
      expect(tester.valueOf('从'), ['新光印花']);
      expect(tester.quantities, {'袋身': 0});
      expect(tester.sum, 0);
    });
  });

  group('本次拉走', () {
    testWidgets(
      '全部填上 fills every row with what can be picked and the sum follows',
      (tester) async {
        await tester.openPickup([pickupTarget()]);
        await tester.tap(find.text('全部填上'));
        await tester.pump();
        expect(tester.quantities, {
          '坐布': 400,
          '靠背': 400,
          '扶手套': 280,
          '收纳袋': 150,
        });
        expect(tester.sum, 1230);
        expect(tester.canSubmit, isTrue);
      },
    );

    testWidgets(
      'typing more than can be picked reddens the row and disables the button',
      (tester) async {
        await tester.openPickup([pickupTarget()]);
        await tester.fill({'坐布': 400, '扶手套': 280});
        expect(tester.canSubmit, isTrue);
        await tester.fill({'扶手套': 300});
        expect(tester.sum, 700);
        expect(tester.canSubmit, isFalse);
      },
    );

    testWidgets('a row with nothing to pick is disabled', (tester) async {
      await tester.openPickup([
        pickupTarget(lines: [pickupLine('坐布', 5), pickupLine('收纳袋', 0)]),
      ]);
      await tester.tap(tester.quantityOf('收纳袋'), warnIfMissed: false);
      await tester.pump();
      expect(tester.testTextInput.isVisible, isFalse);
    });

    testWidgets('the button is disabled while the sum is zero', (tester) async {
      await tester.openPickup([pickupTarget()]);
      expect(tester.sum, 0);
      expect(tester.canSubmit, isFalse);
      await tester.fill({'坐布': 1});
      expect(tester.canSubmit, isTrue);
      await tester.fill({'坐布': 0});
      expect(tester.canSubmit, isFalse);
    });
  });

  group('拉货日期', () {
    testWidgets('the date starts as the server today, not the phone clock', (
      tester,
    ) async {
      // 手机的时间是今天真正的日子，服务器说的是另一天。
      await tester.openPickup([pickupTarget()], today: '2031-05-06');
      expect(tester.valueOf('拉货日期'), ['05-06', '今天']);
    });

    testWidgets('it can go back 30 days and no further', (tester) async {
      await tester.openPickup([pickupTarget()]);
      await tester.tap(find.text('拉货日期'));
      await tester.settle();
      final picker = tester.widget<DatePickerDialog>(
        find.byType(DatePickerDialog),
      );
      expect(picker.firstDate, DateTime(2026, 11, 29));
      expect(picker.lastDate, DateTime(2026, 12, 29));
      expect(picker.currentDate, DateTime(2026, 12, 29));

      await tester.tap(find.text('27'));
      await tester.pump();
      await tester.tap(find.text('确定'));
      await tester.settle();
      expect(tester.valueOf('拉货日期'), ['12-27']);
    });
  });

  group('提交', () {
    testWidgets(
      'submitting sends only the rows above zero, with If-Match, and shows the '
      'done page',
      (tester) async {
        final server = await tester.openPickup([pickupTarget()]);
        server.on(dispatch, dataReply({}));
        await tester.fill({'坐布': 400, '靠背': 400, '扶手套': 200});
        await tester.enterText(
          find.descendant(
            of: find.byType(InputRow),
            matching: find.byType(EditableText),
          ),
          ' 少一包 ',
        );
        await tester.submit();

        final sent = server.last(dispatch);
        expect(sent.headers['If-Match'], '"s-0101-v3"');
        final body = sent.body! as Map<String, dynamic>;
        expect(
          body.remove('client_request_id'),
          matches(RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$')),
        );
        expect(body, {
          'actual_dispatch_date': '2026-12-29',
          'remark': '少一包',
          'source_kind': 'PROCESSOR',
          'inputs': [
            for (final (name, quantity) in [
              ('坐布', 400),
              ('靠背', 400),
              ('扶手套', 200),
            ])
              {
                'component_identity': 'c-$name永兴丝印',
                'quantity': quantity,
                'print_order_line_id': 'l-$name永兴丝印',
              },
          ],
        });

        expect(find.byType(PickupDonePage), findsOneWidget);
        await tester.settleImages();
        await expectShot(
          tester,
          find.byType(PickupDonePage),
          'page_pickup_done',
        );
      },
    );

    testWidgets('the button cannot be pressed twice', (tester) async {
      final server = await tester.openPickup([pickupTarget()]);
      final answer = Completer<Object>();
      server.on(dispatch, answer.future);
      await tester.fill({'坐布': 1});
      await tester.submit();
      expect(tester.canSubmit, isFalse);
      await tester.submit();
      expect(server.count(dispatch), 1);
      answer.complete(dataReply({}));
      await tester.settle();
      expect(find.byType(PickupDonePage), findsOneWidget);
    });

    testWidgets(
      '完成 returns to 丝印单 and reloads it; back from the done page does not '
      'return to the form',
      (tester) async {
        for (final leave in [
          () => tester.tap(find.text('完成')),
          () => tester.binding.handlePopRoute(),
        ]) {
          final server = await tester.openPickup([pickupTarget()]);
          server.on(dispatch, dataReply({}));
          await tester.fill({'坐布': 1});
          await tester.submit();
          final before = server.count(printing);
          await leave();
          await tester.settle();
          expect(find.byType(PickupDonePage), findsNothing);
          expect(find.byType(PickupPage), findsNothing);
          expect(find.byType(PrintingOrderPage), findsOneWidget);
          expect(server.count(printing), greaterThan(before));
        }
      },
    );

    testWidgets('a merged sewing order is sent in the merged form', (
      tester,
    ) async {
      final server = await tester.openPickup([pickupTarget(merged: true)]);
      server.on(dispatch, dataReply({}));
      await tester.fill({'坐布': 5});
      await tester.submit();
      final body = server.last(dispatch).body! as Map<String, dynamic>;
      expect(body, isNot(contains('inputs')));
      expect(body['products'], [
        {
          'plan_id': 's-0101',
          'batches': [
            {
              'source_kind': 'PROCESSOR',
              'inputs': [
                {
                  'component_identity': 'c-坐布永兴丝印',
                  'quantity': 5,
                  'print_order_line_id': 'l-坐布永兴丝印',
                },
              ],
            },
          ],
        },
      ]);
    });
  });

  testWidgets('two pieces of the same name show which part they belong to', (
    tester,
  ) async {
    await tester.openPickup([
      pickupTarget(
        lines: [
          pickupLine('面片', 10, parent: '坐布'),
          pickupLine('面片', 20, parent: '靠背'),
        ],
      ),
    ]);
    expect(tester.quantities.keys, ['坐布 面片', '靠背 面片']);
  });

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = await tester.openPickup(const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    server.replace(targets, targetsReply([pickupTarget()]));
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('没连上'), findsNothing);
    expect(find.byType(QtyRow), findsNWidgets(4));
  });
}
