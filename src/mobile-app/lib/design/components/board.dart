import 'package:material_ui/material_ui.dart';

import '../icons.dart';
import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

/// `.board`：待办顶上的看板，深蓝底，接在 [DarkHeader] 下面。
class Board extends StatelessWidget {
  const Board({super.key, required this.children});

  final List<BoardRow> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return ColoredBox(
      color: tokens.brand,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          tokens.space.header,
          tokens.space.boardTop,
          tokens.space.header,
          tokens.space.boardBottom,
        ),
        child: Column(children: children),
      ),
    );
  }
}

/// `.brow`：一类要办的事和件数。件数是 0 时数字变淡，不带箭头。
class BoardRow extends StatelessWidget {
  const BoardRow({
    super.key,
    required this.title,
    required this.value,
    this.onTap,
  });

  final String title;
  final int value;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final zero = value == 0;
    final opens = onTap != null && !zero;
    return Tap(
      onTap: opens ? onTap : null,
      child: Container(
        constraints: BoxConstraints(minHeight: tokens.size.board),
        padding: EdgeInsets.only(top: tokens.size.boardLine),
        decoration: BoxDecoration(
          border: Border(
            top: BorderSide(
              color: tokens.onBrandLine,
              width: tokens.size.boardLine,
            ),
          ),
        ),
        child: Row(
          children: [
            Expanded(
              child: Label(
                title,
                maxLines: 1,
                style: tokens.text.board.copyWith(color: tokens.onBrand),
              ),
            ),
            Num(
              '$value',
              style: tokens.text.boardNumber,
              color: zero ? tokens.onBrandZero : tokens.onBrand,
            ),
            SizedBox(width: tokens.space.boardGo),
            // 没有箭头时照样留出它的位置，数字才上下对齐。
            SizedBox(
              width: tokens.size.iconGo - tokens.space.goInset,
              height: tokens.size.iconGo,
              child: opens
                  ? OverflowBox(
                      alignment: Alignment.centerLeft,
                      maxWidth: tokens.size.iconGo,
                      child: AppIcon(
                        AppIcons.go,
                        size: tokens.size.iconGo,
                        color: tokens.onBrandGo,
                      ),
                    )
                  : null,
            ),
          ],
        ),
      ),
    );
  }
}
