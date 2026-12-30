import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'tap.dart';

/// 最多长到几行，再多就在框里滚。
const _mostLines = 5;

/// `.inbar`：打字的框和发送键。给了 [onStop] 时发送键换成停止键，字照样能打。
/// 没有字时发送键是浅的、按不动。
class ChatInput extends StatelessWidget {
  const ChatInput({
    super.key,
    required this.controller,
    required this.hint,
    required this.maxLength,
    this.onSend,
    this.onStop,
  });

  final TextEditingController controller;
  final String hint;
  final int maxLength;
  final VoidCallback? onSend;
  final VoidCallback? onStop;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return ColoredBox(
      color: tokens.floor,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          tokens.space.inputX,
          tokens.space.inputTop,
          tokens.space.inputX,
          tokens.space.inputBottom,
        ),
        child: ValueListenableBuilder(
          valueListenable: controller,
          builder: (context, value, _) => Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            spacing: tokens.space.inputTop,
            children: [
              Expanded(child: _field(context, empty: value.text.isEmpty)),
              _key(context, empty: value.text.trim().isEmpty),
            ],
          ),
        ),
      ),
    );
  }

  Widget _field(BuildContext context, {required bool empty}) {
    final tokens = context.tokens;
    final style = tokens.text.dialogText.copyWith(color: tokens.ink);
    return Container(
      constraints: BoxConstraints(minHeight: tokens.size.send),
      padding: EdgeInsets.symmetric(
        horizontal: tokens.space.inputTextX,
        vertical: tokens.space.inputTextY,
      ),
      decoration: BoxDecoration(
        color: tokens.paper,
        borderRadius: BorderRadius.circular(tokens.radius.input),
      ),
      child: Stack(
        children: [
          if (empty) Label(hint, style: style.copyWith(color: tokens.t3)),
          TextField(
            controller: controller,
            minLines: 1,
            maxLines: _mostLines,
            autocorrect: false,
            keyboardType: TextInputType.multiline,
            inputFormatters: [LengthLimitingTextInputFormatter(maxLength)],
            style: style,
            strutStyle: fixedLine(context, style),
            decoration: const InputDecoration.collapsed(hintText: null),
          ),
        ],
      ),
    );
  }

  /// `.send`
  Widget _key(BuildContext context, {required bool empty}) {
    final tokens = context.tokens;
    final stops = onStop != null;
    final onTap = stops
        ? onStop
        : empty
        ? null
        : onSend;
    return Tap(
      onTap: onTap,
      child: Container(
        key: const ValueKey('send'),
        width: tokens.size.send,
        height: tokens.size.send,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: stops
              ? tokens.ink
              : onTap == null
              ? tokens.accentOff
              : tokens.accent,
          borderRadius: BorderRadius.circular(tokens.radius.input),
        ),
        child: stops
            ? Container(
                width: tokens.size.stop,
                height: tokens.size.stop,
                decoration: BoxDecoration(
                  color: tokens.paper,
                  borderRadius: BorderRadius.circular(tokens.radius.stop),
                ),
              )
            : AppIcon(
                AppIcons.up,
                size: tokens.size.iconSend,
                color: tokens.paper,
              ),
      ),
    );
  }
}
