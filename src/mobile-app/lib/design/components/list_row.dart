import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'plate.dart';
import 'tap.dart';

/// `.row`：标题，下面单号加小字，右边是文字或小牌子。
class ListRow extends StatelessWidget {
  const ListRow({
    super.key,
    required this.title,
    this.soft = '',
    this.tail = '',
    this.number = '',
    this.sub = '',
    this.subNumber = '',
    this.side = '',
    this.tone = '',
    this.wrap = false,
    this.plainSide = false,
    this.onTap,
  });

  final String title;

  /// 标题后面细一号的字，如颜色。
  final String soft;

  /// 再后面的话，如“丝印还差 320”。
  final String tail;
  final String number;
  final String sub;

  /// 小字最后面的单号，如“送到顺发车缝 CF-2612-0093”。
  final String subNumber;
  final String side;

  /// `danger` 红牌子，`action` 蓝牌子，空的是灰字。
  final String tone;

  /// 小字写不下时换行，不省略，如退回的原因。
  final bool wrap;

  /// 右边的灰字里，数字也用普通的字，如“10:12”。
  final bool plainSide;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return _Row(
      title: [
        TextSpan(text: title),
        if (soft.isNotEmpty) TextSpan(text: ' $soft', style: thin),
        if (tail.isNotEmpty) TextSpan(text: '　$tail'),
      ],
      number: number,
      sub: [
        TextSpan(text: sub),
        if (subNumber.isNotEmpty) ...[
          WidgetSpan(child: SizedBox(width: tokens.space.rowSubNumber)),
          TextSpan(text: subNumber, style: tokens.text.rowNumber),
        ],
      ],
      hasSub: sub.isNotEmpty,
      wrap: wrap,
      trailing: [
        if (side.isNotEmpty)
          tone.isEmpty ? _side(context) : Plate(side, tone: tone),
      ],
      onTap: onTap,
    );
  }

  /// 右边的灰字里，日期和数字用数字字体：“12-31 交”。
  Widget _side(BuildContext context) {
    final tokens = context.tokens;
    final spans = [
      for (final part
          in plainSide ? [(text: side, isNumber: false)] : splitNumbers(side))
        if (part.isNumber) ...[
          TextSpan(text: part.text, style: tokens.text.sideNumber),
          WidgetSpan(child: SizedBox(width: tokens.space.sideNumber)),
        ] else
          TextSpan(text: part.text.trimLeft()),
    ];
    return Label.rich(
      TextSpan(children: spans),
      maxLines: 1,
      style: tokens.text.side.copyWith(color: tokens.t2),
    );
  }
}

/// `.row .v.p`：右边是价钱，[mark] 是它前面的蓝牌子，如“改工价”。
class PriceRow extends StatelessWidget {
  const PriceRow({
    super.key,
    required this.title,
    this.soft = '',
    this.number = '',
    this.sub = '',
    this.mark = '',
    this.wrap = false,
    required this.price,
    required this.unit,
    this.onTap,
  });

  final String title;

  /// 标题后面细一号的字，如车间。
  final String soft;
  final String number;
  final String sub;
  final String mark;

  /// 小字写不下时换行，不省略。
  final bool wrap;

  /// 服务器给的样子，不再算。
  final String price;
  final String unit;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return _Row(
      title: [
        TextSpan(text: title),
        if (soft.isNotEmpty) TextSpan(text: '　$soft', style: thin),
      ],
      number: number,
      sub: [TextSpan(text: sub)],
      hasSub: sub.isNotEmpty,
      wrap: wrap,
      trailing: [
        if (mark.isNotEmpty) Plate(mark, tone: 'action'),
        Row(
          crossAxisAlignment: CrossAxisAlignment.baseline,
          textBaseline: TextBaseline.alphabetic,
          spacing: tokens.space.priceUnit,
          children: [
            Num(price, style: tokens.text.price),
            Label(unit, style: tokens.text.rowSub.copyWith(color: tokens.t2)),
          ],
        ),
      ],
      onTap: onTap,
    );
  }
}

/// `.row`：左边标题和小字，右边几样。
class _Row extends StatelessWidget {
  const _Row({
    required this.title,
    required this.number,
    required this.sub,
    required this.hasSub,
    this.wrap = false,
    required this.trailing,
    required this.onTap,
  });

  final List<InlineSpan> title;
  final String number;
  final List<InlineSpan> sub;
  final bool hasSub;
  final bool wrap;
  final List<Widget> trailing;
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
                  Label.rich(
                    TextSpan(children: title),
                    maxLines: 1,
                    style: tokens.text.row.copyWith(color: tokens.ink),
                  ),
                  if (number.isNotEmpty || hasSub) ...[
                    SizedBox(height: tokens.space.rowSub),
                    Label.rich(
                      TextSpan(
                        children: [
                          if (number.isNotEmpty) ...[
                            TextSpan(
                              text: number,
                              style: tokens.text.rowNumber,
                            ),
                            WidgetSpan(
                              child: SizedBox(width: tokens.space.rowNumber),
                            ),
                          ],
                          ...sub,
                        ],
                      ),
                      maxLines: wrap ? null : 1,
                      style: tokens.text.rowSub.copyWith(color: tokens.t2),
                    ),
                  ],
                ],
              ),
            ),
            ...trailing,
          ],
        ),
      ),
    );
  }
}
