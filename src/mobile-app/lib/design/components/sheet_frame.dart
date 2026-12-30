import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';

/// `.psheet`：从底下出来的白色一块，上面两个角是圆的，最上面是标题。
/// 弹着键盘时在键盘上面。
class SheetFrame extends StatelessWidget {
  const SheetFrame({super.key, required this.title, required this.child});

  final String title;

  /// 放不下时由它自己滚。
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final safe = MediaQuery.paddingOf(context);
    final keyboard = MediaQuery.viewInsetsOf(context).bottom;
    return Padding(
      padding: EdgeInsets.only(bottom: keyboard),
      child: Material(
        color: tokens.paper,
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(tokens.radius.pickSheet),
        ),
        clipBehavior: Clip.antiAlias,
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height - safe.top - keyboard,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: EdgeInsets.fromLTRB(
                  tokens.space.page,
                  tokens.space.pickTop,
                  tokens.space.page,
                  tokens.space.pickTitle,
                ),
                child: Label(
                  title,
                  style: tokens.text.pickTitle.copyWith(color: tokens.ink),
                ),
              ),
              Flexible(child: child),
              SizedBox(height: safe.bottom),
            ],
          ),
        ),
      ),
    );
  }
}
