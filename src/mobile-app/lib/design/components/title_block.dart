import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';

/// `.ttl`：表单、一份工价顶上的产品和任务单号。
class TitleBlock extends StatelessWidget {
  const TitleBlock({
    super.key,
    required this.name,
    required this.soft,
    required this.number,
    this.notes = const [],
  });

  final String name;
  final String soft;
  final String number;

  /// `.by`：单号下面的小字，一样一行。
  final List<String> notes;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Container(
      padding: EdgeInsets.fromLTRB(
        tokens.space.page,
        tokens.space.titleTop,
        tokens.space.page,
        tokens.space.titleBottom,
      ),
      decoration: BoxDecoration(
        border: Border(
          bottom: BorderSide(color: tokens.line, width: tokens.size.hairline),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          NameAndNumber(name: name, soft: soft, number: number),
          for (final note in notes) ...[
            SizedBox(height: tokens.space.titleNote),
            Label(note, style: tokens.text.rowSub.copyWith(color: tokens.t2)),
          ],
        ],
      ),
    );
  }
}

/// 产品和颜色一行，任务单号一行。登记拉货和成功页都这样写。
class NameAndNumber extends StatelessWidget {
  const NameAndNumber({
    super.key,
    required this.name,
    required this.soft,
    required this.number,
  });

  final String name;
  final String soft;
  final String number;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        NameLabel(
          name,
          soft: soft,
          gap: tokens.space.nameSoft,
          style: tokens.text.name.copyWith(color: tokens.ink),
        ),
        SizedBox(height: tokens.space.titleNumber),
        Num(number, style: tokens.text.taskNumber, color: tokens.t2),
      ],
    );
  }
}
