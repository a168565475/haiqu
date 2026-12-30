import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'go_arrow.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

/// `.go`：一行一个的白底按钮，带箭头，点了去别的页。[onTap] 是空的就去不了
/// （`.go.off`），没有箭头，后面用浅色写 [aside]。
class GoButton extends StatelessWidget {
  const GoButton(this.label, {super.key, this.onTap, this.aside = ''});

  final String label;
  final VoidCallback? onTap;
  final String aside;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final off = onTap == null;
    return Align(
      alignment: Alignment.centerLeft,
      heightFactor: 1,
      child: Tap(
        onTap: onTap,
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: tokens.paper,
            borderRadius: BorderRadius.circular(tokens.radius.key),
          ),
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              tokens.space.goLeft,
              tokens.space.goY,
              off ? tokens.space.goLeft : tokens.space.goRight,
              tokens.space.goY,
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(child: _label(context, off: off)),
                if (!off)
                  Padding(
                    padding: EdgeInsets.only(
                      left: tokens.space.goArrow,
                      right: tokens.space.goInset,
                    ),
                    child: GoArrow(color: tokens.t3),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _label(BuildContext context, {required bool off}) {
    final tokens = context.tokens;
    return Label.rich(
      TextSpan(
        children: [
          for (final (index, part) in splitNumbers(label).indexed)
            if (part.isNumber)
              TextSpan(text: part.text, style: tokens.text.goNumber)
            else ...[
              if (index > 0)
                WidgetSpan(child: SizedBox(width: tokens.space.goNumber)),
              TextSpan(text: index > 0 ? part.text.trimLeft() : part.text),
            ],
          if (aside.isNotEmpty) ...[
            WidgetSpan(child: SizedBox(width: tokens.space.goAside)),
            TextSpan(
              text: aside,
              style: tokens.text.caption.copyWith(color: tokens.t3),
            ),
          ],
        ],
      ),
      style: (off ? tokens.text.goOff : tokens.text.go).copyWith(
        color: off ? tokens.t2 : tokens.ink,
      ),
    );
  }
}
