import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

/// 工作台的全部分组，最后一组下面留一点空。
class KeyGroups extends StatelessWidget {
  const KeyGroups({super.key, required this.children});

  final List<KeyGroup> children;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(bottom: context.tokens.space.page),
      child: Column(children: children),
    );
  }
}

/// `.grp`：工作台的一组，名字加按键。
class KeyGroup extends StatelessWidget {
  const KeyGroup({super.key, required this.title, required this.children});

  final String title;
  final List<KeyTile> children;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        GroupTitle(title),
        KeyGrid(children: children),
      ],
    );
  }
}

/// `.grp h2`：工作台的分组名。
class GroupTitle extends StatelessWidget {
  const GroupTitle(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.groupTop,
        tokens.space.page,
        tokens.space.groupBottom,
      ),
      child: Align(
        alignment: Alignment.centerLeft,
        child: Label(
          text,
          style: tokens.text.section.copyWith(color: tokens.ink),
        ),
      ),
    );
  }
}

/// `.keys`：功能按键一排三个。
class KeyGrid extends StatelessWidget {
  const KeyGrid({super.key, required this.children});

  final List<KeyTile> children;

  static const _columns = 3;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: tokens.space.page),
      child: Column(
        spacing: tokens.space.keyGap,
        children: [
          for (var start = 0; start < children.length; start += _columns)
            Row(
              spacing: tokens.space.keyGap,
              children: [
                for (var i = start; i < start + _columns; i++)
                  Expanded(
                    child: i < children.length
                        ? children[i]
                        : const SizedBox.shrink(),
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

/// `.key` `.badge`：一个功能，有事要办时右边带件数。
class KeyTile extends StatelessWidget {
  const KeyTile({
    super.key,
    required this.title,
    this.badge = 0,
    required this.onTap,
  });

  final String title;
  final int badge;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: Container(
        height: tokens.size.key,
        padding: EdgeInsets.only(
          left: tokens.space.keyLeft,
          right: tokens.space.keyRight,
        ),
        decoration: BoxDecoration(
          color: tokens.paper,
          borderRadius: BorderRadius.circular(tokens.radius.key),
        ),
        child: Row(
          children: [
            Expanded(
              child: Label(
                title,
                maxLines: 1,
                style: tokens.text.key.copyWith(color: tokens.ink),
              ),
            ),
            if (badge > 0) _Badge(badge),
          ],
        ),
      ),
    );
  }
}

class _Badge extends StatelessWidget {
  const _Badge(this.count);

  final int count;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      constraints: BoxConstraints(
        minWidth: tokens.size.badge,
        minHeight: tokens.size.badge,
      ),
      padding: EdgeInsets.symmetric(horizontal: tokens.space.badgeX),
      decoration: BoxDecoration(
        color: tokens.accent,
        borderRadius: BorderRadius.circular(tokens.radius.badge),
      ),
      child: Center(
        widthFactor: 1,
        heightFactor: 1,
        child: Num('$count', style: tokens.text.badge, color: tokens.paper),
      ),
    );
  }
}
