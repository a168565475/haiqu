import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:package_info_plus/package_info_plus.dart';

import 'api_error.dart';
import 'app_config.dart';
import 'session.dart';

sealed class StartupState {}

/// 刚打开，还在问服务器。
class Starting extends StartupState {}

/// 版本太旧，挡住。
class UpdateRequired extends StartupState {
  UpdateRequired({
    required this.current,
    required this.latest,
    required this.downloadUrl,
  });

  final String current;
  final String latest;
  final String downloadUrl;
}

class Started extends StartupState {}

final startupProvider = NotifierProvider<StartupController, StartupState>(
  StartupController.new,
);

/// 打开的先后：取配置 → 版本太旧就停 → 问会话还认不认 → 登录页或主界面。
class StartupController extends Notifier<StartupState> {
  @override
  StartupState build() {
    // 一直开着没关的 App，回到前台重取配置时也要能拦住。
    ref.listen(appConfigProvider, (_, next) {
      final config = next.value;
      if (state is Started && config != null) unawaited(_blockIfOld(config));
    });
    unawaited(_run());
    return Starting();
  }

  Future<void> _run() async {
    final config = await _config();
    if (config != null && await _blockIfOld(config)) return;
    final session = ref.read(sessionProvider.notifier);
    try {
      await session.restore();
      unawaited(session.keepAlive());
    } on ApiError {
      // 没连上：存着会话的进主界面，在那里再试；没登录过的去登录页。
      if (!await session.hasSavedSession()) session.expire();
    }
    if (ref.mounted) state = Started();
  }

  /// 配置取不到不拦人。
  Future<AppConfig?> _config() async {
    try {
      return await ref.read(appConfigProvider.future);
    } catch (_) {
      return null;
    }
  }

  Future<bool> _blockIfOld(AppConfig config) async {
    final current = (await PackageInfo.fromPlatform()).version;
    if (!ref.mounted || !mustUpdate(current, config.minVersion)) return false;
    state = UpdateRequired(
      current: current,
      latest: config.latestVersion,
      downloadUrl: config.downloadUrl,
    );
    return true;
  }
}
