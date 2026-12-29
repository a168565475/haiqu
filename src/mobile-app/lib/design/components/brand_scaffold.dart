import 'dart:math';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'buttons.dart';
import 'dark_header.dart';
import 'field.dart';

/// `.login` `.sheet`：深蓝底、品牌字、底部白色面板。
/// 不给 [children] 就只有品牌字，是刚打开时的那一屏。
class BrandScaffold extends StatelessWidget {
  const BrandScaffold({
    super.key,
    required this.brand,
    this.children = const [],
  });

  final String brand;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: lightStatusBar,
      child: Scaffold(
        backgroundColor: tokens.brand,
        // 键盘出来时面板自己长高，不用整屏往上挤。
        resizeToAvoidBottomInset: false,
        body: LayoutBuilder(
          builder: (context, constraints) {
            final height = constraints.maxHeight;
            final sheet = min(tokens.size.sheet, height);
            return Column(
              children: [
                Expanded(child: _Brand(brand)),
                if (children.isEmpty)
                  SizedBox(height: sheet)
                else
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      minHeight: sheet,
                      maxHeight: height,
                    ),
                    child: _Sheet(children: children),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }
}

/// 稿子上品牌字离顶 214，面板上面一共 452；屏高不一样时按这个比例放。
class _Brand extends StatelessWidget {
  const _Brand(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final style = tokens.text.brand;
    final line = style.fontSize! * style.height!;
    final free = tokens.size.brandArea - line;
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxHeight < line) return const SizedBox.shrink();
        return Align(
          alignment: Alignment(-1, 2 * tokens.size.brandTop / free - 1),
          child: Padding(
            padding: EdgeInsets.only(left: tokens.space.brandLeft),
            child: MediaQuery.withNoTextScaling(
              child: Label(text, style: style.copyWith(color: tokens.onBrand)),
            ),
          ),
        );
      },
    );
  }
}

class _Sheet extends StatelessWidget {
  const _Sheet({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final covered = max(
      MediaQuery.viewInsetsOf(context).bottom,
      MediaQuery.paddingOf(context).bottom,
    );
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(
        color: tokens.paper,
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(tokens.radius.sheet),
        ),
      ),
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(
          tokens.space.sheetX,
          tokens.space.sheetTop,
          tokens.space.sheetX,
          tokens.space.sheetButton + covered,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final (index, child) in children.indexed) ...[
              if (index > 0) SizedBox(height: _gapBefore(context, child)),
              child,
            ],
          ],
        ),
      ),
    );
  }

  double _gapBefore(BuildContext context, Widget child) {
    final space = context.tokens.space;
    return switch (child) {
      AppField() => space.fieldGap,
      FieldError() => space.fieldErrorGap,
      SheetButton() => space.sheetButton,
      _ => 0,
    };
  }
}

/// `.sheet h2`：面板里的标题。
class SheetTitle extends StatelessWidget {
  const SheetTitle(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.only(bottom: tokens.space.sheetTitle),
      child: Label(
        text,
        style: tokens.text.sheetTitle.copyWith(color: tokens.ink),
      ),
    );
  }
}
