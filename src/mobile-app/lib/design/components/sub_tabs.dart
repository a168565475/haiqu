import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

class SubTab {
  const SubTab(this.title, this.count);

  final String title;

  /// 还没取到就是空的，不显示。
  final int? count;
}

/// `.subtabs`：白色顶部下面的一排标签，名字后面带件数，选中的蓝字加下划线。
class SubTabs extends StatelessWidget {
  const SubTabs({
    super.key,
    required this.items,
    required this.selected,
    required this.onTap,
  });

  final List<SubTab> items;

  /// 还不知道开哪个时是空的，一个都不加下划线。
  final int? selected;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    // 两个名字之间的空一人一半，算进各自能点的范围。
    final half = tokens.space.craftTab / 2;
    return Container(
      height: tokens.size.craftTabs,
      width: double.infinity,
      decoration: BoxDecoration(
        color: tokens.paper,
        border: Border(
          bottom: BorderSide(color: tokens.line, width: tokens.size.hairline),
        ),
      ),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: EdgeInsets.symmetric(horizontal: tokens.space.page - half),
        child: Row(
          children: [
            for (final (index, item) in items.indexed)
              Tap(
                onTap: () => onTap(index),
                child: Padding(
                  padding: EdgeInsets.symmetric(horizontal: half),
                  child: _tab(context, item, on: index == selected),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _tab(BuildContext context, SubTab item, {required bool on}) {
    final tokens = context.tokens;
    final color = on ? tokens.accent : tokens.t2;
    final style = on ? tokens.text.groupTabOn : tokens.text.groupTab;
    return Container(
      height: tokens.size.craftTabs,
      padding: EdgeInsets.only(top: tokens.space.craftTabTop),
      alignment: Alignment.topLeft,
      decoration: on
          ? BoxDecoration(
              border: Border(
                bottom: BorderSide(color: color, width: tokens.size.tabMark),
              ),
            )
          : null,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        spacing: tokens.space.craftTabCount,
        children: [
          Label(item.title, style: style.copyWith(color: color)),
          if (item.count != null)
            Num('${item.count}', style: tokens.text.sideNumber, color: color),
        ],
      ),
    );
  }
}
