import 'dart:async';
import 'dart:io';

import 'package:erp/app/feature_registry.dart';
import 'package:erp/app/router.dart';
import 'package:erp/app/routes.dart';
import 'package:erp/core/session.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:erp/features/update/update_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/app.dart';
import '../support/fake_adapter.dart';
import '../support/features.dart';

List<String> tabs(WidgetTester tester) => [
  for (final item in tester.widget<AppTabBar>(find.byType(AppTabBar)).items)
    item.label,
];

Finder tab(String label) =>
    find.descendant(of: find.byType(AppTabBar), matching: find.text(label));

Future<void> background(WidgetTester tester) async {
  for (final state in [
    AppLifecycleState.inactive,
    AppLifecycleState.hidden,
    AppLifecycleState.paused,
  ]) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
  await tester.pump();
}

Future<void> foreground(WidgetTester tester) async {
  for (final state in [
    AppLifecycleState.hidden,
    AppLifecycleState.inactive,
    AppLifecycleState.resumed,
  ]) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
  await tester.settle();
}

void main() {
  testWidgets('with assistant false there are three tabs', (tester) async {
    await tester.openApp(
      signedInServer(who: person(assistant: false)),
      overrides: [
        withModules([fakeAssistant]),
      ],
    );
    expect(tabs(tester), ['待办', '工作台', '我的']);
  });

  testWidgets('with assistant true its tab sits before 我的', (tester) async {
    await tester.openApp(
      signedInServer(who: person(assistant: true)),
      overrides: [
        withModules([fakeAssistant]),
      ],
    );
    expect(tabs(tester), ['待办', '工作台', '助手', '我的']);
    await tester.tap(tab('助手'));
    await tester.settle();
    expect(find.text('助手页'), findsOneWidget);
  });

  testWidgets('assistant true without the module still has three tabs', (
    tester,
  ) async {
    await tester.openApp(signedInServer(who: person(assistant: true)));
    expect(tabs(tester), ['待办', '工作台', '我的']);
  });

  testWidgets('a saved session opens on 待办 without the login page', (
    tester,
  ) async {
    await tester.openApp(signedInServer());
    expect(find.byType(TodoPage), findsOneWidget);
    expect(find.byType(LoginPage), findsNothing);
  });

  testWidgets('the last tab is 我的 also when the assistant tab is hidden', (
    tester,
  ) async {
    await tester.openApp(
      signedInServer(who: person(assistant: false)),
      overrides: [
        withModules([fakeAssistant]),
      ],
    );
    await tester.tap(tab('我的'));
    await tester.settle();
    expect(tester.widget<AppTabBar>(find.byType(AppTabBar)).selected, 2);
    expect(find.text('助手页'), findsNothing);
  });

  testWidgets('coming back to the foreground reloads', (tester) async {
    final server = signedInServer();
    await tester.openApp(server);
    expect(server.count(todo), 1);
    expect(server.count(devices), 1);

    await background(tester);
    await foreground(tester);
    expect(server.count(todo), 2);
    expect(server.count(devices), 2);
  });

  testWidgets('a session that ended meanwhile goes to the login page', (
    tester,
  ) async {
    final server = signedInServer();
    await tester.openApp(server);
    await background(tester);
    server
      ..replace(todo, FakeReply(401, json: errorBody('没登录')))
      ..replace(devices, FakeReply(401, json: errorBody('没登录')))
      ..replace(config, configReply());
    await foreground(tester);
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('a version that became too old is stopped on return', (
    tester,
  ) async {
    final server = signedInServer();
    await tester.openApp(server);
    await background(tester);
    server.replace(config, configReply(min: '2.0.0', person: person()));
    await foreground(tester);
    expect(find.byType(UpdatePage), findsOneWidget);
  });

  for (final name in ['工作台', '我的']) {
    testWidgets('retry on $name after the session ended goes to login', (
      tester,
    ) async {
      final server = signedInServer();
      await tester.openApp(server);
      for (final request in [config, me, todo, devices]) {
        server.replace(request, const SocketException('断网'));
      }
      await tester.reopenApp(server);
      await tester.tap(tab(name));
      await tester.settle();

      server
        ..replace(config, configReply())
        ..replace(me, signedOutReply)
        ..replace(todo, FakeReply(401, json: errorBody('没登录')));
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(find.byType(LoginPage), findsOneWidget);
    });
  }

  group('onShellReady', () {
    FeatureModule module(String id, void Function() ready) =>
        FeatureModule(id: id, onShellReady: (_, _) async => ready());

    testWidgets('every module is told once, also when one of them fails', (
      tester,
    ) async {
      final told = <String>[];
      final server = signedInServer();
      await tester.openApp(
        server,
        overrides: [
          withModules([
            module('broken', () {
              told.add('broken');
              throw StateError('坏了');
            }),
            module('fine', () => told.add('fine')),
          ]),
        ],
      );
      expect(tester.takeException(), isStateError);
      expect(told, ['broken', 'fine']);
      expect(find.byType(TodoPage), findsOneWidget);
      await background(tester);
      await foreground(tester);
      expect(told, ['broken', 'fine']);
    });

    testWidgets('not before somebody is signed in', (tester) async {
      var told = 0;
      final server = signedOutServer()
        ..on(login, signedInReply)
        ..on(devices, deviceReply)
        ..on(todo, emptyTodoReply);
      await tester.openApp(
        server,
        overrides: [
          withModules([module('m', () => told++)]),
        ],
      );
      expect(told, 0);
      server.replace(config, configReply(person: person()));
      await tester.signIn();
      expect(told, 1);
    });
  });

  testWidgets('open pages stay when the session is confirmed underneath', (
    tester,
  ) async {
    final server = signedInServer();
    await tester.openApp(
      server,
      overrides: [
        withModules([
          fakeModule(entries: ['a'], kinds: ['known']),
        ]),
      ],
    );
    final router = tester.container.read(routerProvider);
    Future<void> confirm() async {
      unawaited(tester.container.read(sessionProvider.notifier).restore());
      await tester.settle();
      expect(tester.takeException(), isNull);
    }

    unawaited(router.push('${Routes.entry}/a'));
    await tester.settle();
    await confirm();
    expect(find.text('入口 a'), findsOneWidget);

    // 模块自己打开的一页，再从它打开一个去向。
    tester
        .element(find.text('入口 a'))
        .openPage(const FakeFeaturePage('自己的一页'))
        .ignore();
    await tester.settle();
    await confirm();
    expect(find.text('自己的一页'), findsOneWidget);
    tester.element(find.text('自己的一页')).openTarget({
      'kind': 'known',
      'id': '7',
    }).ignore();
    await tester.settle();
    await confirm();
    expect(find.text('去向 known 7'), findsOneWidget);

    for (final under in ['自己的一页', '入口 a']) {
      await tester.binding.handlePopRoute();
      await tester.settle();
      expect(find.text(under), findsOneWidget);
    }
  });

  testWidgets('signing out closes the pages a module opened', (tester) async {
    await tester.openApp(
      signedInServer(),
      overrides: [
        withModules([
          fakeModule(entries: ['a']),
        ]),
      ],
    );
    unawaited(tester.container.read(routerProvider).push('${Routes.entry}/a'));
    await tester.settle();
    tester
        .element(find.text('入口 a'))
        .openPage(const FakeFeaturePage('自己的一页'))
        .ignore();
    await tester.settle();
    tester.container.read(sessionProvider.notifier).expire();
    await tester.settle();
    expect(find.byType(LoginPage), findsOneWidget);
    expect(find.text('自己的一页'), findsNothing);
  });

  testWidgets('a person without a role yet sees empty pages, not 没连上', (
    tester,
  ) async {
    await tester.openApp(
      FakeAdapter()
        ..on(config, waitingForRoleReply)
        ..on(me, signedInReply)
        ..on(devices, waitingForRoleReply)
        ..on(todo, waitingForRoleReply),
    );
    expect(find.text('没有要办的事'), findsOneWidget);
    await tester.tap(tab('工作台'));
    await tester.settle();
    expect(find.text('还没有能用的功能'), findsOneWidget);
    await tester.tap(tab('我的'));
    await tester.settle();
    expect(find.text('测试员工'), findsOneWidget);
    expect(find.text('没连上'), findsNothing);
  });

  testWidgets('a 403 asks the server again who this is', (tester) async {
    final server = signedInServer();
    await tester.openApp(server);
    server
      ..replace(todo, FakeReply(403, json: errorBody('没有权限')))
      ..replace(me, signedOutReply);
    await background(tester);
    await foreground(tester);
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('a dead connection at start takes one timeout, not two', (
    tester,
  ) async {
    final server = signedOutServer()
      ..replace(
        config,
        Future<Object>.delayed(
          const Duration(seconds: 15),
          () => const SocketException('超时'),
        ),
      );
    await tester.openApp(server);
    await tester.pump(const Duration(seconds: 15));
    await tester.settle();
    expect(find.byType(LoginPage), findsOneWidget);
    expect(server.count(me), 0);
  });

  testWidgets('an answer that makes no sense does not freeze the start', (
    tester,
  ) async {
    await tester.openApp(
      FakeAdapter()
        ..on(config, configReply())
        ..on(
          me,
          const FakeReply(
            200,
            json: {
              'authenticated': true,
              'user': {'display_name': 5},
            },
          ),
        ),
    );
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('offline with a saved session: 没连上, and retry brings it back', (
    tester,
  ) async {
    final server = signedInServer();
    // 先登录过一次，会话存在手机上
    await tester.openApp(server);
    server
      ..replace(config, const SocketException('断网'))
      ..replace(me, const SocketException('断网'))
      ..replace(todo, const SocketException('断网'))
      ..replace(devices, const SocketException('断网'));
    await tester.reopenApp(server);
    expect(find.byType(LoginPage), findsNothing);
    expect(find.text('没连上'), findsOneWidget);

    server
      ..replace(config, configReply(person: person()))
      ..replace(me, signedInReply)
      ..replace(todo, emptyTodoReply)
      ..replace(devices, deviceReply);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('没有要办的事'), findsOneWidget);
    expect(server.count(config), greaterThan(1));
  });
}
