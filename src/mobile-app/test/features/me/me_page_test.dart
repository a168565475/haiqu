import 'dart:async';
import 'dart:io';

import 'package:erp/app/shell.dart';
import 'package:erp/core/device.dart';
import 'package:erp/core/session.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/me/change_password_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/features.dart';
import '../../support/phone.dart';

void main() {
  Future<FakeAdapter> open(
    WidgetTester tester, {
    String name = '测试员工',
    List<String> roles = const ['外协'],
    bool assistant = false,
  }) async {
    final server = signedInServer(
      who: person(name: name, roles: roles, assistant: assistant),
    );
    await tester.openApp(
      server,
      overrides: [
        withModules([fakeAssistant]),
      ],
    );
    await tester.tap(find.text('我的'));
    await tester.settle();
    return server;
  }

  testWidgets('looks like the drawing', (tester) async {
    await open(tester, name: '张伟', assistant: true);
    await tester.settleImages();
    await expectShot(tester, find.byType(Shell), 'page_me');
  });

  testWidgets('several roles are joined', (tester) async {
    await open(tester, roles: ['外协', '跟单']);
    expect(find.text('测试员工'), findsOneWidget);
    expect(find.text('外协、跟单'), findsOneWidget);
    expect(find.text('1.0.0'), findsOneWidget);
  });

  testWidgets('logout revokes the device and returns to the login page', (
    tester,
  ) async {
    final server = await open(tester);
    final revoke = 'DELETE /api/v1/app/devices/${await deviceId()}/';
    server
      ..on(revoke, const FakeReply(204))
      ..on(logout, signedOutReply);
    server.sent.clear();
    await tester.tap(find.text('退出登录'));
    await tester.settle();
    expect(server.log, [revoke, logout]);
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('logout does not hang on a dead connection', (tester) async {
    final server = await open(tester);
    server.on(
      'DELETE /api/v1/app/devices/${await deviceId()}/',
      Completer<FakeReply>().future,
    );
    await tester.tap(find.text('退出登录'));
    await tester.pump(const Duration(seconds: 6));
    await tester.settle();
    expect(find.byType(LoginPage), findsOneWidget);
    expect(
      await tester.container.read(sessionProvider.notifier).hasSavedSession(),
      isFalse,
    );
  });

  testWidgets('the next person does not see the last one', (tester) async {
    final server = await open(tester, name: '前一个人');
    server
      ..on(
        'DELETE /api/v1/app/devices/${await deviceId()}/',
        const FakeReply(204),
      )
      ..on(logout, signedOutReply)
      ..on(login, signedInReply)
      ..replace(me, signedOutReply)
      ..replace(config, configReply(person: person(name: '后一个人')));
    await tester.tap(find.text('退出登录'));
    await tester.settle();
    await tester.signIn();
    await tester.tap(find.text('我的'));
    await tester.settle();
    expect(find.text('后一个人'), findsOneWidget);
    expect(find.text('前一个人'), findsNothing);
  });

  testWidgets('offline before anything was fetched it reads 没连上', (
    tester,
  ) async {
    final server = signedInServer();
    await tester.openApp(server);
    for (final request in [config, me, todo, devices]) {
      server.replace(request, const SocketException('断网'));
    }
    await tester.reopenApp(server);
    await tester.tap(find.text('我的').last);
    await tester.settle();
    expect(find.text('没连上'), findsOneWidget);

    server
      ..replace(config, configReply(person: person()))
      ..replace(me, signedInReply);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('测试员工'), findsOneWidget);
  });

  testWidgets('改密码 opens its page', (tester) async {
    await open(tester);
    await tester.tap(find.text('改密码'));
    await tester.settle();
    expect(find.byType(ChangePasswordPage), findsOneWidget);
  });
}
