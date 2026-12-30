import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// `.btn`：主按钮，占满一行。[onPressed] 是空的就按不动（`.off`）。
/// [light] 是两个并排时左边那个浅的（`.alt`）。
class PrimaryButton extends StatelessWidget {
  const PrimaryButton({
    super.key,
    required this.label,
    this.onPressed,
    this.height,
    this.light = false,
  });

  final String label;
  final VoidCallback? onPressed;
  final double? height;
  final bool light;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final (fill, ink) = switch ((onPressed, light)) {
      (null, _) => (tokens.accentOff, tokens.paper),
      (_, true) => (tokens.tint, tokens.accent),
      _ => (tokens.accent, tokens.paper),
    };
    return Tap(
      onTap: onPressed,
      child: SizedBox(
        width: double.infinity,
        height: height ?? tokens.size.button,
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: fill,
            borderRadius: BorderRadius.circular(tokens.radius.key),
          ),
          child: Center(
            child: Label(label, style: tokens.text.button.copyWith(color: ink)),
          ),
        ),
      ),
    );
  }
}

/// 底部并排的几个按钮，一样宽。只有一个就占满。
class ButtonRow extends StatelessWidget {
  const ButtonRow({super.key, required this.children});

  final List<PrimaryButton> children;

  @override
  Widget build(BuildContext context) {
    return Row(
      spacing: context.tokens.space.actionGap,
      children: [for (final child in children) Expanded(child: child)],
    );
  }
}

/// 登录面板里的主按钮，高一点。
class SheetButton extends StatelessWidget {
  const SheetButton({super.key, required this.label, this.onPressed});

  final String label;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    return PrimaryButton(
      label: label,
      onPressed: onPressed,
      height: context.tokens.size.sheetButton,
    );
  }
}

/// `.btn2`：次按钮，跟着字宽。
class SecondaryButton extends StatelessWidget {
  const SecondaryButton({
    super.key,
    required this.label,
    required this.onPressed,
  });

  final String label;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onPressed,
      child: Container(
        height: tokens.size.smallButton,
        padding: EdgeInsets.symmetric(horizontal: tokens.space.buttonX),
        decoration: BoxDecoration(
          color: tokens.tint,
          borderRadius: BorderRadius.circular(tokens.radius.key),
        ),
        child: Center(
          widthFactor: 1,
          child: Label(
            label,
            style: tokens.text.smallButton.copyWith(color: tokens.accent),
          ),
        ),
      ),
    );
  }
}
