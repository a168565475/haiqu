import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'field.dart';
import 'num.dart';
import 'tap.dart';

/// `.kv`：左边名字，右边是数字、箭头，或者都没有。
class KvRow extends StatelessWidget {
  const KvRow({super.key, required this.label, this.number, this.onTap})
    : inSheet = false;

  /// 登录面板里的一行：左右不再留边，名字灰、数字黑。
  const KvRow.sheet({super.key, required this.label, this.number})
    : inSheet = true,
      onTap = null;

  final String label;
  final String? number;
  final VoidCallback? onTap;
  final bool inSheet;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: _KvFrame(
        flush: inSheet,
        label: label,
        labelColor: inSheet ? tokens.t2 : tokens.ink,
        child: Row(
          mainAxisAlignment: MainAxisAlignment.end,
          spacing: tokens.space.kvGo,
          children: [
            if (number != null)
              Num(number!, color: inSheet ? tokens.ink : tokens.t2),
            if (onTap != null)
              // 箭头图形右边有空，往外挪一点才和别的行对齐。
              Transform.translate(
                offset: Offset(tokens.space.goInset, 0),
                child: AppIcon(
                  AppIcons.go,
                  size: tokens.size.iconGo,
                  color: tokens.chevron,
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// `.kv` 里填密码的一行。[error] 是服务器说的话，显示在这一项下面。
class SecretRow extends StatelessWidget {
  const SecretRow({
    super.key,
    required this.label,
    required this.controller,
    required this.hint,
    this.error,
    this.onChanged,
    this.onSubmitted,
  });

  final String label;
  final TextEditingController controller;
  final String hint;
  final String? error;
  final ValueChanged<String>? onChanged;
  final VoidCallback? onSubmitted;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return _KvFrame(
      label: label,
      labelColor: tokens.ink,
      below: error == null ? null : FieldError.inRow(error!),
      child: PlainInput(
        controller: controller,
        hint: hint,
        secret: true,
        alignEnd: true,
        onChanged: onChanged,
        onSubmitted: onSubmitted,
      ),
    );
  }
}

/// `.kv.out`：居中的红字，如退出登录。
class DangerRow extends StatelessWidget {
  const DangerRow({super.key, required this.label, required this.onTap});

  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: Padding(
        padding: EdgeInsets.all(tokens.space.kv),
        child: Label(
          label,
          textAlign: TextAlign.center,
          style: tokens.text.kvStrong.copyWith(color: tokens.red),
        ),
      ),
    );
  }
}

class _KvFrame extends StatelessWidget {
  const _KvFrame({
    required this.label,
    required this.labelColor,
    required this.child,
    this.flush = false,
    this.below,
  });

  final String label;
  final Color labelColor;
  final bool flush;
  final Widget child;
  final Widget? below;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.symmetric(
        horizontal: flush ? 0 : tokens.space.page,
        vertical: tokens.space.kv,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            spacing: tokens.space.rowGap,
            children: [
              Label(label, style: tokens.text.kv.copyWith(color: labelColor)),
              Expanded(child: child),
            ],
          ),
          ?below,
        ],
      ),
    );
  }
}
