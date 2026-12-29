import 'dart:async';
import 'dart:io';

import 'package:erp/core/session.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/me/change_password_page.dart';
import 'package:erp/features/me/me_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/phone.dart';

const save = 'POST /api/v1/app/password/';

void main() {
  Future<FakeAdapter> open(WidgetTester tester) async {
    final server = signedInServer();
    await tester.openApp(server);
    await tester.tap(find.text('我的'));
    await tester.settle();
    await tester.tap(find.text('改密码'));
    await tester.settle();
    return server;
  }

  Future<void> fill(
    WidgetTester tester,
    String current,
    String next,
    String again,
  ) async {
    for (final (index, text) in [current, next, again].indexed) {
      await tester.enterText(find.byType(EditableText).at(index), text);
    }
    await tester.pump();
  }

  bool canSave(WidgetTester tester) =>
      tester.widget<PrimaryButton>(find.byType(PrimaryButton)).onPressed !=
      null;

  /// 红字在哪一行里。
  Finder errorIn(String label, String text) => find.descendant(
    of: find.widgetWithText(SecretRow, label),
    matching: find.text(text),
  );

  testWidgets('looks like the drawing', (tester) async {
    await open(tester);
    await fill(tester, '123456', '12345678', '');
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.settleImages();
    await expectShot(tester, find.byType(ChangePasswordPage), 'page_password');
  });

  testWidgets(
    'save is disabled until all three are filled and the new ones match',
    (tester) async {
      await open(tester);
      expect(canSave(tester), isFalse);
      await fill(tester, 'old', 'new12345', '');
      expect(canSave(tester), isFalse);
      await fill(tester, 'old', 'new12345', 'new1234');
      expect(canSave(tester), isFalse);
      await fill(tester, '', 'new12345', 'new12345');
      expect(canSave(tester), isFalse);
      await fill(tester, 'old', 'new12345', 'new12345');
      expect(canSave(tester), isTrue);
    },
  );

  testWidgets('a wrong current password shows the server message under that '
      'field', (tester) async {
    final server = await open(tester);
    server.on(
      save,
      FakeReply(
        400,
        json: errorBody(
          '现在的密码不对',
          fields: {
            'current_password': ['现在的密码不对'],
          },
        ),
      ),
    );
    await fill(tester, 'bad', 'new12345', 'new12345');
    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(errorIn('现在的密码', '现在的密码不对'), findsOneWidget);
    expect(find.text('现在的密码不对'), findsOneWidget);
    expect(canSave(tester), isTrue);
  });

  testWidgets('every message about the new password is shown under it', (
    tester,
  ) async {
    final server = await open(tester);
    server.on(
      save,
      FakeReply(
        400,
        json: errorBody(
          '密码长度太短。',
          fields: {
            'new_password': ['密码长度太短。', '密码只包含数字。'],
          },
        ),
      ),
    );
    await fill(tester, 'old', '1', '1');
    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(errorIn('新密码', '密码长度太短。密码只包含数字。'), findsOneWidget);
  });

  testWidgets('typing again takes the message away', (tester) async {
    final server = await open(tester);
    server.on(
      save,
      FakeReply(
        400,
        json: errorBody(
          '现在的密码不对',
          fields: {
            'current_password': ['现在的密码不对'],
          },
        ),
      ),
    );
    await fill(tester, 'bad', 'new12345', 'new12345');
    await tester.tap(find.text('保存'));
    await tester.settle();
    await tester.enterText(find.byType(EditableText).first, 'better');
    await tester.pump();
    expect(find.text('现在的密码不对'), findsNothing);
  });

  testWidgets('no network reads 没连上 and keeps what was typed', (tester) async {
    final server = await open(tester);
    server
      ..on(save, const SocketException('断网'))
      ..on(save, const FakeReply(204));
    await fill(tester, 'old', 'new12345', 'new12345');
    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(find.text('没连上'), findsOneWidget);

    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(find.byType(MePage), findsOneWidget);
  });

  testWidgets('success pops back and the session is still signed in', (
    tester,
  ) async {
    final server = await open(tester);
    server.on(
      save,
      const FakeReply(204, cookies: ['sessionid=s-2; HttpOnly; Path=/']),
    );
    await fill(tester, ' old', 'new12345', 'new12345');
    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(server.last(save).body, {
      'current_password': ' old',
      'new_password': 'new12345',
    });
    expect(find.byType(ChangePasswordPage), findsNothing);
    expect(find.byType(MePage), findsOneWidget);
    expect(tester.container.read(sessionProvider), isA<SignedIn>());

    // 改密码以后服务器换了会话，后面的请求要带新的
    unawaited(tester.container.read(sessionProvider.notifier).keepAlive());
    await tester.settle();
    expect(server.last(devices).cookie, contains('sessionid=s-2'));
  });

  testWidgets('a session that ended goes to the login page from here too', (
    tester,
  ) async {
    final server = await open(tester);
    server.on(save, FakeReply(401, json: errorBody('没登录')));
    await fill(tester, 'old', 'new12345', 'new12345');
    await tester.tap(find.text('保存'));
    await tester.settle();
    expect(find.byType(LoginPage), findsOneWidget);
    expect(find.byType(ChangePasswordPage), findsNothing);
  });

  testWidgets('the save button stays above the keyboard', (tester) async {
    await open(tester);
    tester.view.viewInsets = const FakeViewPadding(bottom: 320 * 2);
    await tester.pump();
    expect(
      tester.getBottomLeft(find.byType(PrimaryButton)).dy,
      lessThanOrEqualTo(844 - 320),
    );
    expect(tester.takeException(), isNull);
  });
}
