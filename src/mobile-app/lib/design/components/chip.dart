import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// `.fbar`：列表上面放开关的一条。
class ChipBar extends StatelessWidget {
  const ChipBar({super.key, required this.children});

  final List<ToggleChip> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.chipBarTop,
        tokens.space.page,
        tokens.space.chipBarBottom,
      ),
      child: Row(spacing: tokens.space.chipGap, children: children),
    );
  }
}

/// `.chip`：开关，勾上是蓝底白字。
class ToggleChip extends StatelessWidget {
  const ToggleChip({
    super.key,
    required this.label,
    required this.on,
    required this.onChanged,
  });

  final String label;
  final bool on;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Semantics(
      toggled: on,
      child: Tap(
        onTap: () => onChanged(!on),
        child: Container(
          constraints: BoxConstraints(minHeight: tokens.size.chip),
          padding: EdgeInsets.symmetric(horizontal: tokens.space.chipX),
          decoration: BoxDecoration(
            color: on ? tokens.accent : tokens.paper,
            borderRadius: BorderRadius.circular(tokens.radius.chip),
          ),
          child: Center(
            widthFactor: 1,
            heightFactor: 1,
            child: Label(
              label,
              style: on
                  ? tokens.text.chipOn.copyWith(color: tokens.paper)
                  : tokens.text.chip.copyWith(color: tokens.t2),
            ),
          ),
        ),
      ),
    );
  }
}
