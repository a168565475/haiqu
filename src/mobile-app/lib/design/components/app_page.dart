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
  });

  final Widget header;
  final List<Widget> children;
  final Widget? bottom;

  /// 下拉时调；不给就不能下拉。
  final RefreshCallback? onRefresh;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final body = SingleChildScrollView(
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
