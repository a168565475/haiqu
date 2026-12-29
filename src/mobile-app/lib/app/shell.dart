import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../core/app_config.dart';
import '../core/session.dart';
import '../design/components/components.dart';
import '../design/icons.dart';
import '../features/todo/todo_controller.dart';
import 'feature_registry.dart';
import 'strings.dart';

/// 主界面：底部标签，和标签各自的页面。
class Shell extends ConsumerStatefulWidget {
  const Shell({super.key, required this.navigation});

  final StatefulNavigationShell navigation;

  @override
  ConsumerState<Shell> createState() => _ShellState();
}

class _ShellState extends ConsumerState<Shell> {
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: _resumed);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_tellModules());
    });
  }

  /// 挨个来，一个出错不影响别的。
  Future<void> _tellModules() async {
    for (final module in ref.read(featureRegistryProvider).modules) {
      try {
        await module.onShellReady?.call(context, ref);
      } catch (error, stack) {
        FlutterError.reportError(
          FlutterErrorDetails(exception: error, stack: stack),
        );
      }
      if (!mounted) return;
    }
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  /// 回到前台：会话续上 90 天，待办、入口和版本要求都重取。
  void _resumed() {
    unawaited(ref.read(sessionProvider.notifier).keepAlive());
    unawaited(ref.read(todoProvider.notifier).reload());
    unawaited(ref.read(appConfigProvider.notifier).reload());
  }

  @override
  Widget build(BuildContext context) {
    final assistant = ref.watch(
      appConfigProvider.select((config) => config.value?.assistant ?? false),
    );
    final moduleTabs = ref.watch(featureRegistryProvider).tabs;
    // 每个标签对应路由里的第几支；模块的标签没开通时跳过，“我的”总在最后一支。
    final tabs = [
      const (0, AppTab(icon: AppIcons.todo, label: ShellStrings.todo)),
      const (1, AppTab(icon: AppIcons.grid, label: ShellStrings.workbench)),
      if (assistant)
        for (final (index, tab) in moduleTabs.indexed)
          (2 + index, AppTab(icon: tab.icon, label: tab.label)),
      (
        2 + moduleTabs.length,
        const AppTab(icon: AppIcons.user, label: ShellStrings.me),
      ),
    ];
    return Scaffold(
      body: widget.navigation,
      bottomNavigationBar: AppTabBar(
        items: [for (final (_, tab) in tabs) tab],
        selected: tabs.indexWhere(
          (tab) => tab.$1 == widget.navigation.currentIndex,
        ),
        onTap: (index) => widget.navigation.goBranch(tabs[index].$1),
      ),
    );
  }
}
