import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../features/assistant/module.dart';
import '../features/outsourcing/module.dart';
import '../features/wages/module.dart';
import 'web_paths.dart';

typedef TargetBuilder = Widget Function(
  BuildContext context,
  Map<String, dynamic> target,
);

/// 一个功能模块：认得哪些工作台入口、哪些去向，各对应哪个页面。
class FeatureModule {
  const FeatureModule({
    required this.id,
    this.entries = const {},
    this.targets = const {},
    this.webPaths = const [],
    this.tab,
    this.onShellReady,
  });

  final String id;

  /// 工作台入口的 key → 页面。
  final Map<String, WidgetBuilder> entries;

  /// 去向的 kind → 页面。
  final Map<String, TargetBuilder> targets;

  /// 电脑端的哪些地址是这个模块的页面，助手带路时用。
  final List<WebPath> webPaths;

  /// 这个模块自己带一个底部标签时填。
  final TabSpec? tab;

  /// 主界面第一次显示出来以后（打开 App、登录以后）调一次。
  final Future<void> Function(BuildContext context, WidgetRef ref)?
  onShellReady;
}

class TabSpec {
  const TabSpec({
    required this.label,
    required this.icon,
    required this.builder,
  });

  final String label;
  final String icon;
  final WidgetBuilder builder;
}

/// 手机认得的全部功能。服务器给了但这里没有的入口和去向，一律不显示。
class FeatureRegistry {
  FeatureRegistry(this.modules) {
    for (final module in modules) {
      _addAll(_entries, module.entries, module.id);
      _addAll(_targets, module.targets, module.id);
    }
  }

  final List<FeatureModule> modules;
  final _entries = <String, WidgetBuilder>{};
  final _targets = <String, TargetBuilder>{};

  List<TabSpec> get tabs => [for (final module in modules) ?module.tab];

  bool hasEntry(String key) => _entries.containsKey(key);

  bool hasTarget(String kind) => _targets.containsKey(kind);

  Widget buildEntry(BuildContext context, String key) =>
      _entries[key]!(context);

  Widget buildTarget(BuildContext context, Map<String, dynamic> target) =>
      _targets[target['kind']]!(context, target);

  static void _addAll<T>(Map<String, T> all, Map<String, T> added, String id) {
    for (final MapEntry(:key, :value) in added.entries) {
      if (all.containsKey(key)) throw ArgumentError.value(key, id, '登记重了');
      all[key] = value;
    }
  }
}

/// 加一个功能，就在这里加一个模块。
final featureRegistryProvider = Provider<FeatureRegistry>(
  (ref) => FeatureRegistry([outsourcingModule, wagesModule, assistantModule]),
);
