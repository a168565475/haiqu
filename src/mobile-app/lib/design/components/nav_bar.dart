import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'app_page.dart';
import 'field.dart';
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

/// 顶部下面那条细线（`.ln`）什么时候有。
enum NavLine {
  always,

  /// 下面紧接着标签，由标签画线。
  none,

  /// 下面紧接着白的一块，滚上去以后才有。只在 [AppPage] 里用。
  whenScrolled,
}

/// `.nav`：二级页面的白色顶部，带返回。
class NavBar extends StatelessWidget {
  const NavBar({
    super.key,
    required String this.title,
    required this.onBack,
    this.line = NavLine.always,
    this.icon,
    this.onIcon,
  }) : search = null;

  /// `.srch`：标题换成搜索框，一进来就能打字。
  NavBar.search({
    super.key,
    required this.onBack,
    required TextEditingController controller,
    required String hint,
    required ValueChanged<String> onChanged,
    bool autofocus = false,
  }) : title = null,
       line = NavLine.always,
       icon = null,
       onIcon = null,
       search = _SearchBox(
         controller: controller,
         hint: hint,
         onChanged: onChanged,
         autofocus: autofocus,
       );

  final String? title;
  final Widget? search;
  final VoidCallback onBack;
  final NavLine line;

  /// 右边的图标，如放大镜。
  final String? icon;
  final VoidCallback? onIcon;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final hairline = BoxDecoration(
      border: Border(
        bottom: BorderSide(color: tokens.line, width: tokens.size.hairline),
      ),
    );
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: darkStatusBar,
      child: Container(
        decoration: line == NavLine.always
            ? hairline.copyWith(color: tokens.paper)
            : BoxDecoration(color: tokens.paper),
        // 滚上去才有的线盖在上面画，不占地方，页面不会跟着挪。
        foregroundDecoration:
            line == NavLine.whenScrolled && AppPage.isScrolled(context)
            ? hairline
            : null,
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
                    right: search == null
                        ? tokens.space.navGap * 2
                        : tokens.space.navGap,
                  ),
                  alignment: Alignment.center,
                  child: AppIcon(AppIcons.back, size: tokens.size.iconBack),
                ),
              ),
              if (title != null)
                Expanded(
                  child: Transform.translate(
                    offset: Offset(-tokens.space.navGap, 0),
                    child: Label(
                      title!,
                      maxLines: 1,
                      style: tokens.text.navTitle.copyWith(color: tokens.ink),
                    ),
                  ),
                ),
              if (search != null)
                Expanded(
                  child: Padding(
                    padding: EdgeInsets.only(right: tokens.space.page),
                    child: search,
                  ),
                ),
              if (icon != null)
                Tap(
                  onTap: onIcon,
                  child: Container(
                    height: tokens.size.bar,
                    padding: EdgeInsets.symmetric(
                      horizontal: tokens.space.page,
                    ),
                    alignment: Alignment.center,
                    child: AppIcon(icon!),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SearchBox extends StatelessWidget {
  const _SearchBox({
    required this.controller,
    required this.hint,
    required this.onChanged,
    required this.autofocus,
  });

  final TextEditingController controller;
  final String hint;
  final ValueChanged<String> onChanged;
  final bool autofocus;

  void _clear() {
    controller.clear();
    onChanged('');
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      height: tokens.size.search,
      padding: EdgeInsets.only(left: tokens.space.searchLeft),
      decoration: BoxDecoration(
        color: tokens.floor,
        borderRadius: BorderRadius.circular(tokens.radius.key),
      ),
      child: Row(
        children: [
          Expanded(
            child: PlainInput(
              controller: controller,
              hint: hint,
              style: tokens.text.search,
              hintStyle: tokens.text.fieldLabel.copyWith(color: tokens.t3),
              autofocus: autofocus,
              cursorHeight: tokens.size.searchCursor,
              onChanged: onChanged,
              onSubmitted: () {},
            ),
          ),
          ValueListenableBuilder(
            valueListenable: controller,
            builder: (_, value, _) => value.text.isEmpty
                ? SizedBox(width: tokens.space.searchRight)
                : Tap(
                    onTap: _clear,
                    child: Container(
                      height: tokens.size.search,
                      padding: EdgeInsets.symmetric(
                        horizontal: tokens.space.searchRight,
                      ),
                      alignment: Alignment.center,
                      child: AppIcon(
                        AppIcons.clear,
                        size: tokens.size.iconClear,
                        color: tokens.t3,
                      ),
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}
