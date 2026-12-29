import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'plate.dart';
import 'tap.dart';

/// `.row`：标题，下面单号加小字，右边是文字或小牌子。
class ListRow extends StatelessWidget {
  const ListRow({
    super.key,
    required this.title,
    this.number = '',
    this.sub = '',
    this.side = '',
    this.tone = '',
    this.onTap,
  });

  final String title;
  final String number;
  final String sub;
  final String side;

  /// `danger` 红牌子，`action` 蓝牌子，空的是灰字。
  final String tone;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: Padding(
        padding: EdgeInsets.symmetric(
          horizontal: tokens.space.page,
          vertical: tokens.space.row,
        ),
        child: Row(
          spacing: tokens.space.rowGap,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Label(
                    title,
                    maxLines: 1,
                    style: tokens.text.row.copyWith(color: tokens.ink),
                  ),
                  if (number.isNotEmpty || sub.isNotEmpty) ...[
                    SizedBox(height: tokens.space.rowSub),
                    _sub(context),
                  ],
                ],
              ),
            ),
            if (side.isNotEmpty)
              tone.isEmpty ? _side(context) : Plate(side, tone: tone),
          ],
        ),
      ),
    );
  }

  Widget _sub(BuildContext context) {
    final tokens = context.tokens;
    return Label.rich(
      TextSpan(
        children: [
          if (number.isNotEmpty) ...[
            TextSpan(text: number, style: tokens.text.rowNumber),
            WidgetSpan(child: SizedBox(width: tokens.space.rowNumber)),
          ],
          TextSpan(text: sub),
        ],
      ),
      maxLines: 1,
      style: tokens.text.rowSub.copyWith(color: tokens.t2),
    );
  }

  /// 右边的灰字里，日期和数字用数字字体：“12-31 交”。
  Widget _side(BuildContext context) {
    final tokens = context.tokens;
    final spans = <InlineSpan>[];
    side.splitMapJoin(
      RegExp(r'\d[\d\-./:]*\s*'),
      onMatch: (match) {
        spans
          ..add(
            TextSpan(
              text: match[0]!.trimRight(),
              style: tokens.text.sideNumber,
            ),
          )
          ..add(WidgetSpan(child: SizedBox(width: tokens.space.sideNumber)));
        return '';
      },
      onNonMatch: (text) {
        if (text.isNotEmpty) spans.add(TextSpan(text: text));
        return '';
      },
    );
    return Label.rich(
      TextSpan(children: spans),
      maxLines: 1,
      style: tokens.text.side.copyWith(color: tokens.t2),
    );
  }
}
