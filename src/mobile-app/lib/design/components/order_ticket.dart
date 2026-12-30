import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'plate.dart';
import 'tap.dart';

/// `.pb` `.meter`：做了多少的一条，满了变绿。
class ProgressBar extends StatelessWidget {
  const ProgressBar({
    super.key,
    required this.done,
    required this.outOf,
    required this.height,
  });

  final int done;
  final int outOf;
  final double height;

  bool get _full => done > 0 && done >= outOf;

  /// 占整条的多少，0 到 1。
  double get part => _full
      ? 1
      : outOf <= 0
      ? 0
      : (done / outOf).clamp(0, 1).toDouble();

  Color fill(AppTokens tokens) => _full ? tokens.green : tokens.ink;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      height: height,
      color: tokens.track,
      alignment: Alignment.centerLeft,
      child: FractionallySizedBox(
        widthFactor: part,
        heightFactor: 1,
        child: ColoredBox(color: fill(tokens)),
      ),
    );
  }
}

/// 右边的交期：红牌子“超 3 天”，或者灰字“12-30 交”。
class DueLabel extends StatelessWidget {
  const DueLabel(this.text, {super.key, required this.tone}) : inHero = false;

  /// 在单子详情的头里，字大一号。
  const DueLabel.inHero(this.text, {super.key, required this.tone})
    : inHero = true;

  final String text;
  final bool inHero;

  /// `danger` 是红牌子，空的是灰字。
  final String tone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    if (tone.isNotEmpty) return Plate(text, tone: tone);
    final number = inHero ? tokens.text.taskNumber : tokens.text.rowNumber;
    final style = inHero ? tokens.text.side : tokens.text.rowSub;
    return Label.rich(
      TextSpan(
        children: [
          for (final part in splitNumbers(text))
            TextSpan(text: part.text, style: part.isNumber ? number : null),
        ],
      ),
      style: style.copyWith(color: tokens.t2),
    );
  }
}

/// `.tk`：列表里的一张单。
class OrderTicket extends StatelessWidget {
  const OrderTicket({
    super.key,
    required this.name,
    required this.soft,
    required this.number,
    required this.factories,
    required this.done,
    required this.outOf,
    this.side = '',
    this.tone = '',
    this.onTap,
  });

  final String name;
  final String soft;

  /// 单号；空的就不显示，如合单里的一个颜色。
  final String number;
  final String factories;
  final int done;
  final int outOf;
  final String side;
  final String tone;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: Container(
        color: tokens.paper,
        padding: EdgeInsets.fromLTRB(
          tokens.space.page,
          tokens.space.ticketTop,
          tokens.space.page,
          tokens.space.ticketBottom,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              spacing: tokens.space.ticketGap,
              children: [
                Expanded(
                  child: NameLabel(
                    name,
                    soft: soft,
                    gap: tokens.space.nameSoft,
                    maxLines: 1,
                    style: tokens.text.ticket.copyWith(color: tokens.ink),
                  ),
                ),
                Num(
                  '$done',
                  style: tokens.text.ticketNumber,
                  color: done == 0 ? tokens.t3 : tokens.ink,
                ),
              ],
            ),
            SizedBox(height: tokens.space.ticketMeta),
            _meta(context),
            SizedBox(height: tokens.space.ticketBar),
            ProgressBar(
              done: done,
              outOf: outOf,
              height: tokens.size.ticketBar,
            ),
          ],
        ),
      ),
    );
  }

  Widget _meta(BuildContext context) {
    final tokens = context.tokens;
    return ConstrainedBox(
      constraints: BoxConstraints(minHeight: tokens.size.ticketMeta),
      child: Row(
        spacing: tokens.space.ticketMetaGap * 2,
        children: [
          // 加工厂的名字最长，放不下时只省略它。
          Expanded(
            child: Row(
              spacing: tokens.space.ticketMetaGap,
              children: [
                if (number.isNotEmpty)
                  Num(number, style: tokens.text.rowNumber, color: tokens.t2),
                if (factories.isNotEmpty)
                  Flexible(
                    child: Label(
                      factories,
                      maxLines: 1,
                      style: tokens.text.rowSub.copyWith(color: tokens.t2),
                    ),
                  ),
                if (side.isNotEmpty) DueLabel(side, tone: tone),
              ],
            ),
          ),
          Num('/ $outOf', style: tokens.text.taskNumber, color: tokens.t2),
        ],
      ),
    );
  }
}

/// 一张张单子排下来，中间空一条；搜索结果上面带工艺名（`.ghd`）。
class TicketList extends StatelessWidget {
  const TicketList({super.key, this.title, required this.children});

  final String? title;
  final List<OrderTicket> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (title != null) GroupHeader(title!),
        for (final (index, child) in children.indexed) ...[
          SizedBox(
            height: index == 0 && title != null
                ? tokens.space.craftBottom
                : tokens.space.section,
          ),
          child,
        ],
      ],
    );
  }
}

/// `.ghd`：搜索结果里的工艺名。
class GroupHeader extends StatelessWidget {
  const GroupHeader(this.title, {super.key});

  final String title;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.craftTop,
        tokens.space.page,
        0,
      ),
      child: Label(
        title,
        style: tokens.text.caption.copyWith(color: tokens.t2),
      ),
    );
  }
}
