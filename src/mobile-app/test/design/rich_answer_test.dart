import 'package:erp/design/components/components.dart';
import 'package:erp/design/tokens.g.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/phone.dart';

/// 写成一行好比对：加粗的括在【】里。
String flat(List<AnswerSpan> spans) =>
    [for (final span in spans) span.bold ? '【${span.text}】' : span.text].join();

String shape(AnswerBlock block) => switch (block) {
  AnswerText(:final spans, heading: true) => '标题 ${flat(spans)}',
  AnswerText(:final spans) => '段 ${flat(spans)}',
  AnswerList(:final items) =>
    '列表 ${[for (final item in items) '${item.mark}${flat(item.spans)}'].join('|')}',
  AnswerPairs(:final items) =>
    '两栏 ${[for (final item in items) '${item.term}=${flat(item.spans)}'].join('|')}',
  AnswerTable(:final head, :final rows) =>
    '表 ${[
      for (final row in [head, ...rows]) [for (final cell in row) flat(cell)].join(','),
    ].join('|')}',
};

List<String> read(String text) => [
  for (final block in parseAnswer(text)) shape(block),
];

void main() {
  const tokens = AppTokens();

  group('parseAnswer', () {
    test('nothing is nothing', () {
      expect(read(''), isEmpty);
      expect(read('\n \n'), isEmpty);
    });

    test('bold, line breaks and paragraphs', () {
      expect(read('月亮椅 **1200** 件，**12-31** 交。\n还没发料。\n\n第二段'), [
        '段 月亮椅 【1200】 件，【12-31】 交。\n还没发料。',
        '段 第二段',
      ]);
      expect(read('第一行\r\n第二行'), ['段 第一行\n第二行']);
    });

    test('a heading is a bold line', () {
      expect(read('## 超期的\n有 3 张'), ['标题 超期的', '段 有 3 张']);
      expect(read('#### 外发'), ['标题 外发']);
    });

    test('lists with and without numbers', () {
      expect(read('有这些：\n- 坐布还差 320 件\n- **靠背**回齐了\n* 套片没发'), [
        '段 有这些：',
        '列表 •坐布还差 320 件|•【靠背】回齐了|•套片没发',
      ]);
      expect(read('1. 先点外发\n2、 选加工厂\n10) 保存'), ['列表 1.先点外发|2.选加工厂|10.保存']);
      expect(read('- 甲\n1. 乙'), ['列表 •甲', '列表 1.乙']);
      expect(read('- 甲\n\n- 乙'), ['列表 •甲|•乙']);
    });

    test('a list of 词：话 becomes two columns, only when every line is one', () {
      expect(read('- 裁剪：做完了\n- **丝印**：回了 880，还差 320\n- 车缝: 还没发料'), [
        '两栏 裁剪=做完了|丝印=回了 880，还差 320|车缝=还没发料',
      ]);
      expect(read('- 裁剪：做完了\n- 丝印回了 880'), ['列表 •裁剪：做完了|•丝印回了 880']);
      // 太长的不是一个词，数字后面的冒号是时间。
      expect(read('- 昨天下午问过的那一张单：做完了'), ['列表 •昨天下午问过的那一张单：做完了']);
      expect(read('- 9:30 开会'), ['列表 •9:30 开会']);
      expect(read('- 裁剪：'), ['列表 •裁剪：']);
      expect(read('- 明天8:00 前交'), ['列表 •明天8:00 前交']);
      expect(read('- http://a.cn'), ['列表 •http://a.cn']);
    });

    test('tables, with an aligning line and missing cells', () {
      expect(
        read(
          '这周 3 张\n| 单号 | 加工厂 | 还差 |\n|:---|---|---:|\n'
          '| SC-2612-0147 | **永兴丝印** | 320 |\n| SC-2612-0150 | 顺发车缝 |\n完了',
        ),
        [
          '段 这周 3 张',
          '表 单号,加工厂,还差|SC-2612-0147,【永兴丝印】,320|SC-2612-0150,顺发车缝,',
          '段 完了',
        ],
      );
      // 多出来的格也要，不能丢字。
      expect(read('|甲|\n|--|\n|1|2|'), ['表 甲,|1,2']);
      // 还没写完的表格先当字。
      expect(read('| 单号 | 还差 |'), ['段 | 单号 | 还差 |']);
    });

    test('what it does not know stays as it was written', () {
      expect(read('> 引用\n`代码` 和 [链接](x)\n---\n<b>x</b> **没写完'), [
        '段 > 引用\n`代码` 和 [链接](x)\n---\n<b>x</b> **没写完',
      ]);
      expect(read('-没有空格\n#也没有'), ['段 -没有空格\n#也没有']);
    });
  });

  /// 画出来的字里，能点的那几个和点了会怎样。
  Map<String, GestureRecognizer> tappable(WidgetTester tester) {
    final found = <String, GestureRecognizer>{};
    for (final text in tester.widgetList<RichText>(find.byType(RichText))) {
      text.text.visitChildren((span) {
        if (span case TextSpan(:final text?, :final recognizer?)) {
          expect(span.style?.color, tokens.accent);
          found[text] = recognizer;
        }
        return true;
      });
    }
    return found;
  }

  testWidgets('the numbers given can be tapped wherever they stand', (
    tester,
  ) async {
    final tapped = <String>[];
    await tester.pumpComponents([
      RichAnswer(
        '先看 HT26001，再看 **ht26002**；HT26001-2 是另一张，XHT26001 也不是。\n'
        '- HT26001 还差 3\n\n| 单号 |\n|--|\n| HT26002 |',
        links: const ['HT26001', 'HT26002'],
        onLink: tapped.add,
      ),
    ]);
    final links = tappable(tester);
    expect(links.keys, unorderedEquals(['HT26001', 'ht26002', 'HT26002']));
    for (final link in links.values) {
      (link as TapGestureRecognizer).onTap!();
    }
    // 交出去的是给进来的那个写法。
    expect(tapped.toSet(), {'HT26001', 'HT26002'});
  });

  testWidgets('without links nothing can be tapped', (tester) async {
    await tester.pumpComponents([const RichAnswer('HT26001 还差 3')]);
    expect(tappable(tester), isEmpty);
  });

  testWidgets('a wide table slides inside its card', (tester) async {
    final long = '台州市路桥区永兴丝网印刷加工厂（二车间）十二月第二批返工' * 3;
    await tester.pumpComponents([
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14),
        child: RichAnswer(
          '| 单号 | 加工厂 | 已发 | 已回 | 还差 | 交期 |\n|--|--|--|--|--|--|\n'
          '| SC-2612-0147 | $long | 1200 | 880 | 320 | 12-26 |\n'
          '| SC-2612-0150 | 顺发车缝 | 600 | 0 | 600 | 12-31 |',
        ),
      ),
    ]);
    expect(tester.takeException(), isNull);
    final card = find.byType(AnswerTableCard);
    expect(tester.getSize(card).width, 390 - 28);
    final last = find.text('12-26');
    expect(tester.getTopLeft(last).dx, greaterThan(390));
    await tester.drag(card, const Offset(-900, 0));
    await tester.pump();
    expect(tester.getTopRight(last).dx, lessThanOrEqualTo(390 - 14));
  });

  testWidgets('a narrow table fills the card', (tester) async {
    await tester.pumpComponents([
      const RichAnswer('| 单号 | 还差 |\n|--|--|\n| SC-2612-0147 | 320 |'),
    ]);
    expect(tester.getTopLeft(find.text('SC-2612-0147')).dx, 16);
    expect(tester.getTopRight(find.text('320')).dx, 390 - 16);
  });
}
