import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/app_config.dart';

/// 工作台上车缝那个入口。
const sewingEntry = 'outsourcing.sewing';

/// 这个人看车缝单走不走仓库那条路，服务器写在车缝那个入口上。
final warehouseViewProvider = Provider<bool>(
  (ref) => ref.watch(
    appConfigProvider.select(
      (config) => [
        for (final group in config.value?.workbench ?? const <WorkbenchGroup>[])
          ...group.entries,
      ].any((entry) => entry.key == sewingEntry && entry.scope == 'warehouse'),
    ),
  ),
);
