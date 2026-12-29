import 'dart:async';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api_client.dart';
import 'api_error.dart';
import 'config.dart';
import 'cookie_storage.dart';
import 'device.dart';

const _logoutPatience = Duration(seconds: 5);

sealed class SessionState {}

/// 还没问过服务器，或者没问到。
class SessionUnknown extends SessionState {}

class SignedOut extends SessionState {}

class SignedIn extends SessionState {
  SignedIn(this.user);

  final SessionUser user;
}

class SessionUser {
  SessionUser({required this.displayName, required this.isSuperuser});

  final String displayName;
  final bool isSuperuser;
}

final apiClientProvider = Provider<ApiClient>(
  (ref) => ApiClient(
    baseUrl: apiBase,
    cookieJar: PersistCookieJar(storage: SecureCookieStorage()),
  ),
);

final sessionProvider = NotifierProvider<SessionController, SessionState>(
  SessionController.new,
);

class SessionController extends Notifier<SessionState> {
  late ApiClient _api;

  @override
  SessionState build() {
    _api = ref.watch(apiClientProvider)..onUnauthorized = expire;
    return SessionUnknown();
  }

  /// 打开 App 时问一次服务器还认不认。连不上时抛错，状态不变，可以再试。
  Future<void> restore() async => _apply(await _api.get('/api/auth/me/'));

  /// 打开时没连上，后来又有网了：先补问一次，再取别的。
  Future<void> ensureKnown() async {
    if (state is! SessionUnknown) return;
    await restore();
    unawaited(keepAlive());
  }

  Future<void> login(String username, String password) async {
    await _api.get('/api/auth/me/'); // 先拿 CSRF 令牌
    _apply(
      await _api.post(
        '/api/auth/login/',
        body: {'username': username, 'password': password},
      ),
    );
    await keepAlive();
  }

  /// 登记这台手机，会话从现在起再有 90 天。登录后、每次打开和回到前台时调。
  /// 登记不上不影响使用，下次打开再登。
  Future<void> keepAlive() async {
    if (state is! SignedIn) return;
    try {
      await _api.post('/api/v1/app/devices/', body: await deviceRegistration());
    } on ApiError {
      return;
    }
  }

  /// 没网时服务器那边作废不了，但这台手机照样退出，也不让人一直等。
  Future<void> logout() async {
    await _tellServer().timeout(_logoutPatience, onTimeout: () {});
    await _api.clearCookies();
    state = SignedOut();
  }

  Future<void> _tellServer() async {
    await _ignoringErrors(
      () async => _api.delete('/api/v1/app/devices/${await deviceId()}/'),
    );
    await _ignoringErrors(() => _api.post('/api/auth/logout/'));
  }

  /// 任何请求收到 401 时由 [ApiClient] 调。
  void expire() => state = SignedOut();

  Future<bool> hasSavedSession() => _api.hasSession();

  void _apply(Map<String, dynamic> answer) {
    final user = answer['user'];
    state = answer['authenticated'] == true && user is Map<String, dynamic>
        ? SignedIn(
            SessionUser(
              displayName: user['display_name'] as String? ?? '',
              isSuperuser: user['is_superuser'] == true,
            ),
          )
        : SignedOut();
  }

  Future<void> _ignoringErrors(Future<void> Function() action) async {
    try {
      await action();
    } on ApiError {
      return;
    }
  }
}
