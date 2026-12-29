import 'package:material_ui/material_ui.dart';

/// 所有文字都用它：行高固定成样式里写的，不会因为中文、数字混排就把行撑高。
class Label extends StatelessWidget {
  const Label(
    this.text, {
    super.key,
    required this.style,
    this.maxLines,
    this.textAlign,
  }) : span = null;

  /// 一行里有几种样式，如单号加小字。
  const Label.rich(
    InlineSpan this.span, {
    super.key,
    required this.style,
    this.maxLines,
  }) : text = null,
       textAlign = null;

  final String? text;
  final InlineSpan? span;
  final TextStyle style;

  /// 写了就在放不下时用省略号。
  final int? maxLines;
  final TextAlign? textAlign;

  @override
  Widget build(BuildContext context) {
    return Text.rich(
      span ?? TextSpan(text: text),
      style: style,
      strutStyle: fixedLine(context, style),
      maxLines: maxLines,
      overflow: maxLines == null ? null : TextOverflow.ellipsis,
      textAlign: textAlign,
    );
  }
}

StrutStyle fixedLine(BuildContext context, TextStyle style) =>
    StrutStyle.fromTextStyle(
      DefaultTextStyle.of(context).style.merge(style),
      forceStrutHeight: true,
    );
