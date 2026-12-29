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

/// `.nm`：名字后面跟着颜色，颜色细一号，两样之间空 [gap]。
class NameLabel extends StatelessWidget {
  const NameLabel(
    this.name, {
    super.key,
    required this.soft,
    required this.style,
    required this.gap,
    this.maxLines,
  });

  final String name;
  final String soft;
  final TextStyle style;
  final double gap;
  final int? maxLines;

  @override
  Widget build(BuildContext context) {
    return Label.rich(
      TextSpan(
        children: [
          TextSpan(text: name),
          if (soft.isNotEmpty) ...[
            WidgetSpan(child: SizedBox(width: gap)),
            TextSpan(text: soft, style: thin),
          ],
        ],
      ),
      style: style,
      maxLines: maxLines,
    );
  }
}

/// 一行里要细一号的那几个字。
const thin = TextStyle(fontWeight: FontWeight.w400);

StrutStyle fixedLine(BuildContext context, TextStyle style) =>
    StrutStyle.fromTextStyle(
      DefaultTextStyle.of(context).style.merge(style),
      forceStrutHeight: true,
    );
