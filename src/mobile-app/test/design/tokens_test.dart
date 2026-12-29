import 'dart:io';

import 'package:erp/design/theme.dart';
import 'package:erp/design/tokens.g.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../tool/gen_tokens.dart';

void main() {
  const tokens = AppTokens();

  test('tokens match the approved palette', () {
    expect(tokens.brand, const Color(0xFF16263A));
    expect(tokens.accent, const Color(0xFF2A6CB8));
    expect(tokens.tint, const Color(0xFFE6EFF9));
    expect(tokens.ink, const Color(0xFF1B2430));
    expect(tokens.paper, const Color(0xFFFFFFFF));
    expect(tokens.floor, const Color(0xFFF3F5F7));
    expect(tokens.line, const Color(0xFFDDE2E8));
    expect(tokens.t2, const Color(0xFF5B6778));
    expect(tokens.t3, const Color(0xFF9AA5B3));
    expect(tokens.red, const Color(0xFFD7352E));
    expect(tokens.green, const Color(0xFF12824A));
  });

  test('corner sizes match the design', () {
    expect(tokens.radius.key, 10);
    expect(tokens.radius.plate, 4);
    expect(tokens.radius.card, 14);
  });

  test('numbers use the bundled number font, Chinese the system font', () {
    expect(tokens.text.boardNumber.fontFamily, 'BarlowSC');
    expect(tokens.text.boardNumber.fontSize, 42);
    expect(tokens.text.row.fontFamily, isNull);
  });

  test('no text is heavier than 600', () {
    final json = readTokens(File('design/tokens.json'));
    final weights = [
      for (final style in (json['text'] as Map<String, dynamic>).values)
        (style as Map<String, dynamic>)['weight'] as int,
    ];
    expect(weights.every((weight) => weight <= 600), isTrue);
  });

  test('the generated file is up to date with tokens.json', () {
    final generated = generate(readTokens(File('design/tokens.json')));
    expect(File('lib/design/tokens.g.dart').readAsStringSync(), generated);
  });

  testWidgets('context.tokens reads the theme', (tester) async {
    late AppTokens seen;
    await tester.pumpWidget(
      MaterialApp(
        theme: buildTheme(),
        home: Builder(
          builder: (context) {
            seen = context.tokens;
            return const SizedBox();
          },
        ),
      ),
    );
    expect(seen.brand, tokens.brand);
  });
}
