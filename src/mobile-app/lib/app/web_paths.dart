import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/app_config.dart';
import 'feature_registry.dart';

/// 电脑端的一种地址，对应手机上的哪一页。
class WebPath {
  const WebPath(this.pattern, {required this.entries, required this.target});

  /// 如 `/workshop/wage-schemes/{id}`，`{id}` 是一段编号。
  final String pattern;

  /// 工作台上有其中一个入口的人才进得去。
  final Set<String> entries;

  /// 手机上的去向，[id] 是地址里的编号，没有就是空的。
  final Map<String, dynamic> Function(String id) target;
}

const _id = r'([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})';

/// 助手带路给的是电脑端的地址，在这里换成手机上的去向。各模块自己登记自己的。
class WebPaths {
  WebPaths(FeatureRegistry registry, this._entries)
    : _known = [
        for (final module in registry.modules)
          for (final path in module.webPaths)
            (RegExp('^${path.pattern.replaceAll('{id}', _id)}/?\$'), path),
      ];

  final List<(RegExp, WebPath)> _known;

  /// 这个人工作台上有的入口。
  final Set<String> _entries;

  /// 手机上没有这一页，或者这个人进不去，是空的。问号后面的条件不看。
  Map<String, dynamic>? resolve(String address) {
    final path = address.split(RegExp('[?#]')).first;
    for (final (pattern, page) in _known) {
      final match = pattern.firstMatch(path);
      if (match == null) continue;
      if (!page.entries.any(_entries.contains)) return null;
      return page.target(match.groupCount > 0 ? match[1]! : '');
    }
    return null;
  }
}

final webPathsProvider = Provider<WebPaths>((ref) {
  final workbench = ref.watch(
    appConfigProvider.select((config) => config.value?.workbench),
  );
  return WebPaths(ref.watch(featureRegistryProvider), {
    for (final group in workbench ?? const <WorkbenchGroup>[])
      for (final entry in group.entries) entry.key,
  });
});
