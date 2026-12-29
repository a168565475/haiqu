import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// 一屏的架子：顶部固定，中间能滚，底下可以有操作条。
class AppPage extends StatefulWidget {
  const AppPage({
    super.key,
    required this.header,
    this.children = const [],
    this.bottom,
    this.onRefresh,
    this.controller,
  });

  final Widget header;
  final List<Widget> children;
  final Widget? bottom;

  /// 下拉时调；不给就不能下拉。
  final RefreshCallback? onRefresh;
  final ScrollController? controller;

  /// 这一屏往上滚过没有。
  static bool isScrolled(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_Scrolled>()?.scrolled ??
      false;

  @override
  State<AppPage> createState() => _AppPageState();
}

class _AppPageState extends State<AppPage> {
  bool _scrolled = false;

  bool _moved(ScrollMetrics metrics, int depth) {
    final scrolled = metrics.pixels > 0;
    if (depth == 0 && metrics.axis == Axis.vertical && scrolled != _scrolled) {
      setState(() => _scrolled = scrolled);
    }
    return false;
  }

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final onRefresh = widget.onRefresh;
    final body = NotificationListener<ScrollNotification>(
      onNotification: (moved) => _moved(moved.metrics, moved.depth),
      child: SingleChildScrollView(
        controller: widget.controller,
        physics: onRefresh == null
            ? null
            : const AlwaysScrollableScrollPhysics(),
        child: SizedBox(
          width: double.infinity,
          child: Column(children: widget.children),
        ),
      ),
    );
    return Scaffold(
      body: _Scrolled(
        scrolled: _scrolled,
        child: Column(
          children: [
            widget.header,
            Expanded(
              child: onRefresh == null
                  ? body
                  : RefreshIndicator(
                      onRefresh: onRefresh,
                      color: tokens.accent,
                      backgroundColor: tokens.paper,
                      child: body,
                    ),
            ),
            ?widget.bottom,
          ],
        ),
      ),
    );
  }
}

class _Scrolled extends InheritedWidget {
  const _Scrolled({required this.scrolled, required super.child});

  final bool scrolled;

  @override
  bool updateShouldNotify(_Scrolled old) => scrolled != old.scrolled;
}
