import 'dart:io';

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
