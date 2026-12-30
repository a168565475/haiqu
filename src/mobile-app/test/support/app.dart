import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/app/app.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/core/session.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:package_info_plus/package_info_plus.dart';

import 'fake_adapter.dart';
import 'phone.dart';

const config = 'GET /api/v1/app/config/';
const todo = 'GET /api/v1/app/todo/';

/// `app/config/` 的回应；不给 [person] 就是没登录时的样子。
FakeReply configReply({
  String min = '1.0.0',
  String latest = '1.0.0',
  String url = '',
  Map<String, Object?>? person,
}) => FakeReply(
  200,
  json: {
    'data': {
      'min_version': min,
      'latest_version': latest,
      'download_url': url,
      ...?person,
    },
  },
);

/// 登录后 `app/config/` 多出来的几项。
Map<String, Object?> person({
  String name = '测试员工',
  List<String> roles = const ['外协'],
  bool assistant = false,
  List<Map<String, Object?>> workbench = const [],
}) => {
  'assistant': assistant,
  'workbench': workbench,
  'profile': {'display_name': name, 'role_titles': roles},
};

/// 登录成功，或者 `me` 认得的会话。
FakeReply signedInAs(int id, String name, {required String session}) =>
    FakeReply(
      200,
      json: {
        'authenticated': true,
        'user': {'id': id, 'display_name': name, 'is_superuser': false},
      },
      cookies: [
        'csrftoken=csrf-$session; Path=/; SameSite=Lax',
        'sessionid=$session; HttpOnly; Path=/; SameSite=Lax',
      ],
    );

/// 企业微信建的、还没分岗位的账号，`/api/v1/` 一律这样回。
final waitingForRoleReply = FakeReply(
  403,
  json: errorBody('等待管理员分配访问权限', code: 'WECOM_ROLE_REQUIRED'),
);

const emptyTodoReply = FakeReply(
  200,
  json: {
    'data': {
      'board': <Object>[],
      'sections': <Object>[],
      'badges': <String, Object>{},
    },
  },
);

/// 一台已经登录、什么要办的事都没有的手机。
FakeAdapter signedInServer({Map<String, Object?>? who}) => FakeAdapter()
  ..on(config, configReply(person: who ?? person()))
  ..on(me, signedInReply)
  ..on(devices, deviceReply)
  ..on(todo, emptyTodoReply);

/// 没登录的手机。
FakeAdapter signedOutServer() => FakeAdapter()
  ..on(config, configReply())
  ..on(me, signedOutReply);

const _screenKey = ValueKey('screen');

/// 整个屏幕，连弹出来的一起截图时用。
final screen = find.byKey(_screenKey);

/// 这一次测试里手机上存着的 cookie。
CookieJar _phoneCookies = CookieJar();

extension AppTester on WidgetTester {
  /// 从头打开 App，接口都由 [server] 假扮，[stored] 是手机上已经存着的。
  Future<void> openApp(
    FakeAdapter server, {
    String version = '1.0.0',
    List<Override> overrides = const [],
    Map<String, String> stored = const {},
  }) async {
    usePhone();
    // 一个测试里打开好几次时，上一次的整个丢掉。
    await pumpWidget(const SizedBox());
    _phoneCookies = CookieJar();
    FlutterSecureStorage.setMockInitialValues({...stored});
    addTearDown(() => expect(server.unexpected, isEmpty));
    PackageInfo.setMockInitialValues(
      appName: '嗨趣',
      packageName: 'com.haiqu.erp',
      version: version,
      buildNumber: '1',
      buildSignature: '',
    );
    await _start(server, overrides);
  }

  /// 杀掉 App 再打开：手机上存的会话还在。
  Future<void> reopenApp(
    FakeAdapter server, {
    List<Override> overrides = const [],
  }) async {
    await pumpWidget(const SizedBox());
    await _start(server, overrides);
  }

  Future<void> _start(FakeAdapter server, List<Override> overrides) async {
    await pumpWidget(
      ProviderScope(
        overrides: [
          themeProvider.overrideWithValue(testTheme()),
          apiClientProvider.overrideWithValue(
            ApiClient(
              baseUrl: 'http://127.0.0.1:8080',
              cookieJar: _phoneCookies,
              adapter: server,
            ),
          ),
          ...overrides,
        ],
        child: const RepaintBoundary(key: _screenKey, child: ErpApp()),
      ),
    );
    await settle();
  }

  /// 在登录页填好并点登录。
  Future<void> signIn() async {
    await enterText(find.byType(EditableText).first, '13800138000');
    await enterText(find.byType(EditableText).last, 'abc12345');
    await pump();
    await tap(find.text('登录'));
    await settle();
  }

  /// 等接口回来、页面换好。
  Future<void> settle() async {
    for (var i = 0; i < 10; i++) {
      await pump(const Duration(milliseconds: 50));
    }
  }

  /// 切到后台，再切回来。
  Future<void> background() async {
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      binding.handleAppLifecycleStateChanged(state);
    }
    await pump();
  }

  Future<void> foreground() async {
    for (final state in [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      binding.handleAppLifecycleStateChanged(state);
    }
    await settle();
  }

  ProviderContainer get container =>
      ProviderScope.containerOf(element(find.byType(ErpApp)));
}
