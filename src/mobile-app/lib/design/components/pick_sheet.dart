import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'section.dart';
import 'tap.dart';

/// 从底下出来一块让人选。[rows] 里选中时调 `choose`；点外面或按返回是没选。
Future<T?> showPickSheet<T>(
  BuildContext context, {
  required String title,
  required List<PickRow> Function(ValueChanged<T> choose) rows,
}) => showGeneralDialog<T>(
  context: context,
  barrierColor: context.tokens.shade,
  barrierDismissible: true,
  barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
  transitionDuration: Duration.zero,
  pageBuilder: (context, _, _) => Align(
    alignment: Alignment.bottomCenter,
    child: PickSheet(
      title: title,
      children: rows((value) => Navigator.pop(context, value)),
    ),
  ),
);

/// `.psheet`：白色的一块，上面两个角是圆的。
class PickSheet extends StatelessWidget {
  const PickSheet({super.key, required this.title, required this.children});

  final String title;
  final List<PickRow> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final safe = MediaQuery.paddingOf(context);
    return Material(
      color: tokens.paper,
      borderRadius: BorderRadius.vertical(
        top: Radius.circular(tokens.radius.pickSheet),
      ),
      clipBehavior: Clip.antiAlias,
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.sizeOf(context).height - safe.top,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: EdgeInsets.fromLTRB(
                tokens.space.page,
                tokens.space.pickTop,
                tokens.space.page,
                tokens.space.pickTitle,
              ),
              child: Label(
                title,
                style: tokens.text.pickTitle.copyWith(color: tokens.ink),
              ),
            ),
            Flexible(
              child: SingleChildScrollView(
                child: LinedRows(
                  indent:
                      tokens.space.page +
                      tokens.size.radio +
                      tokens.space.rowGap,
                  children: children,
                ),
              ),
            ),
            SizedBox(height: tokens.space.pickBottom + safe.bottom),
          ],
        ),
      ),
    );
  }
}

/// `.pick`：能选的一行。[onTap] 是空的就是选不了（`.no`），变灰。
class PickRow extends StatelessWidget {
  const PickRow({
    super.key,
    required this.title,
    this.soft = '',
    this.sub = '',
    this.number = '',
    this.value,
    this.valueLabel = '',
    this.selected = false,
    this.onTap,
  });

  final String title;
  final String soft;
  final String sub;
  final String number;

  /// 右边的数和它下面的字，如 1230“可拉”。
  final int? value;
  final String valueLabel;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final off = onTap == null;
    final subStyle = number.isEmpty ? tokens.text.caption : tokens.text.rowSub;
    return Tap(
      onTap: onTap,
      child: Padding(
        padding: EdgeInsets.symmetric(
          horizontal: tokens.space.page,
          vertical: tokens.space.rowGap,
        ),
        child: Row(
          spacing: tokens.space.rowGap,
          children: [
            _radio(tokens, off: off),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  NameLabel(
                    title,
                    soft: soft,
                    gap: tokens.space.nameSoft,
                    maxLines: 1,
                    style: tokens.text.pick.copyWith(
                      color: off ? tokens.t3 : tokens.ink,
                    ),
                  ),
                  if (sub.isNotEmpty) ...[
                    SizedBox(height: tokens.space.rowSub),
                    Label.rich(
                      TextSpan(
                        children: [
                          TextSpan(text: sub),
                          if (number.isNotEmpty) ...[
                            WidgetSpan(
                              child: SizedBox(width: tokens.space.pickNumber),
                            ),
                            TextSpan(
                              text: number,
                              style: tokens.text.rowNumber,
                            ),
                          ],
                        ],
                      ),
                      maxLines: 1,
                      style: subStyle.copyWith(
                        color: off ? tokens.t3 : tokens.t2,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            if (value != null)
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Num(
                    '$value',
                    style: tokens.text.pickNumber,
                    color: off ? tokens.t3 : tokens.ink,
                  ),
                  Label(
                    valueLabel,
                    style: tokens.text.pickUnit.copyWith(color: tokens.t2),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }

  /// `.radio`
  Widget _radio(AppTokens tokens, {required bool off}) => Container(
    width: tokens.size.radio,
    height: tokens.size.radio,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      color: off ? tokens.floor : tokens.paper,
      border: Border.all(
        color: off
            ? tokens.radioOff
            : selected
            ? tokens.accent
            : tokens.radio,
        width: selected ? tokens.size.radioOn : tokens.size.radioLine,
      ),
    ),
  );
}
