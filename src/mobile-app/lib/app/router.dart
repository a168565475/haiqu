import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../core/session.dart';
import '../core/startup.dart';
import '../core/strings.dart';
import '../design/components/components.dart';
import '../features/auth/login_page.dart';
import '../features/me/change_password_page.dart';
import '../features/me/me_page.dart';
import '../features/todo/todo_page.dart';
import '../features/update/update_page.dart';
import '../features/workbench/workbench_page.dart';
import 'feature_registry.dart';
import 'routes.dart';
import 'shell.dart';

final routerProvider = Provider<GoRouter>((ref) {
  final registry = ref.watch(featureRegistryProvider);
  final changed = ValueNotifier(0);
  ref
    ..listen(startupProvider, (_, _) => changed.value++)
    ..listen(sessionProvider, (_, _) => changed.value++);

  final router = GoRouter(
    refreshListenable: changed,
    redirect: (_, state) => _redirect(ref, state.matchedLocation),
    routes: [
      _page(
        Routes.start,
        (_, _) => const BrandScaffold(brand: CommonStrings.brand),
      ),
      _page(
        Routes.update,
        (_, _) => UpdatePage(ref.read(startupProvider) as UpdateRequired),
      ),
      _page(Routes.login, (_, _) => const LoginPage()),
      StatefulShellRoute.indexedStack(
        pageBuilder: (_, state, shell) => NoTransitionPage(
          key: state.pageKey,
          child: Shell(navigation: shell),
        ),
        branches: [
          _branch(Routes.todo, (_) => const TodoPage()),
          _branch(Routes.workbench, (_) => const WorkbenchPage()),
          for (final (index, tab) in registry.tabs.indexed)
            _branch(Routes.tab(index), tab.builder),
          _branch(Routes.me, (_) => const MePage()),
        ],
      ),
      _page(Routes.password, (_, _) => const ChangePasswordPage()),
      _page(
        '${Routes.entry}/:key',
        (context, state) =>
            registry.buildEntry(context, state.pathParameters['key']!),
      ),
      _page(
        Routes.target,
        (context, state) =>
            registry.buildTarget(context, state.extra! as Map<String, dynamic>),
      ),
      _page(Routes.page, (_, state) => state.extra! as Widget),
    ],
  );
  ref.onDispose(() {
    router.dispose();
    changed.dispose();
  });
  return router;
});

/// 该在哪一屏，只看启动走到哪一步、登没登录。
String? _redirect(Ref ref, String at) {
  final wanted = switch ((
    ref.read(startupProvider),
    ref.read(sessionProvider),
  )) {
    (Starting(), _) => Routes.start,
    (UpdateRequired(), _) => Routes.update,
    (Started(), SignedOut()) => Routes.login,
    (Started(), _) =>
      const {Routes.start, Routes.update, Routes.login}.contains(at)
          ? Routes.todo
          : at,
  };
  return wanted == at ? null : wanted;
}

/// 换页不带过渡效果。
GoRoute _page(
  String path,
  Widget Function(BuildContext, GoRouterState) builder,
) => GoRoute(
  path: path,
  pageBuilder: (context, state) =>
      NoTransitionPage(key: state.pageKey, child: builder(context, state)),
);

StatefulShellBranch _branch(String path, WidgetBuilder builder) =>
    StatefulShellBranch(
      routes: [_page(path, (context, _) => builder(context))],
    );
