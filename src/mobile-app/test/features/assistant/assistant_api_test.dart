import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/features/assistant/assistant_api.dart';
import 'package:erp/features/assistant/models.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/assistant.dart';
import '../../support/fake_adapter.dart';
import '../../support/outsourcing.dart';

void main() {
  late FakeAdapter server;
  late AssistantApi api;

  setUp(() {
    server = FakeAdapter();
    api = AssistantApi(
      ApiClient(
        baseUrl: 'http://127.0.0.1:8080',
        cookieJar: CookieJar(),
        adapter: server,
      ),
    );
  });

  test('whether it can be used, and why not', () async {
    server
      ..on(assistantStatus, statusReply())
      ..on(assistantStatus, statusReply(enabled: false, reason: '现在关着'))
      ..on(assistantStatus, statusReply(canUse: false));
    final open = await api.status();
    expect((open.usable, open.reason), (true, ''));
    final closed = await api.status();
    expect((closed.usable, closed.reason), (false, '现在关着'));
    expect((await api.status()).usable, isFalse);
  });

  test('one question with everything the phone draws', () async {
    server.on(
      pollTurn,
      dataReply(
        turnJson(
          status: 'RUNNING',
          answer: '工价有 3 份',
          links: {'SC-2612-0147': '/production-tasks/x'},
          actions: [
            goTo('工价审批', '/workshop/wage-schemes', now: true),
            {
              ...goTo('待办', ''),
              'todos': [
                {
                  'label': '待审批的工价方案',
                  'count': 3,
                  'path': '/workshop/wage-schemes?status=TO_APPROVE',
                  'rows': [
                    {'number': 'SC-1', 'title': '甲', 'note': '', 'path': '/x'},
                  ],
                  'hint': '',
                },
              ],
            },
          ],
          followups: [
            followup('late', '催永兴丝印'),
            followup('next', '看下一个', used: true),
          ],
          warnings: ['数是早上的'],
        ),
      ),
    );
    final turn = await api.poll('t-1');
    expect(server.last(pollTurn).query, {'turn': 't-1'});
    expect((turn.id, turn.conversationId), ('t-1', 'c-1'));
    expect((turn.question, turn.answer), ('0147 现在到哪了', '工价有 3 份'));
    expect((turn.active, turn.error), (true, ''));
    expect(turn.links, {'SC-2612-0147': '/production-tasks/x'});
    expect(
      [for (final action in turn.actions) (action.title, action.path)],
      [('工价审批', '/workshop/wage-schemes')],
    );
    expect(
      [for (final todo in turn.todos) (todo.label, todo.count, todo.path)],
      [('待审批的工价方案', 3, '/workshop/wage-schemes?status=TO_APPROVE')],
    );
    expect(
      [for (final one in turn.followups) (one.key, one.title, one.used)],
      [('late', '催永兴丝印', false), ('next', '看下一个', true)],
    );
    expect(turn.warnings, ['数是早上的']);
    expect(turn.needsComputer, isFalse);
  });

  test(
    'the same page is offered once, and things without a page not at all',
    () {
      final turn = Turn.fromJson(
        turnJson(
          actions: [
            goTo('工价审批', '/workshop/wage-schemes'),
            goTo('打开工价', '/workshop/wage-schemes'),
            {
              ...goTo('资料', ''),
              'sources': ['包装要求 第 2 页'],
            },
            {
              ...goTo('网上', ''),
              'pages': [
                {'title': '某网页', 'url': 'https://example.com'},
              ],
            },
          ],
        ),
      );
      expect([for (final one in turn.actions) one.title], ['工价审批']);
      expect(turn.needsComputer, isFalse);
    },
  );

  test('cards the phone does not draw are only counted as such', () {
    for (final card in [
      'proposals',
      'picks',
      'tasks',
      'watches',
      'schedules',
      'drafts',
      'uploads',
      'exports',
    ]) {
      final turn = Turn.fromJson(
        turnJson(
          more: {
            card: [
              {'id': 'x', '以后新加的': 1},
            ],
          },
        ),
      );
      expect(turn.needsComputer, isTrue, reason: card);
    }
    final letter = Turn.fromJson(
      turnJson(
        actions: [
          {
            ...goTo('给客户的信', ''),
            'draft': {'text': '…'},
          },
        ],
      ),
    );
    expect(letter.needsComputer, isTrue);
    expect(letter.actions, isEmpty);
  });

  test('something new or missing in the answer does no harm', () {
    final turn = Turn.fromJson({
      'id': 't-9',
      'conversation_id': 'c-9',
      'question': '在吗',
      'active': false,
      'answer': '在',
      '以后新加的': {'x': 1},
      'actions': [
        {'title': '没有地址的'},
        {'kind': '不认识的'},
        '连样子都不对',
      ],
      'links': null,
    });
    expect((turn.answer, turn.error, turn.statusLabel), ('在', '', ''));
    expect(turn.actions, isEmpty);
    expect(turn.links, isEmpty);
    expect(turn.followups, isEmpty);
  });

  test('asking, in a new conversation and in one that is there', () async {
    server.on(askTurn, dataReply(turnJson(status: 'QUEUED')));
    final turn = await api.ask('在吗');
    expect(server.last(askTurn).body, {'question': '在吗'});
    expect(turn.active, isTrue);
    await api.ask('还在吗', conversationId: 'c-1');
    expect(server.last(askTurn).body, {
      'question': '还在吗',
      'conversation_id': 'c-1',
    });
  });

  test('stopping gives back how far it got', () async {
    server.on(
      stopOf('t-1'),
      dataReply(turnJson(status: 'STOPPED', statusLabel: '已停止', answer: '一半')),
    );
    final turn = await api.stop('t-1');
    expect((turn.active, turn.answer, turn.statusLabel), (false, '一半', '已停止'));
  });

  test('a next step is a new question, or a page to go to', () async {
    server
      ..on(
        followupOf('t-1'),
        dataReply({
          'turn': turnJson(id: 't-2', status: 'QUEUED'),
          'action': null,
        }),
      )
      ..on(
        followupOf('t-1'),
        dataReply({
          'turn': null,
          'action': goTo('采购跟踪', '/purchase-orders/tasks'),
        }),
      );
    final asked = await api.pressFollowup('t-1', 'late');
    expect(server.last(followupOf('t-1')).body, {'key': 'late'});
    expect((asked.turn?.id, asked.action), ('t-2', null));
    final led = await api.pressFollowup('t-1', 'late');
    expect((led.turn, led.action?.path), (null, '/purchase-orders/tasks'));
  });

  test('conversations and what was said in one', () async {
    final at = DateTime(2026, 12, 30, 10, 12);
    server
      ..on(
        conversations,
        dataReply([conversationJson('c-1', '0147 现在到哪了', at)]),
      )
      ..on(
        conversationOf('c-1'),
        dataReply(
          conversationJson('c-1', '0147 现在到哪了', at, turns: [turnJson()]),
        ),
      );
    final row = (await api.conversations()).single;
    expect((row.id, row.title, row.lastTurnAt), ('c-1', '0147 现在到哪了', at));
    expect((await api.conversation('c-1')).single.id, 't-1');
  });
}
