import 'dart:io';

/// 页面只许拼 lib/design/components/ 的组件，不许自己写颜色、字、间距、圆角。
final _rules = [
  RegExp(r'\bColor(\.\w+)?\('),
  RegExp(r'\bColors\.\w+'),
  RegExp(r'\bTextStyle\('),
  RegExp(r'\bEdgeInsets(Directional)?\.\w+\([^)]*\d'),
  RegExp(r'\bBorderRadius(Directional)?\b'),
];

void main() {
  final violations = findViolations(Directory('lib/features'));
  violations.forEach(stderr.writeln);
  if (violations.isNotEmpty) exitCode = 1;
}

/// 每一处一条，写明文件和行号。
List<String> findViolations(Directory dir) {
  if (!dir.existsSync()) return [];
  final files =
      dir
          .listSync(recursive: true)
          .whereType<File>()
          .where((file) => file.path.endsWith('.dart'))
          .toList()
        ..sort((a, b) => a.path.compareTo(b.path));
  return [for (final file in files) ..._inFile(file)];
}

Iterable<String> _inFile(File file) sync* {
  final source = file.readAsStringSync();
  for (final rule in _rules) {
    for (final match in rule.allMatches(source)) {
      final line = '\n'.allMatches(source.substring(0, match.start)).length + 1;
      final found = match[0]!.replaceAll(RegExp(r'\s+'), ' ');
      yield '${file.path}:$line: $found';
    }
  }
}
