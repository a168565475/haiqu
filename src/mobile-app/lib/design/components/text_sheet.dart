import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'buttons.dart';
import 'label.dart';
import 'sheet_frame.dart';

/// 从底下出来一块让人写几句话，一出来就能打字。点外面或按返回是不写了，字还留在
/// [controller] 里。
///
/// 按 [action] 时调 [onSubmit]，办的时候关不掉：回来是空的才关；回来一句话就不关，
/// 按钮上面用红字写出来，没什么要说的给 `''`。
Future<void> showTextSheet(
  BuildContext context, {
  required String title,
  required String action,
  required TextEditingController controller,
  required int maxLength,
  required bool Function(String text) canSubmit,
  required Future<String?> Function(String text) onSubmit,
}) => showGeneralDialog<void>(
  context: context,
  barrierColor: context.tokens.shade,
  barrierDismissible: true,
  barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
  transitionDuration: Duration.zero,
  pageBuilder: (_, _, _) => Align(
    alignment: Alignment.bottomCenter,
    child: TextSheet(
      title: title,
      action: action,
      controller: controller,
      maxLength: maxLength,
      canSubmit: canSubmit,
      onSubmit: onSubmit,
    ),
  ),
);

/// `.psheet .box`：标题，一个能换行的框，一个按钮。
class TextSheet extends StatefulWidget {
  const TextSheet({
    super.key,
    required this.title,
    required this.action,
    required this.controller,
    required this.maxLength,
    required this.canSubmit,
    required this.onSubmit,
  });

  final String title;
  final String action;
  final TextEditingController controller;
  final int maxLength;
  final bool Function(String text) canSubmit;
  final Future<String?> Function(String text) onSubmit;

  @override
  State<TextSheet> createState() => _TextSheetState();
}

class _TextSheetState extends State<TextSheet> {
  bool _busy = false;
  String _note = '';

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _note = '';
    });
    final note = await widget.onSubmit(widget.controller.text);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _note = note ?? '';
    });
    if (note == null) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return PopScope(
      canPop: !_busy,
      child: SheetFrame(
        title: widget.title,
        child: Padding(
          padding: EdgeInsets.fromLTRB(
            tokens.space.page,
            tokens.space.pickTitle,
            tokens.space.page,
            tokens.space.writeButton + tokens.space.pickBottom,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Flexible(child: _box(context)),
              SizedBox(height: tokens.space.writeBottom),
              if (_note.isNotEmpty) ...[
                Label(
                  _note,
                  style: tokens.text.note.copyWith(color: tokens.red),
                ),
                SizedBox(height: tokens.space.note),
              ],
              ValueListenableBuilder(
                valueListenable: widget.controller,
                builder: (_, value, _) => PrimaryButton(
                  label: widget.action,
                  onPressed: !_busy && widget.canSubmit(value.text)
                      ? _submit
                      : null,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _box(BuildContext context) {
    final tokens = context.tokens;
    final style = tokens.text.kv.copyWith(color: tokens.ink);
    return Container(
      constraints: BoxConstraints(minHeight: tokens.size.write),
      padding: EdgeInsets.symmetric(
        horizontal: tokens.space.writeX,
        vertical: tokens.space.writeY,
      ),
      decoration: BoxDecoration(
        color: tokens.boxFocus,
        border: Border.all(color: tokens.accent, width: tokens.size.focusLine),
        borderRadius: BorderRadius.circular(tokens.radius.key),
      ),
      child: TextField(
        controller: widget.controller,
        autofocus: true,
        readOnly: _busy,
        maxLines: null,
        autocorrect: false,
        keyboardType: TextInputType.multiline,
        inputFormatters: [LengthLimitingTextInputFormatter(widget.maxLength)],
        style: style,
        strutStyle: fixedLine(context, style),
        decoration: const InputDecoration.collapsed(hintText: null),
      ),
    );
  }
}
