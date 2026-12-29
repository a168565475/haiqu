import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';

/// `.plate`：小牌子。`danger` 红，超期；`action` 蓝，该你办。
class Plate extends StatelessWidget {
  const Plate(this.text, {super.key, required this.tone});

  final String text;
  final String tone;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: tone == 'danger' ? tokens.red : tokens.accent,
        borderRadius: BorderRadius.circular(tokens.radius.plate),
      ),
      child: Padding(
        padding: EdgeInsets.symmetric(
          horizontal: tokens.space.plateX,
          vertical: tokens.space.plateY,
        ),
        child: Label(
          text,
          maxLines: 1,
          style: tokens.text.plate.copyWith(color: tokens.paper),
        ),
      ),
    );
  }
}
