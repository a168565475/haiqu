import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'tap.dart';

class AppTab {
  const AppTab({required this.icon, required this.label});

  final String icon;
  final String label;
}

/// `.tabs` `.tab`：底部标签，当前项蓝字加浅蓝底。
class AppTabBar extends StatelessWidget {
  const AppTabBar({
    super.key,
    required this.items,
    required this.selected,
    required this.onTap,
  });

  final List<AppTab> items;
  final int selected;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      height: tokens.size.tabBar + MediaQuery.paddingOf(context).bottom,
      padding: EdgeInsets.fromLTRB(
        tokens.space.tabTop,
        tokens.space.tabTop,
        tokens.space.tabTop,
        0,
      ),
      decoration: BoxDecoration(
        color: tokens.paper,
        border: Border(
          top: BorderSide(color: tokens.line, width: tokens.size.hairline),
        ),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (index, item) in items.indexed)
            Expanded(
              child: Tap(
                onTap: () => onTap(index),
                child: _Tab(item: item, on: index == selected),
              ),
            ),
        ],
      ),
    );
  }
}

class _Tab extends StatelessWidget {
  const _Tab({required this.item, required this.on});

  final AppTab item;
  final bool on;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final color = on ? tokens.accent : tokens.tabIdle;
    return Column(
      spacing: tokens.space.tabText,
      children: [
        Container(
          width: tokens.size.tabPillWidth,
          height: tokens.size.tabPillHeight,
          alignment: Alignment.center,
          decoration: on
              ? BoxDecoration(
                  color: tokens.tint,
                  borderRadius: BorderRadius.circular(tokens.radius.pill),
                )
              : null,
          child: AppIcon(item.icon, color: color),
        ),
        Label(
          item.label,
          maxLines: 1,
          style: (on ? tokens.text.tabOn : tokens.text.tab).copyWith(
            color: color,
          ),
        ),
      ],
    );
  }
}
