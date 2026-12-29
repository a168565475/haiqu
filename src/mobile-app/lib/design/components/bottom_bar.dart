import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// `.act`：底部操作条。
class BottomBar extends StatelessWidget {
  const BottomBar({super.key, required this.child});

  final Widget child;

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
      child: child,
    );
  }
}
