import 'package:flutter/services.dart';

/// 手机号边输边分成 3-4-4。带字母的登录名不动。
class PhoneFormat extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final digits = strip(newValue.text);
    if (!RegExp(r'^\d{1,11}$').hasMatch(digits)) return newValue;

    final before = strip(newValue.selection.textBefore(newValue.text)).length;
    return TextEditingValue(
      text: _group(digits),
      selection: TextSelection.collapsed(
        offset: _group(digits.substring(0, before)).length,
      ),
    );
  }

  /// 送出去之前把空格去掉。
  static String strip(String text) => text.replaceAll(' ', '');

  static String _group(String digits) => [
    for (final (start, end) in const [(0, 3), (3, 7), (7, 11)])
      if (digits.length > start)
        digits.substring(start, digits.length < end ? digits.length : end),
  ].join(' ');
}
