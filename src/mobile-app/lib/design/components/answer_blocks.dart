import 'dart:math';

/// 助手的回答里一小截字。
typedef AnswerSpan = ({String text, bool bold});

/// 助手的回答分成的一块。
sealed class AnswerBlock {}

/// 一段字，里面的换行照着换。[heading] 是标题，整行加粗。
class AnswerText extends AnswerBlock {
  AnswerText(this.spans, {this.heading = false});

  final List<AnswerSpan> spans;
  final bool heading;
}

/// 列表。[AnswerItem.mark] 是前面的圆点或者“1.”。
class AnswerList extends AnswerBlock {
  AnswerList(this.items);

  final List<({String mark, List<AnswerSpan> spans})> items;
}

/// 每一行都是“词：话”的列表，画成两栏。
class AnswerPairs extends AnswerBlock {
  AnswerPairs(this.items);

  final List<({String term, List<AnswerSpan> spans})> items;
}

/// 表格，每一行的格数都和 [head] 一样。
class AnswerTable extends AnswerBlock {
  AnswerTable(this.head, this.rows);

  final List<List<AnswerSpan>> head;
  final List<List<List<AnswerSpan>>> rows;
}

final _heading = RegExp(r'^#{1,6}\s+(.*)$');
final _bullet = RegExp(r'^\s*[-*]\s+(.*)$');
final _ordered = RegExp(r'^\s*(\d+)[.、)]\s+(.*)$');
final _tableLine = RegExp(r'^\s*\|');
final _tableRule = RegExp(r'^\s*\|?\s*:?-{2,}');
final _bold = RegExp(r'\*\*(.+?)\*\*');

/// “词：话”：词不超过 6 个字，可以加粗；数字不算词。半角的冒号后面要有空，不然
/// 多半是几点几分、网址。
final _pair = RegExp(
  r'^(?:\*\*([^：:*\s]{1,6})\*\*|([^：:*\s]{1,6}))\s*(?:：|:\s)\s*(\S.*)$',
);
final _digits = RegExp(r'^\d+$');

/// 把带排版的一段话分成块。认的写法和电脑上的助手一样：加粗、标题、列表、表格；
/// 不认识的原样留着当字。还没写完的也认，边答边画。
List<AnswerBlock> parseAnswer(String text) {
  final lines = text.replaceAll('\r\n', '\n').split('\n');
  final blocks = <AnswerBlock>[];
  final paragraph = <String>[];
  final items = <({String mark, String text})>[];

  void endParagraph() {
    if (paragraph.isEmpty) return;
    blocks.add(AnswerText(_spans(paragraph.join('\n'))));
    paragraph.clear();
  }

  void endList() {
    if (items.isEmpty) return;
    blocks.add(_list(items));
    items.clear();
  }

  void end() {
    endParagraph();
    endList();
  }

  for (var i = 0; i < lines.length; i++) {
    final line = lines[i];
    final bullet = _bullet.firstMatch(line);
    final ordered = _ordered.firstMatch(line);
    if (line.trim().isEmpty) {
      // 列表里隔一行空的，还是同一个列表。
      endParagraph();
    } else if (_heading.firstMatch(line) case final heading?) {
      end();
      blocks.add(AnswerText(_spans(heading[1]!), heading: true));
    } else if (_tableLine.hasMatch(line) &&
        i + 1 < lines.length &&
        _tableRule.hasMatch(lines[i + 1])) {
      end();
      final rows = <String>[];
      for (i += 2; i < lines.length && _tableLine.hasMatch(lines[i]); i++) {
        rows.add(lines[i]);
      }
      i--;
      blocks.add(_table(line, rows));
    } else if (bullet != null || ordered != null) {
      endParagraph();
      final item = bullet != null
          ? (mark: '•', text: bullet[1]!)
          : (mark: '${ordered![1]}.', text: ordered[2]!);
      if (items.isNotEmpty && (items.last.mark == '•') != (item.mark == '•')) {
        endList();
      }
      items.add(item);
    } else {
      endList();
      paragraph.add(line);
    }
  }
  end();
  return blocks;
}

List<AnswerSpan> _spans(String text) {
  final spans = <AnswerSpan>[];
  text.splitMapJoin(
    _bold,
    onMatch: (match) {
      spans.add((text: match[1]!, bold: true));
      return '';
    },
    onNonMatch: (rest) {
      if (rest.isNotEmpty) spans.add((text: rest, bold: false));
      return '';
    },
  );
  return spans;
}

AnswerBlock _list(List<({String mark, String text})> items) {
  final pairs = [
    for (final item in items)
      if (item.mark == '•') ?_pairOf(item.text),
  ];
  if (pairs.length == items.length) return AnswerPairs(pairs);
  return AnswerList([
    for (final item in items) (mark: item.mark, spans: _spans(item.text)),
  ]);
}

({String term, List<AnswerSpan> spans})? _pairOf(String text) {
  final match = _pair.firstMatch(text);
  if (match == null) return null;
  final term = match[1] ?? match[2]!;
  return _digits.hasMatch(term) ? null : (term: term, spans: _spans(match[3]!));
}

AnswerTable _table(String head, List<String> rows) {
  final names = _cells(head);
  final body = [for (final row in rows) _cells(row)];
  // 哪一行的格比表头多，表头补空的，不能丢字。
  final width = body.fold(names.length, (most, row) => max(most, row.length));
  while (names.length < width) {
    names.add(const []);
  }
  return AnswerTable(names, [
    for (final cells in body)
      [
        for (var i = 0; i < names.length; i++)
          i < cells.length ? cells[i] : const [],
      ],
  ]);
}

List<List<AnswerSpan>> _cells(String line) => [
  for (final cell
      in line
          .trim()
          .replaceFirst(RegExp(r'^\|'), '')
          .replaceFirst(RegExp(r'\|$'), '')
          .split('|'))
    _spans(cell.trim()),
];
