import 'dart:async';

import 'package:erp/core/device.dart';
import 'package:erp/core/session.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/app.dart';
import '../support/fake_adapter.dart';

/// 网络很慢时，前一次登录发的请求会在换人以后才回来。都不许影响后一次登录。
void main() {
  late FakeAdapter server;
  late String revoke;

  /// 甲已经登录；之后乙登录会成功。
  Future<void> openAsFirst(WidgetTester tester) async {
    server = FakeAdapter()
      ..on(config, configReply(person: person(name: '甲')))
      ..on(me, signedInAs(1, '甲', session: 'first'))
      ..on(devices, deviceReply)
      ..on(todo, emptyTodoReply)
      ..on(logout, signedOutReply)
      ..on(login, signedInAs(2, '乙', session: 'second'));
    await tester.openApp(server);
    revoke = 'DELETE /api/v1/app/devices/${await deviceId()}/';
    server.on(revoke, const FakeReply(204));
  }

  Future<void> signOut(WidgetTester tester) async {
    await tester.tap(find.text('我的').last);
    await tester.settle();
    await tester.tap(find.text('退出登录'));
    await tester.pump(const Duration(seconds: 6));
    await tester.settle();
    expect(find.byType(LoginPage), findsOneWidget);
  }

  Future<void> signInAsSecond(WidgetTester tester) async {
    server
      ..replace(me, signedOutReply)
      ..replace(config, configReply(person: person(name: '乙')));
    await tester.signIn();
    expect(find.byType(TodoPage), findsOneWidget);
  }

  Future<void> resume(WidgetTester tester) async {
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await tester.settle();
  }

  testWidgets('a slow logout of one person does not sign out the next', (
    tester,
  ) async {
    await openAsFirst(tester);
    final slow = Completer<Object>();
    server.replace(revoke, slow.future);
    await signOut(tester);
    await signInAsSecond(tester);

    slow.complete(const FakeReply(204));
    await tester.settle();
    expect(server.count(logout), 0);
    expect(tester.container.read(sessionProvider), isA<SignedIn>());
  });

  testWidgets('a late answer cannot bring back a session that was left', (
    tester,
  ) async {
    await openAsFirst(tester);
    final slow = Completer<Object>();
    server.replace(devices, slow.future);
    await resume(tester);
    await signOut(tester);

    slow.complete(
      const FakeReply(
        200,
        json: {'data': <String, Object>{}},
        cookies: ['sessionid=first; HttpOnly; Path=/'],
      ),
    );
    await tester.settle();
    expect(
      await tester.container.read(sessionProvider.notifier).hasSavedSession(),
      isFalse,
    );
  });

  testWidgets('a late config of one person is not shown to the next', (
    tester,
  ) async {
    await openAsFirst(tester);
    final slow = Completer<Object>();
    server.replace(config, slow.future);
    await resume(tester);
    await signOut(tester);
    slow.complete(configReply(person: person(name: '甲')));
    await tester.settle();

    await signInAsSecond(tester);
    await tester.tap(find.text('我的').last);
    await tester.settle();
    expect(find.text('乙'), findsOneWidget);
    expect(find.text('甲'), findsNothing);
  });

  testWidgets('a late 401 of the old session does not end the new one', (
    tester,
  ) async {
    await openAsFirst(tester);
    final slow = Completer<Object>();
    server
      ..replace(todo, FakeReply(401, json: errorBody('没登录')))
      ..replace(devices, slow.future);
    await resume(tester);
    expect(find.byType(LoginPage), findsOneWidget);

    server
      ..replace(todo, emptyTodoReply)
      ..replace(devices, deviceReply);
    await signInAsSecond(tester);
    slow.complete(FakeReply(401, json: errorBody('没登录')));
    await tester.settle();
    expect(find.byType(LoginPage), findsNothing);
    expect(tester.container.read(sessionProvider), isA<SignedIn>());
  });
}
