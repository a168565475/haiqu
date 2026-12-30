import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/design/theme.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

void main() {
  final tokens = buildTheme().extension<AppTokens>()!;
  final clear = find.byWidgetPredicate(
    (widget) => widget is AppIcon && widget.name == AppIcons.clear,
  );

  Color? colorOf(WidgetTester tester, String text) =>
      tester.widget<Text>(find.text(text)).style?.color;

  OrderTicket ticket({int done = 880, int outOf = 1200, VoidCallback? onTap}) =>
      OrderTicket(
        name: '月亮椅',
        soft: '墨绿',
        number: 'SC-2612-0147',
        factories: '永兴丝印',
        done: done,
        outOf: outOf,
        side: '超 3 天',
        tone: 'danger',
        onTap: onTap,
      );

  testWidgets('tabs, the chip and tickets', (tester) async {
    await tester.pumpComponents([
      SubTabs(
        items: const [SubTab('丝印', 6), SubTab('车缝', 4)],
        selected: 0,
        onTap: (_) {},
      ),
      ChipBar(
        children: [ToggleChip(label: '只看超期', on: false, onChanged: (_) {})],
      ),
      TicketList(
        children: [
          ticket(),
          const OrderTicket(
            name: '折叠椅',
            soft: '黑',
            number: 'SC-2612-0152',
            factories: '台州市路桥区永兴丝网印刷加工厂（二车间）',
            done: 2400,
            outOf: 2400,
            side: '12-30 交',
          ),
          const OrderTicket(
            name: '沙滩椅',
            soft: '蓝白条',
            number: 'SC-2612-0155',
            factories: '宏达印花',
            done: 0,
            outOf: 600,
            side: '01-04 交',
          ),
        ],
      ),
      ChipBar(
        children: [ToggleChip(label: '只看超期', on: true, onChanged: (_) {})],
      ),
    ]);
    await expectShot(tester, components, 'order_tickets');
  });

  testWidgets('the search bar and results under their craft', (tester) async {
    final typed = TextEditingController(text: '0158');
    await tester.pumpComponents([
      NavBar.search(
        controller: typed,
        hint: '任务单号、产品、颜色',
        onBack: () {},
        onChanged: (_) {},
      ),
      TicketList(title: '丝印', children: [ticket()]),
      TicketList(title: '车缝', children: [ticket(done: 1200)]),
      NavBar.search(
        controller: TextEditingController(),
        hint: '任务单号、产品、颜色',
        onBack: () {},
        onChanged: (_) {},
      ),
    ]);
    await expectShot(tester, components, 'order_search');
  });

  testWidgets('the head of an order and its tables', (tester) async {
    await tester.pumpComponents([
      const NavBar(title: '丝印单', onBack: _nothing, line: NavLine.none),
      const SectionList(
        children: [
          OrderHero(
            name: '月亮椅',
            soft: '墨绿',
            number: 'SC-2612-0147',
            factories: '永兴丝印',
            side: '超 3 天',
            tone: 'danger',
            done: 880,
            doneLabel: '已回',
            outOf: 1200,
            outOfLabel: '已发',
            missing: 320,
            missingLabel: '还差',
          ),
          SectionBlock(
            title: '裁片',
            children: [
              DetailTable(
                columns: ['部位', '已发', '已回', '还差'],
                rows: [
                  TableLine('前幅', values: [300, 300], missing: 0),
                  TableLine('侧片', values: [600, 280], missing: 320),
                ],
              ),
            ],
          ),
          SectionBlock(
            title: '部位',
            children: [
              DetailTable(
                columns: ['', '计划', '已回', '还差'],
                rows: [
                  TableLine('坐布', sub: '顺发车缝', values: [600, 600], missing: 0),
                  TableLine(
                    '扶手套',
                    sub: '陈师傅',
                    values: [600, 400],
                    missing: 200,
                  ),
                ],
              ),
            ],
          ),
          SectionBlock(
            title: '拉货记录',
            count: 2,
            children: [
              ListRow(
                title: '拉走 580 件',
                sub: '张伟　送到顺发车缝',
                subNumber: 'CF-2612-0093',
                side: '12-27',
              ),
              ListRow(
                title: '回货 800 件',
                sub: '坐布 200　靠背 200　扶手套 200　收纳袋 200',
                side: '12-28',
              ),
            ],
          ),
        ],
      ),
    ], height: 1200);
    await expectShot(tester, components, 'order_detail');
  });

  testWidgets('a todo row with a colour and a tail', (tester) async {
    await tester.pumpComponents([
      const SectionBlock(
        title: '超期没回',
        count: 2,
        children: [
          ListRow(
            title: '月亮椅',
            soft: '墨绿',
            tail: '丝印还差 320',
            number: 'SC-2612-0147',
            sub: '永兴丝印',
            side: '超 3 天',
            tone: 'danger',
          ),
          ListRow(
            title: '折叠椅',
            soft: '黑',
            tail: '丝印已回齐',
            number: 'SC-2612-0152',
            sub: '台州市路桥区永兴丝网印刷加工厂（二车间）',
            side: '12-30 交',
          ),
        ],
      ),
    ]);
    await expectShot(tester, components, 'order_todo_rows');
  });

  testWidgets('OrderTicket greys a zero and turns the bar green when full', (
    tester,
  ) async {
    Color bar() =>
        tester.widget<ProgressBar>(find.byType(ProgressBar)).fill(tokens);

    await tester.pumpComponents([ticket(done: 0)]);
    expect(colorOf(tester, '0'), tokens.t3);
    expect(bar(), tokens.ink);

    await tester.pumpComponents([ticket()]);
    expect(colorOf(tester, '880'), tokens.ink);
    expect(bar(), tokens.ink);

    await tester.pumpComponents([ticket(done: 1200)]);
    expect(bar(), tokens.green);
  });

  testWidgets('a ticket without a number starts with the factories', (
    tester,
  ) async {
    await tester.pumpComponents([
      const OrderTicket(
        name: '卡其',
        soft: '',
        number: '',
        factories: '顺发车缝',
        done: 1800,
        outOf: 2400,
        side: '01-02 交',
      ),
    ]);
    expect(
      tester.getTopLeft(find.text('顺发车缝')).dx,
      tester.getTopLeft(find.text('卡其')).dx,
    );
  });

  testWidgets('without a factory the date follows the number', (tester) async {
    Future<double> gap(Widget widget, String number) async {
      await tester.pumpComponents([widget]);
      return tester.getTopLeft(find.text('01-02 交')).dx -
          tester.getTopRight(find.text(number)).dx;
    }

    expect(
      await gap(
        const OrderTicket(
          name: '露营椅',
          soft: '卡其',
          number: 'SC-2612-0158',
          factories: '',
          done: 0,
          outOf: 10,
          side: '01-02 交',
        ),
        'SC-2612-0158',
      ),
      tokens.space.ticketMetaGap,
    );
    expect(
      await gap(
        const OrderHero(
          name: '露营椅',
          soft: '卡其',
          number: 'SC-2612-0158',
          factories: '',
          side: '01-02 交',
          done: 0,
          doneLabel: '已回',
          outOf: 10,
          outOfLabel: '计划',
          missing: 10,
          missingLabel: '还差',
        ),
        'SC-2612-0158',
      ),
      tokens.space.ticketMetaGap,
    );
  });

  testWidgets('a bar never runs past its end', (tester) async {
    for (final (done, outOf, part) in [
      (1300, 1200, 1.0),
      (0, 0, 0.0),
      (5, 0, 1.0),
      (300, 1200, 0.25),
    ]) {
      expect(ProgressBar(done: done, outOf: outOf, height: 4).part, part);
    }
  });

  testWidgets('an order with nothing sent yet is not called full', (
    tester,
  ) async {
    await tester.pumpComponents([ticket(done: 0, outOf: 0)]);
    final bar = tester.widget<ProgressBar>(find.byType(ProgressBar));
    expect(bar.fill(tokens), tokens.ink);
  });

  testWidgets('tapping a ticket opens it', (tester) async {
    var taps = 0;
    await tester.pumpComponents([ticket(onTap: () => taps++)]);
    await tester.tap(find.byType(OrderTicket));
    expect(taps, 1);
  });

  testWidgets('tapping a craft tab reports which one', (tester) async {
    int? tapped;
    await tester.pumpComponents([
      SubTabs(
        items: const [SubTab('丝印', 6), SubTab('车缝', null)],
        selected: 0,
        onTap: (index) => tapped = index,
      ),
    ]);
    await tester.tap(find.textContaining('车缝'));
    expect(tapped, 1);
  });

  testWidgets('ToggleChip flips and reports', (tester) async {
    bool? now;
    for (final on in [false, true]) {
      await tester.pumpComponents([
        ToggleChip(label: '只看超期', on: on, onChanged: (value) => now = value),
      ]);
      await tester.tap(find.text('只看超期'));
      expect(now, !on);
    }
  });

  testWidgets('a head with nothing missing has no 还差 line', (tester) async {
    await tester.pumpComponents([
      const OrderHero(
        name: '月亮椅',
        soft: '墨绿',
        number: 'SC-2612-0147',
        factories: '永兴丝印',
        side: '12-30 交',
        done: 1200,
        doneLabel: '已回',
        outOf: 1200,
        outOfLabel: '已发',
        missing: 0,
        missingLabel: '还差',
      ),
    ]);
    expect(find.textContaining('还差'), findsNothing);
  });

  testWidgets('what is missing is red, nothing missing is faint', (
    tester,
  ) async {
    await tester.pumpComponents([
      const DetailTable(
        columns: ['部位', '已发', '还差'],
        rows: [
          TableLine('前幅', values: [300], missing: 0),
          TableLine('侧片', values: [600], missing: 320),
        ],
      ),
    ]);
    expect(colorOf(tester, '0'), tokens.t3);
    expect(colorOf(tester, '320'), tokens.red);
    expect(colorOf(tester, '600'), tokens.ink);
  });

  testWidgets('the search bar clears itself and says so', (tester) async {
    final typed = TextEditingController(text: '0158');
    final reported = <String>[];
    await tester.pumpComponents([
      NavBar.search(
        controller: typed,
        hint: '任务单号、产品、颜色',
        onBack: () {},
        onChanged: reported.add,
      ),
    ]);
    expect(find.text('任务单号、产品、颜色'), findsNothing);
    await tester.tap(clear);
    await tester.pump();
    expect(typed.text, '');
    expect(reported, ['']);
    expect(find.text('任务单号、产品、颜色'), findsOneWidget);
    expect(clear, findsNothing);
  });

  testWidgets('a detail page draws the line under the bar once scrolled', (
    tester,
  ) async {
    tester.usePhone();
    await tester.pumpWidget(
      MaterialApp(
        theme: testTheme(),
        home: AppPage(
          header: const NavBar(
            title: '车缝单',
            onBack: _nothing,
            line: NavLine.whenScrolled,
          ),
          children: const [SizedBox(height: 2000)],
        ),
      ),
    );
    bool lined() =>
        tester
            .widget<Container>(
              find
                  .descendant(
                    of: find.byType(NavBar),
                    matching: find.byType(Container),
                  )
                  .first,
            )
            .foregroundDecoration !=
        null;
    expect(lined(), isFalse);
    await tester.drag(find.byType(AppPage), const Offset(0, -200));
    await tester.pump();
    expect(lined(), isTrue);
    await tester.drag(find.byType(AppPage), const Offset(0, 400));
    await tester.pumpAndSettle();
    expect(lined(), isFalse);
  });

  testWidgets('larger system text does not overflow', (tester) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpComponents([
      SubTabs(
        items: const [SubTab('丝印', 6), SubTab('车缝', 4)],
        selected: 0,
        onTap: (_) {},
      ),
      ticket(done: 12800, outOf: 123000),
      const OrderHero(
        name: '折叠便携式露营月亮椅加厚款',
        soft: '深海蓝拼卡其',
        number: 'SC-2612-0147',
        factories: '台州市路桥区永兴丝网印刷加工厂（二车间）',
        side: '超 13 天',
        tone: 'danger',
        done: 123000,
        doneLabel: '已回',
        outOf: 124000,
        outOfLabel: '已发',
        missing: 1000,
        missingLabel: '还差',
      ),
      const DetailTable(
        columns: ['', '计划', '已回', '还差'],
        rows: [
          TableLine(
            '左侧扶手加固套片',
            sub: '台州市路桥区永兴丝网印刷加工厂',
            values: [123000, 123000],
            missing: 123000,
          ),
        ],
      ),
    ]);
    expect(tester.takeException(), isNull);
  });
}

void _nothing() {}
