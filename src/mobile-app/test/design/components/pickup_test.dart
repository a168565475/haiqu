import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/design/theme.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

/// 一行数量，填的数自己记着，和页面里一样。
class _Quantity extends StatefulWidget {
  const _Quantity({
    required this.limit,
    this.value = 0,
    this.locked = false,
    this.onChanged,
  });

  final int limit;
  final int value;
  final bool locked;
  final ValueChanged<int>? onChanged;

  @override
  State<_Quantity> createState() => _QuantityState();
}

class _QuantityState extends State<_Quantity> {
  late int _value = widget.value;

  @override
  Widget build(BuildContext context) => Column(
    children: [
      QtyRow(
        label: '扶手套',
        note: '可拉',
        limit: widget.limit,
        unit: '件',
        value: _value,
        locked: widget.locked,
        onChanged: (value) {
          setState(() => _value = value);
          widget.onChanged?.call(value);
        },
      ),
      LinkText('全部填上', onTap: () => setState(() => _value = widget.limit)),
    ],
  );
}

QtyRow _row(String label, int limit, int value) => QtyRow(
  label: label,
  note: '可拉',
  limit: limit,
  unit: '件',
  value: value,
  onChanged: (_) {},
);

void main() {
  final tokens = buildTheme().extension<AppTokens>()!;
  final box = find
      .ancestor(
        of: find.byType(EditableText),
        matching: find.byWidgetPredicate(
          (widget) => widget is Container && widget.decoration != null,
        ),
      )
      .first;

  Border borderOf(WidgetTester tester) =>
      (tester.widget<Container>(box).decoration! as BoxDecoration).border!
          as Border;

  testWidgets('the pickup form', (tester) async {
    await tester.pumpComponents([
      SectionList(
        children: [
          SectionBlock(
            lead: const TitleBlock(
              name: '露营椅',
              soft: '卡其',
              number: 'SC-2612-0158',
            ),
            children: [
              KvRow.value(
                label: '从',
                value: const [KvText('永兴丝印')],
                onTap: () {},
              ),
              KvRow.value(
                label: '送到',
                value: const [KvText('顺发车缝'), KvNumber('CF-2612-0101')],
                onTap: () {},
              ),
            ],
          ),
          SectionBlock(
            title: '本次拉走',
            action: LinkText('全部填上', onTap: () {}),
            children: [
              _row('坐布', 400, 400),
              _row('靠背', 400, 0),
              _row('扶手套', 280, 300),
              _row('收纳袋', 0, 0),
            ],
          ),
          SectionBlock(
            children: [
              KvRow.value(
                label: '拉货日期',
                value: const [KvNumber('12-29'), KvText('今天')],
                onTap: () {},
              ),
              InputRow(
                label: '备注',
                controller: TextEditingController(),
                hint: '可以不填',
              ),
              InputRow(
                label: '备注',
                controller: TextEditingController(text: '少一包'),
                hint: '可以不填',
              ),
              const KvRow.value(label: '从', value: [KvText('永兴丝印')]),
            ],
          ),
        ],
      ),
      const BottomBar(
        sumLabel: '合计',
        sum: 1100,
        child: PrimaryButton(label: '登记拉货'),
      ),
      BottomBar(
        note: '没收到结果，再按一次不会登记重复',
        sumLabel: '合计',
        sum: 1000,
        child: PrimaryButton(label: '登记拉货', onPressed: () {}),
      ),
    ], height: 1200);
    await expectShot(tester, components, 'pickup_form');
  });

  testWidgets('a quantity being typed', (tester) async {
    await tester.pumpComponents([_row('扶手套', 280, 200)]);
    await tester.showKeyboard(find.byType(EditableText));
    await tester.pump();
    expect(borderOf(tester).top.color, tokens.accent);
    await expectShot(tester, components, 'pickup_quantity_focus');
  });

  testWidgets('the sheet to choose from', (tester) async {
    await tester.pumpComponents([
      PickSheet(
        title: '送到',
        children: [
          PickRow(
            title: '露营椅',
            soft: '卡其',
            sub: '顺发车缝',
            number: 'CF-2612-0101',
            value: 1230,
            valueLabel: '可拉',
            selected: true,
            onTap: () {},
          ),
          PickRow(
            title: '露营椅',
            soft: '军绿',
            sub: '顺发车缝、陈师傅',
            number: 'CF-2612-0102',
            value: 600,
            valueLabel: '可拉',
            onTap: () {},
          ),
          const PickRow(title: '露营椅', soft: '黑', sub: '还没有车缝单'),
        ],
      ),
    ]);
    await expectShot(tester, components, 'pick_sheet');
  });

  testWidgets('the head of the done page', (tester) async {
    await tester.pumpComponents([
      const DoneHeader(
        label: '已登记',
        total: 1000,
        unit: '件',
        name: '露营椅',
        soft: '卡其',
        number: 'SC-2612-0158',
      ),
      const SectionBlock(
        gutter: true,
        children: [
          KvRow.value(label: '拉货日期', value: [KvNumber('12-29')]),
        ],
      ),
      const SectionBlock(
        gutter: true,
        children: [
          DetailTable(
            rows: [
              TableLine('坐布', values: [400]),
              TableLine('靠背', values: [400]),
            ],
          ),
        ],
      ),
    ]);
    await expectShot(tester, components, 'done_header');
  });

  testWidgets('a dialog that tries stays open until it knows', (tester) async {
    DialogAnswer? answer;
    final notes = <String?>['没收到结果', null];
    tester.usePhone();
    await tester.pumpWidget(
      MaterialApp(
        theme: testTheme(),
        home: Builder(
          builder: (context) => LinkText(
            '打开',
            onTap: () async => answer = await showAppDialog(
              context,
              title: '上次那一笔没登记上',
              reject: '不登记了',
              accept: '再登记一次',
              onAccept: () async => notes.removeAt(0),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pump();
    await tester.tap(find.text('再登记一次'));
    await tester.pump();
    final note = tester.widget<Text>(find.text('没收到结果'));
    expect(note.style?.color, tokens.red);
    expect(answer, isNull);
    await tester.tap(find.text('再登记一次'));
    await tester.pump();
    expect(find.byType(AppDialog), findsNothing);
    expect(answer, DialogAnswer.accept);
  });

  testWidgets('the two dialogs', (tester) async {
    await tester.pumpComponents([
      AppDialog(
        title: '没登记上',
        text: '“扶手套”只剩 180 件可拉。',
        accept: '知道了',
        onAccept: () {},
      ),
      AppDialog(
        title: '上次那一笔没登记上',
        strong: '露营椅 卡其　拉走 1000 件',
        text: '永兴丝印 送到 顺发车缝　12-29',
        reject: '不登记了',
        onReject: () {},
        accept: '再登记一次',
        onAccept: () {},
      ),
    ]);
    await expectShot(tester, components, 'dialogs');
  });

  testWidgets('QtyRow accepts digits only and reports the number', (
    tester,
  ) async {
    final reported = <int>[];
    await tester.pumpComponents([
      _Quantity(limit: 280, onChanged: reported.add),
    ]);
    await tester.enterText(find.byType(EditableText), '1a2.b');
    expect(reported.last, 12);
    await tester.enterText(find.byType(EditableText), '007');
    expect(reported.last, 7);
    await tester.enterText(find.byType(EditableText), '');
    expect(reported.last, 0);
    await tester.enterText(find.byType(EditableText), '-');
    expect(reported.last, 0);
  });

  testWidgets('QtyRow follows a number set from outside', (tester) async {
    await tester.pumpComponents([const _Quantity(limit: 280)]);
    expect(find.text('0'), findsOneWidget);
    await tester.tap(find.text('全部填上'));
    await tester.pump();
    expect(
      tester.widget<EditableText>(find.byType(EditableText)).controller.text,
      '280',
    );
    expect(find.text('0'), findsNothing);
  });

  testWidgets('wherever a filled box is tapped, typing goes on at the end', (
    tester,
  ) async {
    // “全部填上”以后点进去改：光标停在数字前面的话，按删除什么都删不掉。
    await tester.pumpComponents([const _Quantity(limit: 9999, value: 1200)]);
    final number = tester.getRect(find.byType(EditableText));
    for (final spot in [number.centerRight, number.centerLeft, number.center]) {
      await tester.tapAt(
        Offset(spot.dx.clamp(number.left + 1, number.right - 6), spot.dy),
      );
      await tester.pump(const Duration(milliseconds: 400));
      final input = tester.widget<EditableText>(find.byType(EditableText));
      expect(input.controller.selection.baseOffset, 4);
    }
  });

  testWidgets('QtyRow in the bad state reddens the box and the 可拉 line', (
    tester,
  ) async {
    await tester.pumpComponents([const _Quantity(limit: 280, value: 280)]);
    expect(borderOf(tester).top.color, tokens.boxLine);

    await tester.enterText(find.byType(EditableText), '281');
    await tester.pump();
    expect(borderOf(tester).top.color, tokens.red);
    final note = tester.widget<Text>(find.textContaining('可拉'));
    expect(note.style?.color, tokens.red);
  });

  testWidgets('a disabled QtyRow cannot be focused', (tester) async {
    await tester.pumpComponents([const _Quantity(limit: 0)]);
    await tester.tap(box, warnIfMissed: false);
    await tester.pump();
    expect(tester.testTextInput.isVisible, isFalse);
  });

  testWidgets('a row that ran out can still be emptied', (tester) async {
    // 填了 200 以后别人拉光了：框要能改，不然这一笔再也登记不了。
    await tester.pumpComponents([const _Quantity(limit: 0, value: 200)]);
    expect(borderOf(tester).top.color, tokens.red);
    await tester.enterText(find.byType(EditableText), '');
    await tester.pump();
    expect(borderOf(tester).top.color, tokens.floor);
  });

  testWidgets('a locked QtyRow looks the same but cannot be focused', (
    tester,
  ) async {
    await tester.pumpComponents([
      const _Quantity(limit: 280, value: 200, locked: true),
    ]);
    await tester.tap(box, warnIfMissed: false);
    await tester.pump();
    expect(tester.testTextInput.isVisible, isFalse);
    expect(borderOf(tester).top.color, tokens.boxLine);
  });

  testWidgets('PickRow marked no cannot be chosen', (tester) async {
    var taps = 0;
    await tester.pumpComponents([
      const PickRow(title: '露营椅', soft: '黑', sub: '还没有车缝单'),
      PickRow(title: '折叠椅', sub: '顺发车缝', onTap: () => taps++),
    ]);
    await tester.tap(find.textContaining('露营椅'), warnIfMissed: false);
    expect(taps, 0);
    await tester.tap(find.textContaining('折叠椅'));
    expect(taps, 1);
  });

  testWidgets('a sheet gives back what was chosen, or nothing when closed', (
    tester,
  ) async {
    final chosen = <String?>[];
    tester.usePhone();
    await tester.pumpWidget(
      MaterialApp(
        theme: testTheme(),
        home: Builder(
          builder: (context) => LinkText(
            '打开',
            onTap: () async => chosen.add(
              await showPickSheet<String>(
                context,
                title: '从',
                rows: (choose) => [
                  PickRow(title: '永兴丝印', onTap: () => choose('永兴')),
                ],
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pump();
    await tester.tap(find.text('永兴丝印'));
    await tester.pump();
    expect(find.byType(PickSheet), findsNothing);

    await tester.tap(find.text('打开'));
    await tester.pump();
    await tester.tapAt(const Offset(195, 100));
    await tester.pump();
    expect(find.byType(PickSheet), findsNothing);
    expect(chosen, ['永兴', null]);
  });

  testWidgets('AppDialog with two buttons fires the right one', (tester) async {
    final fired = <String>[];
    await tester.pumpComponents([
      AppDialog(
        title: '上次那一笔没登记上',
        reject: '不登记了',
        onReject: () => fired.add('不登记了'),
        accept: '再登记一次',
        onAccept: () => fired.add('再登记一次'),
      ),
    ]);
    await tester.tap(find.text('不登记了'));
    expect(fired, ['不登记了']);
    await tester.tap(find.text('再登记一次'));
    expect(fired, ['不登记了', '再登记一次']);
  });

  testWidgets('a dialog with a choice cannot be closed with the back key', (
    tester,
  ) async {
    tester.usePhone();
    await tester.pumpWidget(
      MaterialApp(
        theme: testTheme(),
        home: Builder(
          builder: (context) => LinkText(
            '打开',
            onTap: () => showAppDialog(
              context,
              title: '上次那一笔没登记上',
              reject: '不登记了',
              accept: '再登记一次',
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pump();
    await tester.binding.handlePopRoute();
    await tester.pump();
    expect(find.text('上次那一笔没登记上'), findsOneWidget);
  });

  testWidgets('a dialog stays until a button is pressed', (tester) async {
    DialogAnswer? answer;
    tester.usePhone();
    await tester.pumpWidget(
      MaterialApp(
        theme: testTheme(),
        home: Builder(
          builder: (context) => LinkText(
            '打开',
            onTap: () async => answer = await showAppDialog(
              context,
              title: '没登记上',
              accept: '知道了',
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pump();
    await tester.tapAt(const Offset(195, 60));
    await tester.pump();
    expect(find.text('没登记上'), findsOneWidget);
    await tester.tap(find.text('知道了'));
    await tester.pump();
    expect(find.text('没登记上'), findsNothing);
    expect(answer, DialogAnswer.accept);
  });

  testWidgets(
    'KvRow with an input reports what is typed and shows the placeholder when '
    'empty',
    (tester) async {
      final typed = TextEditingController();
      String? reported;
      await tester.pumpComponents([
        InputRow(
          label: '备注',
          controller: typed,
          hint: '可以不填',
          onChanged: (text) => reported = text,
        ),
      ]);
      expect(find.text('可以不填'), findsOneWidget);
      await tester.enterText(find.byType(EditableText), '少一包');
      await tester.pump();
      expect(reported, '少一包');
      expect(find.text('可以不填'), findsNothing);
    },
  );

  testWidgets('a value row without onTap can still draw the arrow', (
    tester,
  ) async {
    await tester.pumpComponents([
      const KvRow.value(label: '从', value: [KvText('永兴丝印')], arrow: true),
    ]);
    expect(find.byType(AppIcon), findsOneWidget);
    await tester.pumpComponents([
      const KvRow.value(label: '从', value: [KvText('永兴丝印')]),
    ]);
    expect(find.byType(AppIcon), findsNothing);
  });

  testWidgets('larger system text does not overflow', (tester) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpComponents([
      _row('左侧扶手加固套片加长款', 123000, 123000),
      const KvRow.value(
        label: '送到',
        value: [KvText('台州市路桥区永兴车缝加工厂、陈师傅'), KvNumber('CF-2612-0101')],
        arrow: true,
      ),
      BottomBar(
        note: '没收到结果，再按一次不会登记重复',
        sumLabel: '合计',
        sum: 123000,
        child: PrimaryButton(label: '登记拉货', onPressed: () {}),
      ),
      const DoneHeader(
        label: '已登记',
        total: 123000,
        unit: '件',
        name: '折叠便携式露营月亮椅加厚款',
        soft: '深海蓝拼卡其',
        number: 'SC-2612-0158',
      ),
    ]);
    expect(tester.takeException(), isNull);
  });
}
