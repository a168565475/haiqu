import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api_error.dart';
import 'session.dart';

class WorkbenchEntry {
  WorkbenchEntry({required this.key, required this.title, this.scope = ''});

  factory WorkbenchEntry.fromJson(Map<String, dynamic> json) => WorkbenchEntry(
    key: json['key'] as String,
    title: json['title'] as String,
    scope: json['scope'] as String? ?? '',
  );

  final String key;
  final String title;

  /// 这个人进去以后按哪条路看，一般是空的。
  final String scope;
}

class WorkbenchGroup {
  WorkbenchGroup({
    required this.key,
    required this.title,
    required this.entries,
  });

  factory WorkbenchGroup.fromJson(Map<String, dynamic> json) => WorkbenchGroup(
    key: json['key'] as String,
    title: json['title'] as String,
    entries: [
      for (final entry in json['entries'] as List)
        WorkbenchEntry.fromJson(entry as Map<String, dynamic>),
    ],
  );

  final String key;
  final String title;
  final List<WorkbenchEntry> entries;
}

/// `app/config/`：版本信息；登录后再加上这个人是谁、能用什么。
class AppConfig {
  AppConfig({
    required this.minVersion,
    required this.latestVersion,
    required this.downloadUrl,
    this.hasPerson = false,
    this.assistant = false,
    this.workbench = const [],
    this.displayName = '',
    this.roleTitles = const [],
  });

  factory AppConfig.fromJson(Map<String, dynamic> json) {
    final profile = json['profile'] as Map<String, dynamic>?;
    return AppConfig(
      minVersion: json['min_version'] as String,
      latestVersion: json['latest_version'] as String,
      downloadUrl: json['download_url'] as String,
      hasPerson: profile != null,
      assistant: json['assistant'] == true,
      workbench: [
        for (final group in json['workbench'] as List? ?? const [])
          WorkbenchGroup.fromJson(group as Map<String, dynamic>),
      ],
      displayName: profile?['display_name'] as String? ?? '',
      roleTitles: [
        for (final title in profile?['role_titles'] as List? ?? const [])
          title as String,
      ],
    );
  }

  final String minVersion;
  final String latestVersion;
  final String downloadUrl;

  /// 是不是登录以后取的。
  final bool hasPerson;
  final bool assistant;
  final List<WorkbenchGroup> workbench;
  final String displayName;
  final List<String> roleTitles;

  /// 没有任何权限的人：什么入口都没有。
  factory AppConfig.nothing() =>
      AppConfig(minVersion: '0', latestVersion: '0', downloadUrl: '');

  AppConfig withoutPerson() => AppConfig(
    minVersion: minVersion,
    latestVersion: latestVersion,
    downloadUrl: downloadUrl,
  );
}

/// 按点分段比数字，缺的段当 0。不成样子的抛 [FormatException]。
int compareVersions(String a, String b) {
  final left = _parts(a);
  final right = _parts(b);
  for (var i = 0; i < left.length || i < right.length; i++) {
    final difference =
        (i < left.length ? left[i] : 0) - (i < right.length ? right[i] : 0);
    if (difference != 0) return difference;
  }
  return 0;
}

List<int> _parts(String version) {
  final numbers = version.split('+').first.split('.');
  if (!numbers.every(RegExp(r'^\d+$').hasMatch)) {
    throw FormatException('版本号不成样子', version);
  }
  return [for (final number in numbers) int.parse(number)];
}

/// 服务器给的版本号不成样子时，当作不用更新，不能因此把人挡在外面。
bool mustUpdate(String current, String minimum) {
  try {
    return compareVersions(current, minimum) < 0;
  } on FormatException {
    return false;
  }
}

final appConfigProvider = AsyncNotifierProvider<AppConfigController, AppConfig>(
  AppConfigController.new,
  // 取不到就让页面显示没连上，由人再试，不在背后一直重试。
  retry: (_, _) => null,
);

class AppConfigController extends AsyncNotifier<AppConfig> {
  @override
  Future<AppConfig> build() {
    ref.listen(sessionProvider, (_, session) {
      switch (session) {
        case SignedIn():
          if (state.value?.hasPerson != true) reload();
        case SignedOut():
          // 上一个人的入口和姓名不能留给下一个登录的人。
          final config = state.value;
          if (config != null) state = AsyncData(config.withoutPerson());
        case SessionUnknown():
      }
    });
    return _load();
  }

  Future<void>? _reloading;

  /// 重取。正在取就等那一次，不重复发。
  Future<void> reload() =>
      _reloading ??= _reload().whenComplete(() => _reloading = null);

  /// 取不到时，原来取到过这个人的就照样留着，没取到过的算没连上。
  Future<void> _reload() async {
    bool hasPerson() => state.value?.hasPerson ?? false;
    if (!hasPerson()) state = const AsyncLoading();
    final next = await AsyncValue.guard(() async {
      final session = ref.read(sessionProvider.notifier);
      await session.ensureKnown();
      try {
        return await _load();
      } on ForbiddenError {
        // 没分岗位的人后端一律不让进：先核实还是不是这个人，再当作什么都没有。
        await session.restore();
        return state.value?.withoutPerson() ?? AppConfig.nothing();
      }
    });
    if (!ref.mounted || next.error is StaleError) return;
    if (next.hasError && hasPerson()) return;
    state = next;
  }

  Future<AppConfig> _load() async {
    final answer = await ref.read(apiClientProvider).get('/api/v1/app/config/');
    return AppConfig.fromJson(answer['data'] as Map<String, dynamic>);
  }
}
