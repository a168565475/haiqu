import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';

/// 一行最右边的箭头。图形自己右边有空，伸出去一点才和别的行对齐。
/// [color] 是空的就只留出它的位置。
class GoArrow extends StatelessWidget {
  const GoArrow({super.key, required this.color});

  final Color? color;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return SizedBox(
      width: tokens.size.iconGo - tokens.space.goInset,
      height: tokens.size.iconGo,
      child: color == null
          ? null
          : OverflowBox(
              alignment: Alignment.centerLeft,
              maxWidth: tokens.size.iconGo,
              child: AppIcon(
                AppIcons.go,
                size: tokens.size.iconGo,
                color: color,
              ),
            ),
    );
  }
}
