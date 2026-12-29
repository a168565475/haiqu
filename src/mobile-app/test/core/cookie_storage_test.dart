import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/core/cookie_storage.dart';
import 'package:erp/core/session.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../support/fake_adapter.dart';

/// 有的手机密钥库会坏，安全存储读写都报错。这个文件里不用内存里的假存储，
/// 走真的插件接口，让它每次都抛错。
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    PackageInfo.setMockInitialValues(
      appName: '嗨趣',
      packageName: 'com.haiqu.erp',
      version: '1.0.0',
      buildNumber: '1',
      buildSignature: '',
    );
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
          (_) async => throw PlatformException(code: '密钥坏了'),
        );
  });

  test('with damaged secure storage a person can still sign in', () async {
    final server = FakeAdapter()
      ..on(me, signedOutReply)
      ..on(login, signedInReply)
      ..on(devices, deviceReply);
    final container = ProviderContainer.test(
      overrides: [
        apiClientProvider.overrideWithValue(
          ApiClient(
            baseUrl: 'http://127.0.0.1:8080',
            cookieJar: PersistCookieJar(storage: SecureCookieStorage()),
            adapter: server,
          ),
        ),
      ],
    );
    final session = container.read(sessionProvider.notifier);

    expect(await session.hasSavedSession(), isFalse);
    await session.restore();
    expect(container.read(sessionProvider), isA<SignedOut>());

    await session.login('13800138000', 'pw');
    expect(container.read(sessionProvider), isA<SignedIn>());
    expect(server.last(devices).headers['X-CSRFToken'], 'bbb');
  });
}
