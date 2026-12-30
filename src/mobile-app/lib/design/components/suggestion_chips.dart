import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// `.fu`：接下来可以问的几句，放不下就换行。
class SuggestionChips extends StatelessWidget {
  const SuggestionChips(this.items, {super.key, required this.onTap});

  final List<String> items;

  /// 点了第几个；是空的就都按不动。
  final ValueChanged<int>? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final onTap = this.onTap;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: tokens.space.suggestionEdge),
      child: Wrap(
        spacing: tokens.space.chipGap,
        runSpacing: tokens.space.chipGap,
        children: [
          for (final (index, item) in items.indexed)
            Tap(
              onTap: onTap == null ? null : () => onTap(index),
              child: DecoratedBox(
                decoration: BoxDecoration(
                  color: tokens.paper,
                  borderRadius: BorderRadius.circular(tokens.radius.suggestion),
                ),
                child: Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: tokens.space.suggestionX,
                    vertical: tokens.space.suggestionY,
                  ),
                  child: Label(
                    item,
                    style: tokens.text.chip.copyWith(color: tokens.ink),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
