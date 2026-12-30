import 'dart:io';

import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/cut_dispatch_page.dart';
import 'package:erp/features/outsourcing/record_done_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/field.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/pickup.dart';

void main() {
  Map<String, dynamic> bodyOf(SentRequest request) =>
      {...request.body! as Map<String, dynamic>}..remove('client_request_id');

  testWidgets('looks like the drawing', (tester) async {
    await tester.openCutDispatch();
    await tester.fillAt({0: 600, 1: 600, 2: 800});
    await tester.showKeyboard(tester.boxAt(2));
    await tester.pump();
    await tester.settleImages();
    await expectShot(tester, find.byType(CutDispatchPage), 'page_cut_dispatch');
  });

  testWidgets('it says what goes where, and neither can be changed', (
    tester,
  ) async {
    await tester.openCutDispatch();
    expect(tester.titleBlock, ('露营椅', '卡其', 'SC-2612-0158'));
    expect(tester.values, {'从': '裁床', '送到': '顺发车缝、陈师傅', '发料日期': '12-30 今天'});
    for (final label in ['从', '送到']) {
      expect(tester.row(label).onTap, isNull);
      expect(tester.row(label).arrow, isFalse);
    }
    expect(
      [
        for (final row in tester.widgetList<QtyRow>(find.byType(QtyRow)))
          (row.label, row.note, row.limit, row.unit),
      ],
      [
        ('面片', '坐布　可发', 600, '片'),
        ('面片', '靠背　可发', 600, '片'),
        ('套片', '扶手套　可发', 1200, '片'),
        ('袋身', '收纳袋　可发', 0, '片'),
      ],
    );
  });

  testWidgets('a piece without a part has only 可发', (tester) async {
    await tester.openCutDispatch(cutTargetsReply(pieces: [('面片', '', 5)]));
    expect(tester.widget<QtyRow>(find.byType(QtyRow)).note, '可发');
  });

  testWidgets('pieces with nothing left cannot be filled in', (tester) async {
    await tester.openCutDispatch();
    await tester.tap(tester.boxAt(3), warnIfMissed: false);
    await tester.pump();
    expect(tester.testTextInput.isVisible, isFalse);
  });

  testWidgets('全部填上 fills what can be sent; more than that stops the button', (
    tester,
  ) async {
    await tester.openCutDispatch();
    expect((tester.sum, tester.canSubmit), (0, false));
    await tester.tap(find.text('全部填上'));
    await tester.pump();
    expect(tester.filled, [600, 600, 1200, 0]);
    expect((tester.sum, tester.canSubmit), (2400, true));
    await tester.fillAt({0: 601});
    expect((tester.sum, tester.canSubmit), (2401, false));
    await tester.fillAt({0: 1});
    expect(tester.canSubmit, isTrue);
  });

  testWidgets('submitting sends the pieces filled in, shows what was sent and '
      'goes back to 车缝单', (tester) async {
    final server = await tester.openCutDispatch();
    server.on(cutDispatch, dataReply({}));
    await tester.fillAt({0: 600, 1: 600, 2: 800});
    await tester.enterText(
      find.descendant(
        of: find.byType(InputRow),
        matching: find.byType(EditableText),
      ),
      ' 少一包 ',
    );
    await tester.submit();

    final sent = server.last(cutDispatch);
    expect(sent.headers['If-Match'], '"s-0158-v3"');
    expect(bodyOf(sent), {
      'actual_dispatch_date': '2026-12-30',
      'remark': '少一包',
      'source_kind': 'CUTTING',
      'inputs': [
        for (final (name, quantity) in [
          ('坐布面片', 600),
          ('靠背面片', 600),
          ('扶手套套片', 800),
        ])
          {'component_identity': 'c-$name', 'quantity': quantity},
      ],
    });

    expect(find.byType(RecordDonePage), findsOneWidget);
    final header = tester.widget<DoneHeader>(find.byType(DoneHeader));
    expect((header.label, header.total, header.unit), ('已登记', 2000, '片'));
    expect(
      (header.name, header.soft, header.number),
      ('露营椅', '卡其', 'SC-2612-0158'),
    );
    expect(tester.values, {'从': '裁床', '送到': '顺发车缝、陈师傅', '发料日期': '12-30'});
    expect(
      [
        for (final line in tester.widgetList<TableLine>(find.byType(TableLine)))
          (line.name, line.sub, line.values.single),
      ],
      [('面片', '坐布', 600), ('面片', '靠背', 600), ('套片', '扶手套', 800)],
    );

    final before = server.count(sewing);
    await tester.tap(find.text('完成'));
    await tester.settle();
    expect(find.byType(CutDispatchPage), findsNothing);
    expect(find.byType(SewingOrderPage), findsOneWidget);
    expect(server.count(sewing), greaterThan(before));
  });

  testWidgets('a merged order is filled in by colour and only the colours '
      'filled in are sent', (tester) async {
    final server = await tester.openMerged();
    server
      ..on(
        cutTargetsOf('s-1'),
        cutTargetsReply(
          factories: ['顺发车缝'],
          colors: {
            for (final shade in drawnShades) shade.color: [('面片', '坐布', 500)],
          },
        ),
      )
      ..on(cutDispatchOf('s-2'), dataReply({}));
    await tester.pressButton('发料');
    expect(tester.titleBlock, ('露营椅', '4 色', 'SC-2612-0171'));
    final groups = tester.widget<QtyGroups>(find.byType(QtyGroups)).groups;
    expect([for (final (head, _) in groups) head], ['卡其', '墨绿', '黑', '灰']);

    await tester.fillAt({1: 300, 2: 20});
    expect(tester.sum, 320);
    await tester.submit();
    final sent = server.last(cutDispatchOf('s-2'));
    expect(sent.headers['If-Match'], '"s-2-v3"');
    expect(bodyOf(sent), {
      'actual_dispatch_date': '2026-12-30',
      'remark': '',
      'products': [
        for (final (plan, quantity) in [('s-2', 300), ('s-3', 20)])
          {
            'plan_id': plan,
            'batches': [
              {
                'source_kind': 'CUTTING',
                'inputs': [
                  {'component_identity': 'c-坐布面片', 'quantity': quantity},
                ],
              },
            ],
          },
      ],
    });
    expect(
      [
        for (final line in tester.widgetList<TableLine>(find.byType(TableLine)))
          (line.name, line.sub, line.values.single),
      ],
      [('面片', '墨绿　坐布', 300), ('面片', '黑　坐布', 20)],
    );
  });

  testWidgets('a colour with no pieces to send has no title either', (
    tester,
  ) async {
    // 这一色的裁片全要丝印，走登记拉货。
    final server = await tester.openMerged();
    server.on(
      cutTargetsOf('s-1'),
      cutTargetsReply(
        colors: {
          '卡其': [],
          '墨绿': [('面片', '坐布', 500)],
        },
      ),
    );
    await tester.pressButton('发料');
    expect(find.text('卡其'), findsNothing);
    expect(find.text('墨绿'), findsOneWidget);
  });

  testWidgets("from one colour's page only that colour is asked for", (
    tester,
  ) async {
    final server = await tester.openMerged();
    server
      ..on(
        cutTargetsOf('s-2'),
        cutTargetsReply(
          colors: {
            '墨绿': [('面片', '坐布', 500)],
          },
        ),
      )
      ..on(cutDispatchOf('s-1'), dataReply({}));
    await tester.tap(find.text('墨绿'));
    await tester.settle();
    await tester.pressButton('发料');
    expect(server.last(cutTargetsOf('s-2')).query, {'only': '1'});
    expect(tester.titleBlock, ('露营椅', '墨绿', 'SC-2612-0171'));
    // 顶上已经写着颜色，不再分段。
    expect(
      tester.widget<QtyGroups>(find.byType(QtyGroups)).groups.single.$1,
      '',
    );
    await tester.fillAt({0: 5});
    await tester.submit();
    // 编的数据里这一款排第一，编号是 s-1；还是合单的写法。
    expect(bodyOf(server.last(cutDispatchOf('s-1'))), contains('products'));
  });

  for (final status in [409, 412]) {
    testWidgets('a $status says why, then asks again what can be sent', (
      tester,
    ) async {
      final server = await tester.openCutDispatch();
      server.on(
        cutDispatch,
        FakeReply(status, json: errorBody('“套片”裁床只剩 700 片可发。')),
      );
      await tester.fillAt({2: 800});
      await tester.submit();
      expect(
        (tester.dialog.title, tester.dialog.text),
        ('没登记上', '“套片”裁床只剩 700 片可发。'),
      );
      server
        ..replace(
          cutTargets,
          cutTargetsReply(
            pieces: [('面片', '坐布', 600), ('套片', '扶手套', 700)],
            version: 'v4',
          ),
        )
        ..replace(cutDispatch, dataReply({}));
      await tester.tap(find.text('知道了'));
      await tester.settle();
      expect(server.count(cutTargets), 2);
      // 填的数留着，超了的变红，改对了才能再发，用的是新的版本号。
      expect(tester.filled, [0, 800]);
      expect(tester.canSubmit, isFalse);
      await tester.fillAt({1: 700});
      await tester.submit();
      expect(server.last(cutDispatch).headers['If-Match'], '"s-0158-v4"');
      expect(find.byType(RecordDonePage), findsOneWidget);
    });
  }

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = await tester.openCutDispatch(const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    expect(find.byType(BottomBar), findsNothing);
    server.replace(cutTargets, cutTargetsReply());
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.byType(QtyRow), findsNWidgets(4));
  });

  testWidgets('back without sending returns to 车缝单', (tester) async {
    await tester.openCutDispatch();
    await tester.goBack();
    expect(find.byType(SewingOrderPage), findsOneWidget);
    expect(find.byType(AppDialog), findsNothing);
  });
}
