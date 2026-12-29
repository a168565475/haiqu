import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';

/// 通栏分段一个接一个，中间空一条。
class SectionList extends StatelessWidget {
  const SectionList({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Column(spacing: context.tokens.space.section, children: children);
  }
}

/// `.sec`：通栏白块；有标题时标题右边带件数。
class SectionBlock extends StatelessWidget {
  const SectionBlock({
    super.key,
    this.title,
    this.count,
    required this.children,
  });

  final String? title;
  final int? count;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return ColoredBox(
      color: tokens.paper,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null)
            Padding(
              padding: EdgeInsets.fromLTRB(
                tokens.space.page,
                tokens.space.sectionTop,
                tokens.space.page,
                tokens.space.sectionBottom,
              ),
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
                    Num(
                      '$count',
                      style: tokens.text.sectionNumber,
                      color: tokens.t3,
                    ),
                ],
              ),
            ),
          LinedRows(indent: tokens.space.page, children: children),
        ],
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
