import 'package:flutter/widgets.dart';
import 'package:go_router/go_router.dart';

/// 每一屏的地址。
abstract final class Routes {
  static const start = '/';
  static const update = '/update';
  static const login = '/login';
  static const todo = '/todo';
  static const workbench = '/workbench';
  static const me = '/me';
  static const password = '/password';
  static const entry = '/entry';
  static const target = '/target';

  static String tab(int index) => '/tab/$index';
}

/// 页面里要打开别的页面时用。打开的都盖在标签上面，带返回。
extension OpenPages on BuildContext {
  void openPassword() => push(Routes.password);

  void openEntry(String key) => push('${Routes.entry}/$key');

  /// 从那一页回来时才算完。
  Future<void> openTarget(Map<String, dynamic> target) =>
      push(Routes.target, extra: target);

  /// 打开模块自己的下一页，不用在登记表里登记。从那一页回来时才算完，回来的是它
  /// 关掉时给的。从标签里打开的也盖住底部标签。
  ///
  /// 不经过 go_router：登录状态一变它会照地址重建，带在 extra 里的页面就丢了。
  Future<T?> openPage<T>(Widget page) =>
      Navigator.of(this, rootNavigator: true).push(_plain<T>(page));

  /// 用 [page] 换掉现在这一页，按返回回不到这一页。只能换 [openPage] 打开的。
  void replacePage(Widget page) =>
      Navigator.of(this).pushReplacement(_plain<void>(page));
}

/// 换页不带过渡效果。
Route<T> _plain<T>(Widget page) => PageRouteBuilder<T>(
  transitionDuration: Duration.zero,
  reverseTransitionDuration: Duration.zero,
  pageBuilder: (_, _, _) => page,
);
