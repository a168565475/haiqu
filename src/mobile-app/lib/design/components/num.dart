import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';

/// `.n`：数字、单号、日期，用数字字体。[style] 从 `tokens.text` 里取带数字字体的那几个。
class Num extends StatelessWidget {
  const Num(this.text, {super.key, this.style, this.color});

  final String text;
  final TextStyle? style;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Label(
      text,
      style: (style ?? tokens.text.kvNumber).copyWith(
        color: color ?? tokens.ink,
      ),
    );
  }
}
