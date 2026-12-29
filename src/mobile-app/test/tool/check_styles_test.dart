import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import '../../tool/check_styles.dart';

void main() {
  late Directory dir;

  setUp(() => dir = Directory.systemTemp.createTempSync('check_styles'));
  tearDown(() => dir.deleteSync(recursive: true));

  void page(String source) =>
      File('${dir.path}/page.dart').writeAsStringSync(source);

  test('style check flags a hard-coded colour in a feature page', () {
    page('final c = Color(0xFF000000);\n');
    expect(findViolations(dir), hasLength(1));
  });

  test('style check says which file and line', () {
    page('// 第一行\nfinal s = TextStyle(fontSize: 12);\n');
    expect(findViolations(dir).single, contains('page.dart:2'));
  });

  test('style check flags numbers in insets, also over several lines', () {
    page('final p = EdgeInsets.only(\n  left: 12,\n);\n');
    expect(findViolations(dir), hasLength(1));
  });

  test('style check flags corners and named colours', () {
    page('final r = BorderRadius.circular(8);\nfinal c = Colors.red;\n');
    expect(findViolations(dir), hasLength(2));
  });

  test('style check passes a page that only uses components', () {
    page(
      'final w = PrimaryButton(label: s, onPressed: f);\n'
      'final p = EdgeInsets.zero;\n',
    );
    expect(findViolations(dir), isEmpty);
  });

  test('style check looks into sub folders', () {
    Directory('${dir.path}/auth').createSync();
    File('${dir.path}/auth/a.dart').writeAsStringSync('Color(0xFF000000);');
    expect(findViolations(dir), hasLength(1));
  });

  test('the feature pages in this app are clean', () {
    expect(findViolations(Directory('lib/features')), isEmpty);
  });
}
