import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// 白色顶部上，手机状态栏的字用黑的。
const darkStatusBar = SystemUiOverlayStyle(
  statusBarColor: Colors.transparent,
  statusBarIconBrightness: Brightness.dark,
  statusBarBrightness: Brightness.light,
  systemNavigationBarColor: Colors.transparent,
  systemNavigationBarIconBrightness: Brightness.dark,
  systemNavigationBarContrastEnforced: false,
);

/// `.nav`：二级页面的白色顶部，带返回。
class NavBar extends StatelessWidget {
  const NavBar({super.key, required this.title, required this.onBack});

  final String title;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: darkStatusBar,
      child: Container(
        decoration: BoxDecoration(
          color: tokens.paper,
          border: Border(
            bottom: BorderSide(color: tokens.line, width: tokens.size.hairline),
          ),
        ),
        padding: EdgeInsets.only(top: MediaQuery.paddingOf(context).top),
        child: SizedBox(
          height: tokens.size.bar,
          child: Row(
            children: [
              Tap(
                onTap: onBack,
                // 箭头小，把左右的空也算进能点的范围。
                child: Container(
                  height: tokens.size.bar,
                  padding: EdgeInsets.only(
                    left: tokens.space.navLeft,
                    right: tokens.space.navGap * 2,
                  ),
                  alignment: Alignment.center,
                  child: AppIcon(AppIcons.back, size: tokens.size.iconBack),
                ),
              ),
              Expanded(
                child: Transform.translate(
                  offset: Offset(-tokens.space.navGap, 0),
                  child: Label(
                    title,
                    maxLines: 1,
                    style: tokens.text.navTitle.copyWith(color: tokens.ink),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
