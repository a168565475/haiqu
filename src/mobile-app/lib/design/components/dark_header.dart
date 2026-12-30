import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// 深色顶部上，手机状态栏的字用白的。
const lightStatusBar = SystemUiOverlayStyle(
  statusBarColor: Colors.transparent,
  statusBarIconBrightness: Brightness.light,
  statusBarBrightness: Brightness.dark,
  systemNavigationBarColor: Colors.transparent,
  systemNavigationBarIconBrightness: Brightness.dark,
  systemNavigationBarContrastEnforced: false,
);

/// `.top` `.bar` `.sub`：一级页面的深蓝顶部。
class DarkHeader extends StatelessWidget {
  const DarkHeader({
    super.key,
    required this.title,
    this.sub,
    this.plain = false,
    this.actions = const [],
    this.child,
  });

  final String title;
  final String? sub;

  /// 下面不接看板时，底下多留一点（`.top.plain`）。
  final bool plain;

  /// 标题右边能按的图标，按先后从左到右。
  final List<(String icon, VoidCallback onTap)> actions;

  /// 顶部里标题下面的东西，如分组名。
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    // 两个图标之间的空一人一半，算进各自能点的范围。
    final half = tokens.space.headerIcon / 2;
    return _BrandTop(
      bottom: plain ? tokens.space.headerPlain : 0,
      children: [
        Padding(
          padding: EdgeInsets.only(
            left: tokens.space.header,
            right: tokens.space.header - (actions.isEmpty ? 0 : half),
          ),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: tokens.size.bar),
            child: Row(
              children: [
                Expanded(
                  child: Label(
                    title,
                    style: tokens.text.title.copyWith(color: tokens.onBrand),
                  ),
                ),
                for (final (icon, onTap) in actions)
                  Tap(
                    onTap: onTap,
                    child: Container(
                      height: tokens.size.bar,
                      padding: EdgeInsets.symmetric(horizontal: half),
                      alignment: Alignment.center,
                      child: AppIcon(icon, color: tokens.onBrand),
                    ),
                  ),
              ],
            ),
          ),
        ),
        if (sub != null)
          Padding(
            padding: EdgeInsets.symmetric(horizontal: tokens.space.header),
            child: Label(
              sub!,
              style: tokens.text.sub.copyWith(color: tokens.onBrandSoft),
            ),
          ),
        ?child,
      ],
    );
  }
}

/// `.who`：“我的”顶上的姓名和岗位。
class PersonHeader extends StatelessWidget {
  const PersonHeader({super.key, required this.name, required this.roles});

  final String name;
  final String roles;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return _BrandTop(
      bottom: tokens.space.headerWho,
      children: [
        Padding(
          padding: EdgeInsets.symmetric(horizontal: tokens.space.header),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Label(
                name,
                maxLines: 1,
                style: tokens.text.who.copyWith(color: tokens.onBrand),
              ),
              Label(
                roles,
                style: tokens.text.whoRoles.copyWith(color: tokens.onBrandSoft),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// `.wtabs`：工作台顶上的分组名，点了跳到那一组。
class GroupTabs extends StatefulWidget {
  const GroupTabs({
    super.key,
    required this.titles,
    required this.selected,
    required this.onTap,
  });

  final List<String> titles;
  final int selected;
  final ValueChanged<int> onTap;

  @override
  State<GroupTabs> createState() => _GroupTabsState();
}

class _GroupTabsState extends State<GroupTabs> {
  final _selectedTab = GlobalKey();

  @override
  void didUpdateWidget(GroupTabs old) {
    super.didUpdateWidget(old);
    if (old.selected == widget.selected) return;
    // 一排放不下时，把选中的那个滚进来。
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final tab = _selectedTab.currentContext;
      if (tab == null || !tab.mounted) return;
      final position = Scrollable.of(tab).position;
      final box = tab.findRenderObject()!;
      position
        ..ensureVisible(
          box,
          alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtStart,
        )
        ..ensureVisible(
          box,
          alignment: 1,
          alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
        );
    });
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    // 两个名字之间的空一人一半，算进各自能点的范围。
    final half = tokens.space.groupTab / 2;
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: EdgeInsets.symmetric(horizontal: tokens.space.header - half),
      child: Row(
        children: [
          for (final (index, title) in widget.titles.indexed)
            Tap(
              key: index == widget.selected ? _selectedTab : null,
              onTap: () => widget.onTap(index),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: half),
                child: _GroupTab(title: title, on: index == widget.selected),
              ),
            ),
        ],
      ),
    );
  }
}

class _GroupTab extends StatelessWidget {
  const _GroupTab({required this.title, required this.on});

  final String title;
  final bool on;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final style = on
        ? tokens.text.groupTabOn.copyWith(color: tokens.onBrand)
        : tokens.text.groupTab.copyWith(color: tokens.onBrandSoft);
    return Container(
      height: tokens.size.groupTabs,
      padding: EdgeInsets.only(top: tokens.space.groupTabTop),
      decoration: on
          ? BoxDecoration(
              border: Border(
                bottom: BorderSide(
                  color: tokens.onBrand,
                  width: tokens.size.tabMark,
                ),
              ),
            )
          : null,
      alignment: Alignment.topLeft,
      child: Label(title, style: style),
    );
  }
}

class _BrandTop extends StatelessWidget {
  const _BrandTop({required this.bottom, required this.children});

  final double bottom;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: lightStatusBar,
      child: Container(
        width: double.infinity,
        color: context.tokens.brand,
        padding: EdgeInsets.only(
          top: MediaQuery.paddingOf(context).top,
          bottom: bottom,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: children,
        ),
      ),
    );
  }
}
