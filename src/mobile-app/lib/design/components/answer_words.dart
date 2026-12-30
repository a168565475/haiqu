import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'answer_blocks.dart';
import 'label.dart';

/// 回答里的一段字：加粗的加粗，[links] 里的词是蓝的、能点。
class AnswerWords extends StatefulWidget {
  const AnswerWords(
    this.spans, {
    super.key,
    required this.style,
    this.links = const [],
    this.onLink,
    this.textAlign,
  });

  final List<AnswerSpan> spans;
  final TextStyle style;
  final Iterable<String> links;

  /// 给的是 [links] 里的那个写法。
  final ValueChanged<String>? onLink;
  final TextAlign? textAlign;

  @override
  State<AnswerWords> createState() => _AnswerWordsState();
}

class _AnswerWordsState extends State<AnswerWords> {
  final _recognizers = <TapGestureRecognizer>[];

  @override
  void dispose() {
    _forget();
    super.dispose();
  }

  void _forget() {
    for (final recognizer in _recognizers) {
      recognizer.dispose();
    }
    _recognizers.clear();
  }

  @override
  Widget build(BuildContext context) {
    _forget();
    final matcher = _matcher(widget.links);
    return Label.rich(
      TextSpan(
        children: [
          for (final span in widget.spans)
            TextSpan(
              style: span.bold
                  ? const TextStyle(fontWeight: FontWeight.w600)
                  : null,
              children: matcher == null
                  ? [TextSpan(text: span.text)]
                  : _linked(span.text, matcher),
            ),
        ],
      ),
      style: widget.style,
      textAlign: widget.textAlign,
    );
  }

  List<InlineSpan> _linked(String text, RegExp matcher) {
    final accent = TextStyle(color: context.tokens.accent);
    final parts = <InlineSpan>[];
    text.splitMapJoin(
      matcher,
      onMatch: (match) {
        final found = match[0]!;
        final link = widget.links.firstWhere(
          (link) => link.toUpperCase() == found.toUpperCase(),
        );
        final recognizer = TapGestureRecognizer()
          ..onTap = () => widget.onLink?.call(link);
        _recognizers.add(recognizer);
        parts.add(TextSpan(text: found, style: accent, recognizer: recognizer));
        return '';
      },
      onNonMatch: (rest) {
        if (rest.isNotEmpty) parts.add(TextSpan(text: rest));
        return '';
      },
    );
    return parts;
  }

  /// 长的在前。HT26001 后面跟着 -2 的是另一张单，不能只认前半截。
  static RegExp? _matcher(Iterable<String> links) {
    final words = [
      for (final link in links)
        if (link.isNotEmpty) RegExp.escape(link),
    ]..sort((a, b) => b.length.compareTo(a.length));
    if (words.isEmpty) return null;
    return RegExp(
      '(?<![A-Za-z0-9])(?:${words.join('|')})(?![A-Za-z0-9]|-\\d)',
      caseSensitive: false,
    );
  }
}
