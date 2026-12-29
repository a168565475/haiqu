import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'field.dart';
import 'go_arrow.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

/// 一行里右边的内容：字，或者用数字字体的单号、日期。
sealed class KvPart {
  const KvPart(this.text);

  final String text;
}

class KvText extends KvPart {
  const KvText(super.text);
}

class KvNumber extends KvPart {
  const KvNumber(super.text);
}

/// `.kv`：左边名字，右边是数字、箭头，或者都没有。
class KvRow extends StatelessWidget {
  const KvRow({super.key, required this.label, this.number, this.onTap})
    : inSheet = false,
      value = null,
      arrow = onTap != null;

  /// 登录面板里的一行：左右不再留边，名字灰、数字黑。
  const KvRow.sheet({super.key, required this.label, this.number})
    : inSheet = true,
      value = null,
      arrow = false,
      onTap = null;

  /// `.val`：右边是填好的内容，名字灰、内容黑，几样之间空一个字。
  /// 眼下不能点、但本来能点的，用 [arrow] 留住箭头。
  const KvRow.value({
    super.key,
    required this.label,
    required List<KvPart> this.value,
    this.onTap,
    bool arrow = false,
  }) : inSheet = false,
       number = null,
       arrow = arrow || onTap != null;

  final String label;
  final String? number;
  final List<KvPart>? value;
  final VoidCallback? onTap;
  final bool arrow;
  final bool inSheet;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Tap(
      onTap: onTap,
      child: _KvFrame(
        flush: inSheet,
        label: label,
        labelColor: inSheet || value != null ? tokens.t2 : tokens.ink,
        child: Row(
          mainAxisAlignment: MainAxisAlignment.end,
          spacing: tokens.space.kvGo,
          children: [
            if (number != null)
              Num(number!, color: inSheet ? tokens.ink : tokens.t2),
            if (value != null) Flexible(child: _value(context)),
            if (arrow) GoArrow(color: tokens.chevron),
          ],
        ),
      ),
    );
  }

  Widget _value(BuildContext context) {
    final tokens = context.tokens;
    return Label.rich(
      TextSpan(
        children: [
          for (final (index, part) in value!.indexed) ...[
            if (index > 0) const TextSpan(text: '　'),
            TextSpan(
              text: part.text,
              style: part is KvNumber ? tokens.text.kvNumber : null,
            ),
          ],
        ],
      ),
      maxLines: 1,
      style: tokens.text.kvStrong.copyWith(color: tokens.ink),
    );
  }
}

/// `.kv` 里直接打字的一行，如备注。
class InputRow extends StatelessWidget {
  const InputRow({
    super.key,
    required this.label,
    required this.controller,
    required this.hint,
    this.locked = false,
    this.onChanged,
  });

  final String label;
  final TextEditingController controller;
  final String hint;

  /// 样子不变，只是不能改。
  final bool locked;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return _KvFrame(
      label: label,
      labelColor: tokens.t2,
      child: PlainInput(
        controller: controller,
        hint: hint,
        style: tokens.text.kvStrong,
        alignEnd: true,
        hangCursor: true,
        enabled: !locked,
        onChanged: onChanged,
        onSubmitted: () {},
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
