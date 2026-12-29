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
    this.onNearEnd,
    this.controller,
  });

  final Widget header;
  final List<Widget> children;
  final Widget? bottom;

  /// 下拉时调；不给就不能下拉。
  final RefreshCallback? onRefresh;

  /// 往下滑到只剩不到一屏时调，会连着调好几次。
  final VoidCallback? onNearEnd;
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
    if (depth != 0 || metrics.axis != Axis.vertical) return false;
    final scrolled = metrics.pixels > 0;
    if (scrolled != _scrolled) setState(() => _scrolled = scrolled);
    if (metrics.extentAfter < metrics.viewportDimension) {
      widget.onNearEnd?.call();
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
          child: Column(
            children: [
              ...widget.children,
              // 底下没有操作条时，最后一行不能被手机的手势条挡住。
              if (widget.bottom == null)
                SizedBox(height: MediaQuery.paddingOf(context).bottom),
            ],
          ),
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
