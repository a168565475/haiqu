import 'dart:async';
import 'dart:io';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/features/assistant/assistant_api.dart';
import 'package:erp/features/assistant/models.dart';
import 'package:erp/features/assistant/turn_poller.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/assistant.dart';
import '../../support/fake_adapter.dart';
import '../../support/outsourcing.dart';

const offline = SocketException('断网');

/// 节奏用测试里的假时钟量，所以都写成 testWidgets。
void main() {
  final running = dataReply(turnJson(status: 'RUNNING', answer: '一半'));
  final done = dataReply(turnJson(answer: '全了'));

  late FakeAdapter server;
  late List<Turn> seen;
  late int lost;

  TurnPoller start(WidgetTester tester, Object reply) {
    server = FakeAdapter()..on(pollTurn, reply);
    seen = [];
    lost = 0;
    final poller = TurnPoller(
      AssistantApi(
        ApiClient(
          baseUrl: 'http://127.0.0.1:8080',
          cookieJar: CookieJar(),
          adapter: server,
        ),
      ),
      't-1',
      now: tester.binding.clock.now,
      onTurn: seen.add,
      onLost: () => lost++,
    )..start();
    addTearDown(poller.stop);
    return poller;
  }

  Future<void> wait(WidgetTester tester, int milliseconds) async {
    for (var passed = 0; passed < milliseconds; passed += 50) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  int asked() => server.count(pollTurn);

  testWidgets('every 0.7 seconds, every 1.5 after half a minute', (
    tester,
  ) async {
    start(tester, running);
    await wait(tester, 7000);
    expect(asked(), inInclusiveRange(9, 10));
    await wait(tester, 23000);
    final before = asked();
    await wait(tester, 15000);
    expect(asked() - before, inInclusiveRange(9, 11));
    expect(seen.last.answer, '一半');
  });

  testWidgets('the next one goes only after the last came back', (
    tester,
  ) async {
    final answer = Completer<Object>();
    start(tester, answer.future);
    await wait(tester, 5000);
    expect(asked(), 1);
    answer.complete(running);
    server.replace(pollTurn, running);
    await wait(tester, 1000);
    expect(asked(), 2);
  });

  testWidgets('it ends when the answer is whole', (tester) async {
    start(tester, running);
    await wait(tester, 1000);
    server.replace(pollTurn, done);
    await wait(tester, 1000);
    final after = asked();
    expect((seen.last.answer, seen.last.active), ('全了', false));
    await wait(tester, 5000);
    expect((asked(), lost), (after, 0));
  });

  testWidgets('five failures in a row and it gives up', (tester) async {
    start(tester, offline);
    await wait(tester, 10000);
    expect((asked(), lost), (5, 1));
  });

  testWidgets('one answer in between and it counts again', (tester) async {
    start(tester, offline);
    await wait(tester, 2900);
    expect(asked(), 4);
    server.replace(pollTurn, running);
    await wait(tester, 700);
    server.replace(pollTurn, offline);
    await wait(tester, 2800);
    expect(lost, 0);
    await wait(tester, 1000);
    expect(lost, 1);
  });

  testWidgets('in the background it is quiet, back it asks at once', (
    tester,
  ) async {
    final poller = start(tester, running);
    await wait(tester, 1000);
    final before = asked();
    poller.pause();
    await wait(tester, 60000);
    expect(asked(), before);
    server.replace(pollTurn, done);
    poller.resume();
    await wait(tester, 50);
    expect(asked(), before + 1);
    expect(seen.last.answer, '全了');
  });

  testWidgets('an answer on its way when it went to the background counts', (
    tester,
  ) async {
    final answer = Completer<Object>();
    final poller = start(tester, answer.future);
    await wait(tester, 800);
    poller.pause();
    answer.complete(done);
    await wait(tester, 100);
    expect(seen.last.answer, '全了');
    poller.resume();
    await wait(tester, 5000);
    expect(asked(), 1);
  });

  testWidgets('after stopping nothing more is told', (tester) async {
    final answer = Completer<Object>();
    final poller = start(tester, answer.future);
    await wait(tester, 800);
    poller.stop();
    answer.complete(done);
    await wait(tester, 3000);
    expect(seen, isEmpty);
    expect((asked(), lost), (1, 0));
  });
}
