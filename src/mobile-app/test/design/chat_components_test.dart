import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/design/tokens.g.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/phone.dart';

void main() {
  const tokens = AppTokens();

  testWidgets('the header can carry icons that are easy to hit', (
    tester,
  ) async {
    final pressed = <String>[];
    await tester.pumpComponents([
      DarkHeader(
        title: '助手',
        actions: [
          (AppIcons.history, () => pressed.add('钟')),
          (AppIcons.plus, () => pressed.add('加号')),
        ],
      ),
    ]);
    final [clock, plus] = [
      for (var i = 0; i < 2; i++) tester.getRect(find.byType(AppIcon).at(i)),
    ];
    expect((plus.right, plus.left - clock.right), (390 - 20, 14));
    await tester.tapAt(clock.centerLeft - const Offset(5, 0));
    await tester.tapAt(plus.centerRight + const Offset(5, 0));
    expect(pressed, ['钟', '加号']);
  });

  testWidgets('what one says sits at the right and is not too wide', (
    tester,
  ) async {
    await tester.pumpComponents([
      const ChatBubble('在吗'),
      ChatBubble('这周到期的外发单都有哪些' * 6),
    ]);
    final bubbles = find.descendant(
      of: find.byType(ChatBubble),
      matching: find.byType(DecoratedBox),
    );
    expect(tester.getRect(bubbles.first).right, 390);
    expect(tester.getRect(bubbles.first).width, lessThan(80));
    expect(tester.getRect(bubbles.at(1)).width, closeTo(390 * 0.78, 1));
  });

  testWidgets('GoButton goes, or says where it can be done', (tester) async {
    var taps = 0;
    await tester.pumpComponents([
      GoButton('SC-2612-0147 车缝单', onTap: () => taps++),
      const GoButton('丝印外发', aside: '在电脑上办'),
    ]);
    expect(find.byType(AppIcon), findsOneWidget);
    await tester.tap(find.textContaining('车缝单'));
    await tester.tap(find.textContaining('丝印外发'));
    expect(taps, 1);
    expect(find.textContaining('在电脑上办'), findsOneWidget);
  });

  testWidgets('a very long GoButton stays inside', (tester) async {
    await tester.pumpComponents([
      GoButton('露营椅、折叠桌布套、沙滩椅、月亮椅的车缝外发单和丝印外发单一起看', onTap: () {}),
      const GoButton('露营椅、折叠桌布套、沙滩椅、月亮椅的车缝外发单和丝印外发单', aside: '在电脑上办'),
    ]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('SuggestionChips wrap and tell which was chosen', (tester) async {
    final chosen = <int>[];
    await tester.pumpComponents([
      SuggestionChips(const [
        '催永兴丝印',
        '车缝什么时候能发料',
        '还有哪些单超期了没回',
      ], onTap: chosen.add),
    ]);
    await tester.tap(find.text('车缝什么时候能发料'));
    expect(chosen, [1]);
    expect(
      tester.getTopLeft(find.text('还有哪些单超期了没回')).dy,
      greaterThan(tester.getTopLeft(find.text('催永兴丝印')).dy),
    );
  });

  group('ChatInput', () {
    final send = find.byKey(const ValueKey('send'));

    Color fill(WidgetTester tester) =>
        (tester.widget<Container>(send).decoration! as BoxDecoration).color!;

    testWidgets('it cannot send nothing', (tester) async {
      final input = TextEditingController();
      var sent = 0;
      await tester.pumpComponents([
        ChatInput(
          controller: input,
          hint: '发消息',
          maxLength: 2000,
          onSend: () => sent++,
        ),
      ]);
      expect(find.text('发消息'), findsOneWidget);
      expect(fill(tester), tokens.accentOff);
      await tester.tap(send);
      await tester.enterText(find.byType(EditableText), ' \n ');
      await tester.pump();
      await tester.tap(send);
      expect(sent, 0);
      await tester.enterText(find.byType(EditableText), '在吗');
      await tester.pump();
      expect(find.text('发消息'), findsNothing);
      expect(fill(tester), tokens.accent);
      await tester.tap(send);
      expect(sent, 1);
    });

    testWidgets('while an answer comes the button stops it, typing goes on', (
      tester,
    ) async {
      final input = TextEditingController(text: '下一句');
      var stopped = 0;
      await tester.pumpComponents([
        ChatInput(
          controller: input,
          hint: '发消息',
          maxLength: 2000,
          onStop: () => stopped++,
        ),
      ]);
      expect(fill(tester), tokens.ink);
      expect(find.byType(AppIcon), findsNothing);
      await tester.tap(send);
      expect(stopped, 1);
      await tester.enterText(find.byType(EditableText), '下一句话');
      expect(input.text, '下一句话');
    });

    testWidgets('it grows with the lines, up to five', (tester) async {
      final input = TextEditingController();
      Future<double> heightOf(int lines) async {
        input.text = List.filled(lines, '一行').join('\n');
        await tester.pumpComponents([
          ChatInput(
            controller: input,
            hint: '发消息',
            maxLength: 2000,
            onSend: () {},
          ),
        ]);
        return tester.getSize(find.byType(ChatInput)).height;
      }

      final one = await heightOf(1);
      expect(one, 44 + 8 + 9);
      expect(await heightOf(3), greaterThan(one + 40));
      expect(await heightOf(9), await heightOf(5));
    });

    testWidgets('no more than it may hold', (tester) async {
      final input = TextEditingController();
      await tester.pumpComponents([
        ChatInput(controller: input, hint: '', maxLength: 5, onSend: () {}),
      ]);
      await tester.enterText(find.byType(EditableText), '一二三四五六七');
      expect(input.text, '一二三四五');
    });
  });
}
