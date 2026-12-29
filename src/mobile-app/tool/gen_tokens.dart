import 'dart:convert';
import 'dart:io';

/// 把 design/tokens.json 变成 lib/design/tokens.g.dart。
///
/// `dart run tool/gen_tokens.dart` 生成；带 `--check` 时只比对，不一样就退出码 1。
void main(List<String> args) {
  final source = File('design/tokens.json');
  final target = File('lib/design/tokens.g.dart');
  final generated = generate(readTokens(source));

  if (args.contains('--check')) {
    final current = target.existsSync() ? target.readAsStringSync() : '';
    if (current != generated) {
      stderr.writeln('${target.path} 和 ${source.path} 对不上，重新生成一次。');
      exitCode = 1;
    }
    return;
  }
  target.writeAsStringSync(generated);
}

Map<String, dynamic> readTokens(File file) =>
    jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;

String generate(Map<String, dynamic> tokens) {
  final colors = (tokens['color'] as Map<String, dynamic>).map(
    (name, value) => MapEntry(name, _color(value as String)),
  );
  final texts = (tokens['text'] as Map<String, dynamic>).map(
    (name, value) => MapEntry(name, value as Map<String, dynamic>),
  );

  final out = StringBuffer()
    ..writeln('// 由 tool/gen_tokens.dart 从 design/tokens.json 生成，不要手改。')
    ..writeln('// dart format off')
    ..writeln()
    ..writeln("import 'package:material_ui/material_ui.dart';")
    ..writeln()
    ..writeln('class AppTokens extends ThemeExtension<AppTokens> {')
    ..writeln('  const AppTokens({');
  colors.forEach((name, value) => out.writeln('    this.$name = $value,'));
  out
    ..writeln('    this.radius = const AppRadius(),')
    ..writeln('    this.space = const AppSpace(),')
    ..writeln('    this.size = const AppSize(),')
    ..writeln('    this.text = const AppText(),')
    ..writeln('  });')
    ..writeln();
  for (final name in colors.keys) {
    out.writeln('  final Color $name;');
  }
  out
    ..writeln('  final AppRadius radius;')
    ..writeln('  final AppSpace space;')
    ..writeln('  final AppSize size;')
    ..writeln('  final AppText text;')
    ..writeln()
    ..writeln('  @override')
    ..writeln('  AppTokens copyWith({');
  for (final name in colors.keys) {
    out.writeln('    Color? $name,');
  }
  out
    ..writeln('    AppRadius? radius,')
    ..writeln('    AppSpace? space,')
    ..writeln('    AppSize? size,')
    ..writeln('    AppText? text,')
    ..writeln('  }) => AppTokens(');
  for (final name in [...colors.keys, 'radius', 'space', 'size', 'text']) {
    out.writeln('    $name: $name ?? this.$name,');
  }
  out
    ..writeln('  );')
    ..writeln()
    ..writeln('  /// 只有一套样式，不做两套之间的渐变。')
    ..writeln('  @override')
    ..writeln(
      '  AppTokens lerp(AppTokens? other, double t) =>'
      ' t < 0.5 ? this : other ?? this;',
    )
    ..writeln('}');

  _numbers(out, 'AppRadius', tokens['radius'] as Map<String, dynamic>);
  _numbers(out, 'AppSpace', tokens['space'] as Map<String, dynamic>);
  _numbers(out, 'AppSize', tokens['size'] as Map<String, dynamic>);

  out
    ..writeln()
    ..writeln('class AppText {')
    ..writeln('  const AppText();')
    ..writeln();
  texts.forEach((name, style) {
    out.writeln('  TextStyle get $name => const ${_textStyle(style)};');
  });
  out.writeln('}');
  return out.toString();
}

void _numbers(StringBuffer out, String type, Map<String, dynamic> values) {
  out
    ..writeln()
    ..writeln('class $type {')
    ..writeln('  const $type();')
    ..writeln();
  values.forEach((name, value) {
    out.writeln('  double get $name => $value;');
  });
  out.writeln('}');
}

/// `#RRGGBB` 或 `#RRGGBBAA`，和 CSS 的写法一样。
String _color(String hex) {
  final digits = hex.substring(1).toUpperCase();
  final alpha = digits.length == 8 ? digits.substring(6) : 'FF';
  return 'const Color(0x$alpha${digits.substring(0, 6)})';
}

/// `line` 是行高（像素），Flutter 要的是字号的倍数。
String _textStyle(Map<String, dynamic> style) {
  final parts = [
    'fontSize: ${style['size']}',
    'height: ${style['line']} / ${style['size']}',
    'fontWeight: FontWeight.w${style['weight']}',
    'leadingDistribution: TextLeadingDistribution.even',
    // 没写就是 0：不写的话会混进 Material 主题自带的字距。
    'letterSpacing: ${style['spacing'] ?? 0}',
    if (style['number'] == true) "fontFamily: 'BarlowSC'",
    if (style['number'] == true && style['tabular'] != false)
      'fontFeatures: [FontFeature.tabularFigures()]',
  ];
  return 'TextStyle(${parts.join(', ')})';
}
