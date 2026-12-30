import 'package:erp/app/feature_registry.dart';
import 'package:erp/app/router.dart';
import 'package:erp/app/routes.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'fake_adapter.dart';
import 'features.dart';

extension PageTester on WidgetTester {
  /// 打开 App 再打开 [page]，盖在标签上面，和从工作台点进去一样。
  ///
  /// 从 [page] 再打开单子时，页面上写着去的是哪种、哪一张。
  Future<void> openOver(
    FakeAdapter server,
    Widget page, {
    Map<String, String> stored = const {},
    List<Override> overrides = const [],
  }) async {
    await openApp(
      server,
      stored: stored,
      overrides: [_only(page), ...overrides],
    );
    await _push();
  }

  /// 杀掉 App 再打开，再打开 [page]。
  Future<void> reopenOver(FakeAdapter server, Widget page) async {
    await reopenApp(server, overrides: [_only(page)]);
    await _push();
  }

  Future<void> _push() async {
    container.read(routerProvider).push('${Routes.entry}/page');
    await settle();
  }

  Override _only(Widget page) => withModules([
    FeatureModule(
      id: 'test',
      entries: {'page': (_) => page},
      targets: {
        'outsourcing_order': (_, target) =>
            FakeFeaturePage('单子 ${target['access']} ${target['id']}'),
      },
    ),
  ]);

  /// 手机的返回键。
  Future<void> goBack() async {
    await binding.handlePopRoute();
    await settle();
  }
}
