import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';

/// `.act`：底部操作条。左边可以带合计，上面可以有一句红字。
class BottomBar extends StatelessWidget {
  const BottomBar({
    super.key,
    required this.child,
    this.sum,
    this.sumLabel = '',
    this.note,
  });

  final Widget child;
  final int? sum;
  final String sumLabel;
  final String? note;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      decoration: BoxDecoration(
        color: tokens.paper,
        border: Border(
          top: BorderSide(color: tokens.line, width: tokens.size.hairline),
        ),
      ),
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.action,
        tokens.space.page,
        tokens.space.action + MediaQuery.paddingOf(context).bottom,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: tokens.space.note,
        children: [
          if (note != null)
            Label(note!, style: tokens.text.note.copyWith(color: tokens.red)),
          if (sum == null)
            child
          else
            Row(
              spacing: tokens.space.sum,
              children: [
                _sum(context),
                Expanded(child: child),
              ],
            ),
        ],
      ),
    );
  }

  Widget _sum(BuildContext context) {
    final tokens = context.tokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Label(sumLabel, style: tokens.text.sum.copyWith(color: tokens.t2)),
        Num('$sum', style: tokens.text.sumNumber),
      ],
    );
  }
}
