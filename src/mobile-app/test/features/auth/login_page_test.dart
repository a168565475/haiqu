import 'dart:io';

import 'package:erp/core/session.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/phone.dart';

final phone = find.byType(EditableText).first;
final password = find.byType(EditableText).last;

String typed(WidgetTester tester, Finder field) =>
    tester.widget<EditableText>(field).controller.text;

bool passwordIsRed(WidgetTester tester) =>
    tester.widget<AppField>(find.byType(AppField).last).bad;

void main() {
  Future<FakeAdapter> openLogin(WidgetTester tester) async {
    final server = signedOutServer();
    await tester.openApp(server);
    expect(find.byType(LoginPage), findsOneWidget);
    return server;
  }

  Future<void> fillAndSend(WidgetTester tester) async {
    await tester.enterText(phone, '13800138000');
    await tester.enterText(password, 'abc12345');
    await tester.pump();
    await tester.tap(find.text('登录'));
    await tester.settle();
  }

  testWidgets('looks like the drawing', (tester) async {
    await openLogin(tester);
    await tester.enterText(phone, '13800138000');
    await tester.pump();
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.settleImages();
    await expectShot(tester, find.byType(LoginPage), 'page_login');
  });

  testWidgets(
    'a wrong password shows the red line and keeps the phone number',
    (tester) async {
      final server = await openLogin(tester);
      server.on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
      await fillAndSend(tester);

      expect(find.text('账号或密码不对'), findsOneWidget);
      expect(passwordIsRed(tester), isTrue);
      expect(typed(tester, phone), '138 0013 8000');

      FocusManager.instance.primaryFocus?.unfocus();
      await tester.settleImages();
      await expectShot(tester, find.byType(LoginPage), 'page_login_wrong');
    },
  );

  testWidgets('typing again takes the red line away', (tester) async {
    final server = await openLogin(tester);
    server.on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
    await fillAndSend(tester);
    await tester.enterText(password, 'abc1234');
    await tester.pump();
    expect(find.text('账号或密码不对'), findsNothing);
    expect(passwordIsRed(tester), isFalse);
  });

  testWidgets('no network shows 没连上 and the form can be sent again', (
    tester,
  ) async {
    final server = await openLogin(tester);
    server
      ..on(login, const SocketException('断网'))
      ..on(login, signedInReply)
      ..on(devices, deviceReply)
      ..on(todo, emptyTodoReply);
    await fillAndSend(tester);
    expect(find.text('没连上'), findsOneWidget);
    expect(passwordIsRed(tester), isFalse);

    await tester.tap(find.text('登录'));
    await tester.settle();
    expect(find.byType(LoginPage), findsNothing);
    expect(tester.container.read(sessionProvider), isA<SignedIn>());
  });

  testWidgets('a server error also reads 没连上', (tester) async {
    final server = await openLogin(tester);
    server.on(login, const FakeReply(502, html: 'Bad Gateway'));
    await fillAndSend(tester);
    expect(find.text('没连上'), findsOneWidget);
  });

  testWidgets('the phone number is sent without spaces', (tester) async {
    final server = await openLogin(tester);
    server.on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
    await fillAndSend(tester);
    expect(server.last(login).body, {
      'username': '13800138000',
      'password': 'abc12345',
    });
  });

  testWidgets('the button works only when both are filled', (tester) async {
    final server = await openLogin(tester);
    PrimaryButton button() => tester.widget(find.byType(PrimaryButton));
    expect(button().onPressed, isNull);

    await tester.enterText(phone, '13800138000');
    await tester.pump();
    expect(button().onPressed, isNull);

    await tester.enterText(password, 'x');
    await tester.pump();
    expect(button().onPressed, isNotNull);
    expect(server.count(login), 0);
  });

  testWidgets('a second tap while sending does not send twice', (tester) async {
    final server = await openLogin(tester);
    server.on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
    await tester.enterText(phone, '13800138000');
    await tester.enterText(password, 'abc12345');
    await tester.pump();
    await tester.tap(find.text('登录'));
    await tester.tap(find.text('登录'));
    await tester.settle();
    expect(server.count(login), 1);
  });

  testWidgets('the password is never grouped or trimmed', (tester) async {
    final server = await openLogin(tester);
    server.on(login, const FakeReply(400, json: {'detail': '用户名或密码错误'}));
    await tester.enterText(phone, '13800138000');
    await tester.enterText(password, ' 1380013 ');
    await tester.pump();
    await tester.tap(find.text('登录'));
    await tester.settle();
    expect((server.last(login).body! as Map)['password'], ' 1380013 ');
  });

  testWidgets('deleting in the middle of a number keeps the cursor there', (
    tester,
  ) async {
    await openLogin(tester);
    await tester.showKeyboard(phone);
    tester.testTextInput.updateEditingValue(
      const TextEditingValue(
        text: '138 013 8000',
        selection: TextSelection.collapsed(offset: 4),
      ),
    );
    await tester.pump();
    final value = tester.widget<EditableText>(phone).controller.value;
    expect(value.text, '138 0138 000');
    // 停在 8 的后面：再按一次删除，删的是 8，不是空格
    expect(value.selection.baseOffset, 3);
  });

  testWidgets(
    'the phone field opens an ordinary keyboard that changes nothing',
    (tester) async {
      await openLogin(tester);
      await tester.showKeyboard(phone);
      final asked = tester.testTextInput.setClientArgs!;
      expect((asked['inputType'] as Map)['name'], 'TextInputType.text');
      expect(asked['textCapitalization'], 'TextCapitalization.none');
      expect(asked['autocorrect'], isFalse);
      // 关掉联想，安卓会弹安全键盘，中文名字打不进去
      expect(asked['enableSuggestions'], isTrue);
    },
  );

  testWidgets('a login name in Chinese is left as it is', (tester) async {
    await openLogin(tester);
    await tester.enterText(phone, '张三');
    expect(typed(tester, phone), '张三');
  });

  testWidgets('a login name with letters is left as it is', (tester) async {
    await openLogin(tester);
    await tester.enterText(phone, 'test01');
    expect(typed(tester, phone), 'test01');
  });
}
