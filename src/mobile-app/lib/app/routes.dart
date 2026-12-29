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
  static const page = '/page';

  static String tab(int index) => '/tab/$index';
}

/// 页面里要打开别的页面时用。打开的都盖在标签上面，带返回。
extension OpenPages on BuildContext {
  void openPassword() => push(Routes.password);

  void openEntry(String key) => push('${Routes.entry}/$key');

  /// 从那一页回来时才算完。
  Future<void> openTarget(Map<String, dynamic> target) =>
      push(Routes.target, extra: target);

  /// 打开模块自己的下一页，不用在登记表里登记。从那一页回来时才算完。
  Future<void> openPage(Widget page) => push(Routes.page, extra: page);

  /// 用 [page] 换掉现在这一页，按返回回不到这一页。
  void replacePage(Widget page) => pushReplacement(Routes.page, extra: page);
}
