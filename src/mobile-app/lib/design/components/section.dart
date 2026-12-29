import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

/// 通栏分段一个接一个，中间空一条。
class SectionList extends StatelessWidget {
  const SectionList({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Column(spacing: context.tokens.space.section, children: children);
  }
}

/// `.sec`：通栏白块；有标题时标题右边带件数，或者能按的字。
class SectionBlock extends StatelessWidget {
  const SectionBlock({
    super.key,
    this.title,
    this.count,
    this.action,
    this.lead,
    this.gutter = false,
    required this.children,
  });

  final String? title;
  final int? count;

  /// 标题右边的 [LinkText]。
  final Widget? action;

  /// 最上面的 [TitleBlock]。
  final Widget? lead;

  /// `.gut`：和上面空开一条。放在 [SectionList] 里的不用。
  final bool gutter;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final block = ColoredBox(
      color: tokens.paper,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ?lead,
          if (title != null)
            Row(
              children: [
                Expanded(child: _title(context)),
                ?action,
              ],
            ),
          LinedRows(indent: tokens.space.page, children: children),
        ],
      ),
    );
    if (!gutter) return block;
    return Padding(
      padding: EdgeInsets.only(top: tokens.space.section),
      child: block,
    );
  }

  Widget _title(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: _titlePadding(tokens),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        spacing: tokens.space.sectionCount,
        children: [
          Flexible(
            child: Label(
              title!,
              maxLines: 1,
              style: tokens.text.section.copyWith(color: tokens.ink),
            ),
          ),
          if (count != null)
            Num('$count', style: tokens.text.sectionNumber, color: tokens.t3),
        ],
      ),
    );
  }
}

EdgeInsets _titlePadding(AppTokens tokens) => EdgeInsets.fromLTRB(
  tokens.space.page,
  tokens.space.sectionTop,
  tokens.space.page,
  tokens.space.sectionBottom,
);

/// `.lk`：标题右边能按的字，如“全部填上”。四周的空也算进能点的范围。
class LinkText extends StatelessWidget {
  const LinkText(this.text, {super.key, required this.onTap});

  final String text;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: Padding(
        padding: _titlePadding(tokens),
        child: Label(
          text,
          style: tokens.text.link.copyWith(color: tokens.accent),
        ),
      ),
    );
  }
}

/// 一行一行排下来，两行之间一条细线，线从 [indent] 开始。
class LinedRows extends StatelessWidget {
  const LinedRows({super.key, this.indent = 0, required this.children});

  final double indent;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (index, child) in children.indexed)
          if (index == 0)
            child
          else
            Stack(
              children: [
                child,
                Positioned(
                  left: indent,
                  right: 0,
                  top: 0,
                  height: tokens.size.hairline,
                  child: ColoredBox(color: tokens.line),
                ),
              ],
            ),
      ],
    );
  }
}
