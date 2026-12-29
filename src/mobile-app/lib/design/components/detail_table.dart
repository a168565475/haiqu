import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';

/// `.th` `.tr`：明细表。[columns] 第一个是名字那一列，不给就没有表头。
class DetailTable extends StatelessWidget {
  const DetailTable({super.key, this.columns, required this.rows});

  final List<String>? columns;
  final List<TableLine> rows;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final line = ColoredBox(
      color: tokens.line,
      child: SizedBox(height: tokens.size.hairline, width: double.infinity),
    );
    return Column(
      children: [
        if (columns != null) TableHead(columns!),
        for (final (index, row) in rows.indexed)
          Stack(children: [row, if (index > 0 || columns != null) line]),
      ],
    );
  }
}

class TableHead extends StatelessWidget {
  const TableHead(this.columns, {super.key});

  final List<String> columns;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final style = tokens.text.caption.copyWith(color: tokens.t2);
    return _Cells(
      height: tokens.size.tableHead,
      name: Label(columns.first, maxLines: 1, style: style),
      cells: [
        for (final column in columns.skip(1))
          Label(column, maxLines: 1, style: style),
      ],
    );
  }
}

/// 表里的一行。[missing] 是最后一列“还差”：有差的红，不差的淡。
class TableLine extends StatelessWidget {
  const TableLine(
    this.name, {
    super.key,
    this.sub = '',
    required this.values,
    this.missing,
  });

  final String name;

  /// 名字下面的小字；有它的一行高一点（`.tr.two`）。
  final String sub;
  final List<int> values;
  final int? missing;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final missing = this.missing;
    return _Cells(
      height: sub.isEmpty ? tokens.size.tableLine : tokens.size.tableLineTwo,
      name: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Label(
            name,
            maxLines: 1,
            style: tokens.text.row.copyWith(color: tokens.ink),
          ),
          if (sub.isNotEmpty)
            Label(
              sub,
              maxLines: 1,
              style: tokens.text.tableSub.copyWith(color: tokens.t2),
            ),
        ],
      ),
      cells: [
        for (final value in values)
          Num('$value', style: tokens.text.tableNumber),
        if (missing != null)
          Num(
            '$missing',
            style: tokens.text.tableNumber,
            color: missing > 0 ? tokens.red : tokens.t3,
          ),
      ],
    );
  }
}

class _Cells extends StatelessWidget {
  const _Cells({required this.height, required this.name, required this.cells});

  final double height;
  final Widget name;
  final List<Widget> cells;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      constraints: BoxConstraints(minHeight: height),
      padding: EdgeInsets.symmetric(horizontal: tokens.space.page),
      child: Row(
        children: [
          Expanded(child: name),
          for (final cell in cells)
            SizedBox(
              width: tokens.size.tableNumber,
              // 数太大时缩一点，不换行也不盖住旁边的。
              child: FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerRight,
                child: cell,
              ),
            ),
        ],
      ),
    );
  }
}
