import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'answer_blocks.dart';
import 'answer_words.dart';

/// 整格都是单号、数、日期的，用数字字体。
final _code = RegExp(r'^[A-Za-z]{2,}[-\dA-Za-z]*\d$');
final _number = RegExp(r'^[-+¥]?\d[\d,.:/%-]*$');

/// `.atable`：回答里的表格画成一张白卡。第一列靠左、占满剩下的地方，别的靠右；
/// 列多了在卡里横着滑。
class AnswerTableCard extends StatelessWidget {
  const AnswerTableCard(
    this.table, {
    super.key,
    this.links = const [],
    this.onLink,
  });

  final AnswerTable table;
  final Iterable<String> links;
  final ValueChanged<String>? onLink;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final last = table.head.length - 1;
    return ClipRRect(
      borderRadius: BorderRadius.circular(tokens.radius.table),
      child: ColoredBox(
        color: tokens.paper,
        child: LayoutBuilder(
          builder: (context, space) => SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: ConstrainedBox(
              constraints: BoxConstraints(minWidth: space.maxWidth),
              child: Table(
                defaultVerticalAlignment: TableCellVerticalAlignment.middle,
                columnWidths: {
                  for (var i = 0; i <= last; i++)
                    i: MinColumnWidth(
                      IntrinsicColumnWidth(flex: i == 0 ? 1 : null),
                      FixedColumnWidth(tokens.size.answerCell),
                    ),
                },
                children: [
                  TableRow(
                    children: [
                      for (final (index, cell) in table.head.indexed)
                        _cell(
                          context,
                          cell,
                          index,
                          height: tokens.size.tableHead,
                          style: tokens.text.caption.copyWith(color: tokens.t2),
                        ),
                    ],
                  ),
                  for (final row in table.rows)
                    TableRow(
                      decoration: BoxDecoration(
                        border: Border(
                          top: BorderSide(
                            color: tokens.line,
                            width: tokens.size.hairline,
                          ),
                        ),
                      ),
                      children: [
                        for (final (index, cell) in row.indexed)
                          _cell(
                            context,
                            cell,
                            index,
                            height: tokens.size.tableLine,
                            style: _styleOf(tokens, cell),
                          ),
                      ],
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  static TextStyle _styleOf(AppTokens tokens, List<AnswerSpan> cell) {
    final text = [for (final span in cell) span.text].join();
    final style = _code.hasMatch(text)
        ? tokens.text.cellCode
        : _number.hasMatch(text)
        ? tokens.text.cellNumber
        : tokens.text.row;
    return style.copyWith(color: tokens.ink);
  }

  Widget _cell(
    BuildContext context,
    List<AnswerSpan> cell,
    int index, {
    required double height,
    required TextStyle style,
  }) {
    final tokens = context.tokens;
    // 两列之间的空一人一半。
    final half = tokens.space.page / 2;
    final right = index == table.head.length - 1 ? tokens.space.page : half;
    return Container(
      constraints: BoxConstraints(
        minHeight: height,
        // 靠右的几列，隔得和单子明细表里一样开。
        minWidth: index == 0 ? 0 : tokens.size.tableNumber + right - half,
      ),
      padding: EdgeInsets.only(
        left: index == 0 ? tokens.space.page : half,
        right: right,
      ),
      alignment: index == 0 ? Alignment.centerLeft : Alignment.centerRight,
      child: AnswerWords(
        cell,
        style: style,
        links: links,
        onLink: onLink,
        textAlign: index == 0 ? null : TextAlign.end,
      ),
    );
  }
}
