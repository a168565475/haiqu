import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'field.dart';
import 'label.dart';

/// 最多填 7 位，再多框里放不下，也不会有这么大的数。
const _maxDigits = 7;

/// `.qrow` `.qin`：一行一个数量框，只收数字。
///
/// 填的比 [limit] 大就变红；[limit] 是 0 就是灰的、不能填。
class QtyRow extends StatefulWidget {
  const QtyRow({
    super.key,
    required this.label,
    required this.note,
    required this.limit,
    required this.unit,
    required this.value,
    required this.onChanged,
    this.locked = false,
  });

  final String label;

  /// 名字下面、[limit] 前面的字，如“可拉”。
  final String note;
  final int limit;
  final String unit;
  final int value;
  final ValueChanged<int> onChanged;

  /// 样子不变，只是不能改。
  final bool locked;

  @override
  State<QtyRow> createState() => _QtyRowState();
}

class _QtyRowState extends State<QtyRow> {
  late final _input = TextEditingController(text: _textOf(widget.value));
  final _focus = FocusNode();

  static String _textOf(int value) => value == 0 ? '' : '$value';

  @override
  void initState() {
    super.initState();
    _focus.addListener(() => setState(() {}));
  }

  /// 外面改了数（如“全部填上”），框里跟着改；自己打的字不动它。
  @override
  void didUpdateWidget(QtyRow old) {
    super.didUpdateWidget(old);
    if ((int.tryParse(_input.text) ?? 0) == widget.value) return;
    final text = _textOf(widget.value);
    _input.value = TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }

  @override
  void dispose() {
    _input.dispose();
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    // 已经填了数、后来拉光了的不能关上，得让人改。
    final closed = widget.limit == 0 && widget.value == 0;
    final bad = widget.value > widget.limit;
    return Padding(
      padding: EdgeInsets.symmetric(
        horizontal: tokens.space.page,
        vertical: tokens.space.quantity,
      ),
      child: Row(
        spacing: tokens.space.quantityGap,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Label(
                  widget.label,
                  maxLines: 1,
                  style: tokens.text.row.copyWith(
                    color: closed ? tokens.t3 : tokens.ink,
                  ),
                ),
                SizedBox(height: tokens.space.quantityNote),
                _note(context, bad: bad),
              ],
            ),
          ),
          _box(context, closed: closed, bad: bad),
          Label(
            widget.unit,
            style: tokens.text.side.copyWith(color: tokens.t2),
          ),
        ],
      ),
    );
  }

  Widget _note(BuildContext context, {required bool bad}) {
    final tokens = context.tokens;
    final weight = bad ? FontWeight.w600 : null;
    return Label.rich(
      TextSpan(
        children: [
          TextSpan(text: widget.note),
          WidgetSpan(child: SizedBox(width: tokens.space.quantityNoteNumber)),
          TextSpan(
            text: '${widget.limit}',
            style: tokens.text.limitNumber.copyWith(fontWeight: weight),
          ),
        ],
      ),
      style: tokens.text.rowSub.copyWith(
        color: bad ? tokens.red : tokens.t2,
        fontWeight: weight,
      ),
    );
  }

  Widget _box(BuildContext context, {required bool closed, required bool bad}) {
    final tokens = context.tokens;
    final focused = _focus.hasFocus;
    final scale = MediaQuery.textScalerOf(context);
    final (line, width) = switch ((closed, bad, focused)) {
      (true, _, _) => (tokens.floor, tokens.size.focusLine),
      (_, true, _) => (tokens.red, tokens.size.focusLine),
      (_, _, true) => (tokens.accent, tokens.size.focusLine),
      _ => (tokens.boxLine, tokens.size.badLine),
    };
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: closed || widget.locked ? null : _focus.requestFocus,
      child: Container(
        width: scale.scale(tokens.size.quantityWidth),
        height: scale.scale(tokens.size.quantityHeight),
        padding: EdgeInsets.symmetric(horizontal: tokens.space.quantityX),
        alignment: Alignment.centerRight,
        decoration: BoxDecoration(
          color: closed
              ? tokens.floor
              : focused && !bad
              ? tokens.boxFocus
              : tokens.paper,
          border: Border.all(color: line, width: width),
          borderRadius: BorderRadius.circular(tokens.radius.key),
        ),
        child: PlainInput(
          controller: _input,
          focusNode: _focus,
          hint: '0',
          style: tokens.text.quantity.copyWith(
            color: bad ? tokens.red : tokens.ink,
          ),
          hintStyle: tokens.text.quantity.copyWith(
            color: tokens.boxBlank,
            fontWeight: FontWeight.w500,
          ),
          alignEnd: true,
          hangCursor: !focused,
          digits: true,
          enabled: !closed && !widget.locked,
          cursorHeight: tokens.size.quantityCursor,
          formatters: const [_WholeNumber()],
          onChanged: (text) => widget.onChanged(int.tryParse(text) ?? 0),
        ),
      ),
    );
  }
}

/// 只留数字，前面的 0 去掉。
class _WholeNumber extends TextInputFormatter {
  const _WholeNumber();

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final digits = newValue.text
        .replaceAll(RegExp(r'\D'), '')
        .replaceFirst(RegExp('^0+'), '');
    if (digits == newValue.text && digits.length <= _maxDigits) return newValue;
    if (digits.length > _maxDigits) return oldValue;
    return TextEditingValue(
      text: digits,
      selection: TextSelection.collapsed(offset: digits.length),
    );
  }
}
