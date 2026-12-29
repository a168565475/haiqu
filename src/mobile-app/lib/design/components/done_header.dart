import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'nav_bar.dart';
import 'title_block.dart';

/// `.done`：登记成功页的上半，没有返回。
class DoneHeader extends StatelessWidget {
  const DoneHeader({
    super.key,
    required this.label,
    required this.total,
    required this.unit,
    required this.name,
    required this.soft,
    required this.number,
  });

  final String label;
  final int total;
  final String unit;
  final String name;
  final String soft;
  final String number;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: darkStatusBar,
      child: Container(
        width: double.infinity,
        color: tokens.paper,
        padding: EdgeInsets.fromLTRB(
          tokens.space.page,
          MediaQuery.paddingOf(context).top + tokens.space.doneTop,
          tokens.space.page,
          tokens.space.doneBottom,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Label(label, style: tokens.text.done.copyWith(color: tokens.green)),
            SizedBox(height: tokens.space.doneNumber),
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Label.rich(
                TextSpan(
                  children: [
                    TextSpan(text: '$total'),
                    WidgetSpan(child: SizedBox(width: tokens.space.doneUnit)),
                    TextSpan(
                      text: unit,
                      style: tokens.text.kvStrong.copyWith(color: tokens.t2),
                    ),
                  ],
                ),
                style: tokens.text.doneNumber.copyWith(color: tokens.ink),
              ),
            ),
            SizedBox(height: tokens.space.doneName),
            NameAndNumber(name: name, soft: soft, number: number),
          ],
        ),
      ),
    );
  }
}
