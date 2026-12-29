import 'package:material_ui/material_ui.dart';

import '../theme.dart';

/// 一屏的架子：顶部固定，中间能滚，底下可以有操作条。
class AppPage extends StatelessWidget {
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

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final body = SingleChildScrollView(
      controller: controller,
      physics: onRefresh == null ? null : const AlwaysScrollableScrollPhysics(),
      child: SizedBox(
        width: double.infinity,
        child: Column(children: children),
      ),
    );
    return Scaffold(
      body: Column(
        children: [
          header,
          Expanded(
            child: onRefresh == null
                ? body
                : RefreshIndicator(
                    onRefresh: onRefresh!,
                    color: tokens.accent,
                    backgroundColor: tokens.paper,
                    child: body,
                  ),
          ),
          ?bottom,
        ],
      ),
    );
  }
}
