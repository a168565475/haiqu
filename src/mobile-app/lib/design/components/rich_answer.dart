import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'answer_blocks.dart';
import 'answer_table.dart';
import 'answer_words.dart';
import 'label.dart';

/// `.ai`：助手的一段回答，带排版。[links] 里的词能点，点了调 [onLink]。
class RichAnswer extends StatelessWidget {
  const RichAnswer(this.text, {super.key, this.links = const [], this.onLink});

  final String text;
  final Iterable<String> links;
  final ValueChanged<String>? onLink;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final blocks = parseAnswer(text);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (index, block) in blocks.indexed) ...[
          if (index > 0)
            SizedBox(
              height: block is AnswerTable || blocks[index - 1] is AnswerTable
                  ? tokens.space.chatGap
                  : tokens.space.answerBlock,
            ),
          if (block is AnswerTable)
            AnswerTableCard(block, links: links, onLink: onLink)
          else
            FractionallySizedBox(
              alignment: Alignment.centerLeft,
              widthFactor: 0.92,
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: tokens.space.answerX),
                child: _words(context, block),
              ),
            ),
        ],
      ],
    );
  }

  Widget _words(BuildContext context, AnswerBlock block) {
    final tokens = context.tokens;
    final style = tokens.text.answer.copyWith(color: tokens.ink);
    AnswerWords words(List<AnswerSpan> spans, {bool heading = false}) =>
        AnswerWords(
          spans,
          style: heading ? style.copyWith(fontWeight: FontWeight.w600) : style,
          links: links,
          onLink: onLink,
        );
    Widget rows(
      double gap,
      double narrowest,
      Iterable<(String, List<AnswerSpan>)> items,
    ) => Table(
      columnWidths: const {0: IntrinsicColumnWidth(), 1: FlexColumnWidth()},
      children: [
        for (final (mark, spans) in items)
          TableRow(
            children: [
              Container(
                constraints: BoxConstraints(minWidth: narrowest + gap),
                padding: EdgeInsets.only(right: gap),
                child: Label(mark, style: style.copyWith(color: tokens.t2)),
              ),
              words(spans),
            ],
          ),
      ],
    );
    return switch (block) {
      AnswerText(:final spans, :final heading) => words(
        spans,
        heading: heading,
      ),
      AnswerList(:final items) => rows(tokens.space.answerMark, 0, [
        for (final item in items) (item.mark, item.spans),
      ]),
      AnswerPairs(:final items) => rows(
        tokens.space.answerTerm,
        tokens.size.answerTerm,
        [for (final item in items) (item.term, item.spans)],
      ),
      AnswerTable() => const SizedBox.shrink(),
    };
  }
}

/// `.wait`：回答的位置上一行浅色的话，如“正在查”。
class AnswerNote extends StatelessWidget {
  const AnswerNote(this.text, {super.key}) : small = false;

  /// 回答下面的小字，如提醒。
  const AnswerNote.small(this.text, {super.key}) : small = true;

  final String text;
  final bool small;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: tokens.space.answerX),
      child: Label(
        text,
        style: (small ? tokens.text.caption : tokens.text.wait).copyWith(
          color: tokens.t3,
        ),
      ),
    );
  }
}
