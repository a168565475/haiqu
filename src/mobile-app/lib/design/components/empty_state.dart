import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'buttons.dart';

/// `.empty`：一行灰字；带按钮时是一行黑字加次按钮。
class EmptyState extends StatelessWidget {
  const EmptyState(this.text, {super.key, this.actionLabel, this.onAction});

  final String text;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final style = actionLabel == null
        ? tokens.text.empty.copyWith(color: tokens.t3)
        : tokens.text.emptyTitle.copyWith(color: tokens.ink);
    return Padding(
      padding: EdgeInsets.fromLTRB(
        tokens.space.emptyX,
        tokens.space.emptyTop,
        tokens.space.emptyX,
        0,
      ),
      child: Column(
        spacing: tokens.space.emptyTitle,
        children: [
          Label(text, textAlign: TextAlign.center, style: style),
          if (actionLabel != null)
            SecondaryButton(label: actionLabel!, onPressed: onAction),
        ],
      ),
    );
  }
}
