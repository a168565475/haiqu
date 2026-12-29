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

  void openTarget(Map<String, dynamic> target) =>
      push(Routes.target, extra: target);
}
