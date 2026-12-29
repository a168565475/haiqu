import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';

/// `.field`：登录的输入框。[bad] 时红边。
class AppField extends StatefulWidget {
  const AppField({
    super.key,
    required this.label,
    required this.controller,
    required this.hint,
    this.number = false,
    this.secret = false,
    this.bad = false,
    this.onChanged,
    this.onSubmitted,
    this.formatters,
  });

  final String label;
  final TextEditingController controller;
  final String hint;

  /// 填的是号码：数字字体、数字键盘。
  final bool number;

  /// 填的是密码：显示成圆点。
  final bool secret;
  final bool bad;
  final ValueChanged<String>? onChanged;

  /// 键盘上的“完成”。不给就是“下一项”。
  final VoidCallback? onSubmitted;
  final List<TextInputFormatter>? formatters;

  @override
  State<AppField> createState() => _AppFieldState();
}

class _AppFieldState extends State<AppField> {
  final _focus = FocusNode();

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: _focus.requestFocus,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: tokens.floor,
          borderRadius: BorderRadius.circular(tokens.radius.key),
          border: widget.bad
              ? Border.all(color: tokens.red, width: tokens.size.badLine)
              : null,
        ),
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: tokens.size.field),
          child: Padding(
            padding: EdgeInsets.symmetric(horizontal: tokens.space.field),
            child: Row(
              children: [
                SizedBox(
                  width: tokens.size.fieldLabel,
                  child: Label(
                    widget.label,
                    style: tokens.text.fieldLabel.copyWith(color: tokens.t2),
                  ),
                ),
                Expanded(
                  child: PlainInput(
                    controller: widget.controller,
                    focusNode: _focus,
                    hint: widget.hint,
                    number: widget.number,
                    secret: widget.secret,
                    onChanged: widget.onChanged,
                    onSubmitted: widget.onSubmitted,
                    formatters: widget.formatters,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// `.ferr`：输错时的红字。
class FieldError extends StatelessWidget {
  const FieldError(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: tokens.space.error),
      child: Label(text, style: tokens.text.error.copyWith(color: tokens.red)),
    );
  }
}

/// 没有边框的输入，[AppField] 和密码行共用。
class PlainInput extends StatelessWidget {
  const PlainInput({
    super.key,
    required this.controller,
    required this.hint,
    this.focusNode,
    this.number = false,
    this.secret = false,
    this.alignEnd = false,
    this.onChanged,
    this.onSubmitted,
    this.formatters,
  });

  final TextEditingController controller;
  final FocusNode? focusNode;
  final String hint;
  final bool number;
  final bool secret;
  final bool alignEnd;
  final ValueChanged<String>? onChanged;
  final VoidCallback? onSubmitted;
  final List<TextInputFormatter>? formatters;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final style = number
        ? tokens.text.fieldNumber
        : secret
        ? tokens.text.secret
        : tokens.text.kv;
    return TextField(
      controller: controller,
      focusNode: focusNode,
      onChanged: onChanged,
      onSubmitted: onSubmitted == null ? null : (_) => onSubmitted!(),
      textInputAction: onSubmitted == null
          ? TextInputAction.next
          : TextInputAction.done,
      inputFormatters: formatters,
      obscureText: secret,
      autocorrect: false,
      enableSuggestions: false,
      keyboardType: number ? TextInputType.phone : null,
      textAlign: alignEnd ? TextAlign.end : TextAlign.start,
      style: style.copyWith(color: tokens.ink),
      strutStyle: fixedLine(context, style),
      decoration: InputDecoration.collapsed(
        hintText: hint,
        hintStyle: tokens.text.kv.copyWith(color: tokens.t3),
      ),
    );
  }
}
