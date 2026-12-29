import 'package:flutter_svg/flutter_svg.dart';
import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// 图标只按名字用，换图标库只改这里和 assets/icons/。
abstract final class AppIcons {
  static const todo = 'assets/icons/todo.svg';
  static const grid = 'assets/icons/grid.svg';
  static const chat = 'assets/icons/chat.svg';
  static const user = 'assets/icons/user.svg';
  static const bell = 'assets/icons/bell.svg';
  static const search = 'assets/icons/search.svg';
  static const go = 'assets/icons/go.svg';
  static const back = 'assets/icons/back.svg';
  static const plus = 'assets/icons/plus.svg';
  static const history = 'assets/icons/history.svg';
  static const up = 'assets/icons/up.svg';
  static const clear = 'assets/icons/x.svg';
}

class AppIcon extends StatelessWidget {
  const AppIcon(this.name, {super.key, this.size, this.color});

  final String name;
  final double? size;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final side = size ?? context.tokens.size.icon;
    return SvgPicture.asset(
      name,
      width: side,
      height: side,
      colorFilter: ColorFilter.mode(
        color ?? context.tokens.ink,
        BlendMode.srcIn,
      ),
    );
  }
}
