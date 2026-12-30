import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'order_ticket.dart';

/// `.hero`：单子详情的头，两个大数一左一右，下面一条进度。
class OrderHero extends StatelessWidget {
  const OrderHero({
    super.key,
    required this.name,
    required this.soft,
    required this.number,
    required this.factories,
    required this.done,
    required this.doneLabel,
    required this.outOf,
    required this.outOfLabel,
    required this.missing,
    required this.missingLabel,
    this.side = '',
    this.tone = '',
  });

  final String name;
  final String soft;
  final String number;
  final String factories;
  final int done;
  final String doneLabel;
  final int outOf;
  final String outOfLabel;

  /// 还差多少，是 0 就没有这一行。
  final int missing;
  final String missingLabel;
  final String side;
  final String tone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      color: tokens.paper,
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.heroTop,
        tokens.space.page,
        tokens.space.heroBottom,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NameLabel(
            name,
            soft: soft,
            gap: tokens.space.heroSoft,
            style: tokens.text.hero.copyWith(color: tokens.ink),
          ),
          SizedBox(height: tokens.space.heroMeta),
          Row(
            spacing: tokens.space.ticketMetaGap,
            children: [
              Num(number, style: tokens.text.taskNumber, color: tokens.t2),
              if (factories.isNotEmpty)
                Flexible(
                  child: Label(
                    factories,
                    maxLines: 1,
                    style: tokens.text.side.copyWith(color: tokens.t2),
                  ),
                ),
              if (side.isNotEmpty) DueLabel.inHero(side, tone: tone),
            ],
          ),
          SizedBox(height: tokens.space.heroEnds),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              _end(context, done, doneLabel, CrossAxisAlignment.start),
              _end(context, outOf, outOfLabel, CrossAxisAlignment.end),
            ],
          ),
          SizedBox(height: tokens.space.heroBar),
          ProgressBar(done: done, outOf: outOf, height: tokens.size.heroBar),
          if (missing > 0) ...[
            SizedBox(height: tokens.space.heroShort),
            Align(
              alignment: Alignment.centerRight,
              child: Label.rich(
                TextSpan(
                  children: [
                    TextSpan(text: missingLabel, style: tokens.text.short),
                    WidgetSpan(
                      child: SizedBox(width: tokens.space.heroShortNumber),
                    ),
                    TextSpan(text: '$missing'),
                  ],
                ),
                style: tokens.text.tableNumber.copyWith(color: tokens.red),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _end(
    BuildContext context,
    int value,
    String label,
    CrossAxisAlignment side,
  ) {
    final tokens = context.tokens;
    return Column(
      crossAxisAlignment: side,
      children: [
        Num('$value', style: tokens.text.heroNumber),
        Label(label, style: tokens.text.caption.copyWith(color: tokens.t2)),
      ],
    );
  }
}
