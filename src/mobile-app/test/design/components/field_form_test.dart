import 'package:erp/design/components/components.dart';
import 'package:erp/design/tokens.g.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

/// 车缝单发料、回货用到的几样。
void main() {
  const tokens = AppTokens();

  QtyRow row(
    String label, {
    int limit = 0,
    int value = 0,
    bool capped = true,
  }) => QtyRow(
    label: label,
    note: '还差',
    limit: limit,
    capped: capped,
    unit: '件',
    value: value,
    onChanged: (_) {},
  );

  Color borderOf(WidgetTester tester) {
    final box = tester.widget<Container>(
      find
          .ancestor(
            of: find.byType(EditableText),
            matching: find.byType(Container),
          )
          .first,
    );
    return ((box.decoration! as BoxDecoration).border! as Border).top.color;
  }

  testWidgets('two buttons at the bottom share the width, the left one is '
      'light', (tester) async {
    final pressed = <String>[];
    await tester.pumpComponents([
      BottomBar(
        child: ButtonRow(
          children: [
            PrimaryButton(
              label: '发料',
              light: true,
              onPressed: () => pressed.add('发料'),
            ),
            PrimaryButton(label: '回货', onPressed: () => pressed.add('回货')),
          ],
        ),
      ),
    ]);
    final [left, right] = [
      for (final label in ['发料', '回货'])
        tester.getRect(
          find.ancestor(
            of: find.text(label),
            matching: find.byType(PrimaryButton),
          ),
        ),
    ];
    expect(left.width, right.width);
    expect(right.left - left.right, 12);
    expect((left.left, right.right), (16, 390 - 16));
    expect(tester.widget<Text>(find.text('发料')).style?.color, tokens.accent);
    expect(tester.widget<Text>(find.text('回货')).style?.color, tokens.paper);
    await tester.tap(find.text('发料'));
    await tester.tap(find.text('回货'));
    expect(pressed, ['发料', '回货']);
  });

  testWidgets('a QtyRow without a cap never reddens and never closes', (
    tester,
  ) async {
    await tester.pumpComponents([row('坐布', capped: false)]);
    await tester.showKeyboard(find.byType(EditableText));
    expect(tester.testTextInput.isVisible, isTrue);
    FocusManager.instance.primaryFocus?.unfocus();

    await tester.pumpComponents([
      row('收纳袋', limit: 400, value: 450, capped: false),
    ]);
    expect(borderOf(tester), tokens.boxLine);
    expect(
      tester.widget<Text>(find.textContaining('还差')).style?.color,
      tokens.t2,
    );
  });

  testWidgets('QtyGroups puts a small title above each group and lines only '
      'inside a group', (tester) async {
    await tester.pumpComponents([
      SectionBlock(
        title: '本次回货',
        children: [
          QtyGroups([
            ('卡其', [row('坐布', capped: false), row('靠背', capped: false)]),
            ('墨绿', [row('坐布', capped: false)]),
          ]),
        ],
      ),
    ]);
    expect(find.text('卡其'), findsOneWidget);
    expect(tester.widget<Text>(find.text('墨绿')).style?.color, tokens.t2);
    final lines = find.byWidgetPredicate(
      (widget) => widget is ColoredBox && widget.color == tokens.line,
    );
    expect(lines, findsOneWidget);
    // 小标题下面的第一行贴得近一点。
    final rows = find.byType(QtyRow);
    expect(
      tester.getSize(rows.at(1)).height - tester.getSize(rows.at(0)).height,
      3,
    );
  });

  testWidgets('QtyGroups with one unnamed group is just its rows', (
    tester,
  ) async {
    await tester.pumpComponents([
      QtyGroups([
        ('', [row('坐布'), row('靠背')]),
      ]),
    ]);
    final rows = find.byType(QtyRow);
    expect(tester.getTopLeft(rows.first).dy, 0);
    expect(tester.getSize(rows.at(0)), tester.getSize(rows.at(1)));
  });

  testWidgets('a dialog can list several lines', (tester) async {
    await tester.pumpComponents([
      AppDialog(
        title: '比还差的多',
        strong: '扶手套　多 10 件\n收纳袋　多 50 件',
        accept: '照这个登记',
        onAccept: () {},
      ),
    ]);
    final words = find.textContaining('扶手套');
    expect(
      tester.getSize(words).height,
      2 * tokens.text.dialogText.fontSize! * 1.5,
    );
  });
}
