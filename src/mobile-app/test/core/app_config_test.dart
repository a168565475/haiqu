import 'dart:io';

import 'package:erp/core/app_config.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/update/update_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/app.dart';
import '../support/fake_adapter.dart';
import '../support/phone.dart';

void main() {
  test('compareVersions', () {
    expect(compareVersions('1.0.0', '1.2.0'), lessThan(0));
    expect(compareVersions('1.10.0', '1.9.9'), greaterThan(0));
    expect(compareVersions('1.2', '1.2.0'), 0);
  });

  test('a build suffix does not count', () {
    expect(compareVersions('1.2.0+7', '1.2.0'), 0);
  });

  test('only an older version must update', () {
    expect(mustUpdate('1.0.0', '1.2.0'), isTrue);
    expect(mustUpdate('1.2.0', '1.2.0'), isFalse);
    expect(mustUpdate('2.0.0', '1.2.0'), isFalse);
  });

  test('a malformed version never asks for an update', () {
    for (final broken in ['', 'latest', '1..0', '1.x', '-1.0']) {
      expect(mustUpdate('1.0.0', broken), isFalse, reason: broken);
    }
  });

  test('config before login has nobody in it', () {
    final config = AppConfig.fromJson(const {
      'min_version': '1.0.0',
      'latest_version': '1.1.0',
      'download_url': 'https://example.test/app',
    });
    expect(config.latestVersion, '1.1.0');
    expect(config.assistant, isFalse);
    expect(config.workbench, isEmpty);
    expect(config.displayName, '');
    expect(config.roleTitles, isEmpty);
  });

  test('config after login', () {
    final config = AppConfig.fromJson({
      'min_version': '1.0.0',
      'latest_version': '1.1.0',
      'download_url': '',
      ...person(
        name: '测试员工',
        roles: ['外协', '跟单'],
        assistant: true,
        workbench: [
          {
            'key': 'outsourcing',
            'title': '外发',
            'entries': [
              {'key': 'outsourcing.printing', 'title': '丝印'},
            ],
          },
        ],
      ),
    });
    expect(config.assistant, isTrue);
    expect(config.displayName, '测试员工');
    expect(config.roleTitles, ['外协', '跟单']);
    expect(config.workbench.single.title, '外发');
    expect(config.workbench.single.entries.single.key, 'outsourcing.printing');
  });

  testWidgets('below min_version the app stops at the update page', (
    tester,
  ) async {
    final server = FakeAdapter()
      ..on(
        config,
        configReply(
          min: '1.1.0',
          latest: '1.2.0',
          url: 'https://example.test/app',
        ),
      );
    final opened = <Uri>[];
    await tester.openApp(
      server,
      overrides: [
        openUrlProvider.overrideWithValue((uri) async => opened.add(uri)),
      ],
    );
    expect(find.byType(UpdatePage), findsOneWidget);
    expect(find.text('1.0.0'), findsOneWidget);
    expect(find.text('1.2.0'), findsOneWidget);
    expect(server.log, isNot(contains(me)));

    await tester.tap(find.text('下载新版'));
    expect(opened, [Uri.parse('https://example.test/app')]);

    await tester.settleImages();
    await expectShot(tester, find.byType(UpdatePage), 'page_update');
  });

  testWidgets('without a download address the button cannot be pressed', (
    tester,
  ) async {
    final opened = <Uri>[];
    await tester.openApp(
      FakeAdapter()..on(config, configReply(min: '9.0.0', latest: '9.0.0')),
      overrides: [
        openUrlProvider.overrideWithValue((uri) async => opened.add(uri)),
      ],
    );
    await tester.tap(find.text('下载新版'));
    expect(opened, isEmpty);
  });

  testWidgets('a malformed min_version does not block', (tester) async {
    await tester.openApp(
      FakeAdapter()
        ..on(config, configReply(min: '最新'))
        ..on(me, signedOutReply),
    );
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('a config that cannot be fetched does not block', (tester) async {
    await tester.openApp(
      FakeAdapter()
        ..on(config, const FakeReply(404, json: {'detail': '没开'}))
        ..on(me, signedOutReply),
    );
    expect(find.byType(LoginPage), findsOneWidget);
  });

  testWidgets('offline on a phone that never signed in shows the login page', (
    tester,
  ) async {
    await tester.openApp(
      FakeAdapter()
        ..on(config, const SocketException('断网'))
        ..on(me, const SocketException('断网')),
    );
    expect(find.byType(LoginPage), findsOneWidget);
  });
}
