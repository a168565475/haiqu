import 'dart:io';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/core/api_error.dart';
import 'package:erp/core/cookie_storage.dart';
import 'package:erp/core/device.dart';
import 'package:erp/core/session.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../support/fake_adapter.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late FakeAdapter server;
  late ProviderContainer container;

  ProviderContainer open() => ProviderContainer.test(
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

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    PackageInfo.setMockInitialValues(
      appName: '嗨趣',
      packageName: 'com.haiqu.erp',
      version: '1.0.0',
      buildNumber: '1',
      buildSignature: '',
    );
    server = FakeAdapter();
    container = open();
  });

  SessionController session() => container.read(sessionProvider.notifier);
  SessionState state() => container.read(sessionProvider);

  Future<void> signIn() async {
    server
      ..replace(me, signedOutReply)
      ..replace(login, signedInReply)
      ..replace(devices, deviceReply);
    await session().login('13800138000', 'pw');
  }

  test('restore with a live session is SignedIn', () async {
    server
      ..on(me, signedInReply)
      ..on(devices, deviceReply);
    await session().restore();
    expect((state() as SignedIn).user.displayName, '测试员工');
    expect((state() as SignedIn).user.isSuperuser, isFalse);
  });

  test('restore with authenticated:false (expired or disabled account) is '
      'SignedOut', () async {
    server.on(me, signedOutReply);
    await session().restore();
    expect(state(), isA<SignedOut>());
  });

  test('restore that cannot reach the server stays SessionUnknown and can be '
      'retried', () async {
    server
      ..on(me, const SocketException('断网'))
      ..on(me, signedInReply)
      ..on(devices, deviceReply);
    await expectLater(session().restore(), throwsA(isA<NetworkError>()));
    expect(state(), isA<SessionUnknown>());

    await session().restore();
    expect(state(), isA<SignedIn>());
  });

  test('a 401 on any call signs the session out', () async {
    await signIn();
    server.on('GET /api/v1/app/todo/', FakeReply(401, json: errorBody('没登录')));
    await expectLater(
      container.read(apiClientProvider).get('/api/v1/app/todo/'),
      throwsA(isA<UnauthorizedError>()),
    );
    expect(state(), isA<SignedOut>());
  });

  test('login registers the device and logout revokes it', () async {
    await signIn();
    expect(server.log, [me, login, devices]);
    final registered = server.last(devices).body! as Map<String, dynamic>;
    final id = registered['device_id'] as String;
    expect(registered['platform'], anyOf('ANDROID', 'IOS'));
    expect(registered['app_version'], '1.0.0');
    expect(state(), isA<SignedIn>());

    server.sent.clear();
    server
      ..on('DELETE /api/v1/app/devices/$id/', const FakeReply(204))
      ..on(logout, signedOutReply);
    await session().logout();
    expect(server.log, ['DELETE /api/v1/app/devices/$id/', logout]);
    expect(state(), isA<SignedOut>());
  });

  test('logout forgets the session on this phone', () async {
    await signIn();
    final id = await deviceId();
    server
      ..on('DELETE /api/v1/app/devices/$id/', const FakeReply(204))
      ..on(logout, signedOutReply);
    await session().logout();

    server.replace(me, signedOutReply);
    await session().restore();
    expect(server.last(me).cookie, isNot(contains('sessionid')));
  });

  test('logout without a network still signs out on this phone', () async {
    await signIn();
    final id = await deviceId();
    server
      ..on('DELETE /api/v1/app/devices/$id/', const SocketException('断网'))
      ..on(logout, const SocketException('断网'));
    await session().logout();
    expect(state(), isA<SignedOut>());
    expect(await session().hasSavedSession(), isFalse);
  });

  test('a failed device registration does not fail the login', () async {
    server
      ..on(me, signedOutReply)
      ..on(login, signedInReply)
      ..on(devices, const FakeReply(500, html: 'boom'));
    await session().login('13800138000', 'pw');
    expect(state(), isA<SignedIn>());
  });

  test('a wrong password leaves the session signed out', () async {
    server
      ..on(me, signedOutReply)
      ..on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
    await expectLater(
      session().login('13800138000', 'bad'),
      throwsA(isA<ValidationError>()),
    );
    expect(state(), isNot(isA<SignedIn>()));
  });

  test('the session survives closing and reopening the app', () async {
    await signIn();
    container.dispose();
    container = open();
    server.replace(me, signedInReply);

    expect(await session().hasSavedSession(), isTrue);
    await session().restore();
    expect(server.last(me).cookie, contains('sessionid=s-1'));
  });

  test(
    'coming back to the foreground registers again, only when signed in',
    () async {
      await session().keepAlive();
      expect(server.sent, isEmpty);

      await signIn();
      await session().keepAlive();
      expect(server.count(devices), 2);
    },
  );

  test('device id is generated once and reused', () async {
    final first = await deviceId();
    expect(
      first,
      matches(RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$')),
    );
    expect(await deviceId(), first);
  });

  test('two calls at the same time get the same device id', () async {
    final ids = await Future.wait([deviceId(), deviceId()]);
    expect(ids.toSet(), hasLength(1));
  });
}
