import 'package:material_ui/material_ui.dart';

import 'tokens.g.dart';

export 'tokens.g.dart';

ThemeData buildTheme() {
  const tokens = AppTokens();
  return ThemeData(
    colorScheme: ColorScheme.fromSeed(
      seedColor: tokens.accent,
      primary: tokens.accent,
      surface: tokens.paper,
      onSurface: tokens.ink,
      error: tokens.red,
    ),
    scaffoldBackgroundColor: tokens.floor,
    // 稿子里按下去没有水波纹。
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
    textSelectionTheme: TextSelectionThemeData(
      cursorColor: tokens.accent,
      selectionColor: tokens.tint,
      selectionHandleColor: tokens.accent,
    ),
    extensions: const [tokens],
  );
}

extension AppTokensX on BuildContext {
  AppTokens get tokens => Theme.of(this).extension<AppTokens>()!;
}
