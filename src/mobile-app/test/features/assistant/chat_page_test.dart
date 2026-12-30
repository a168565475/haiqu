import 'dart:async';
import 'dart:io';

import 'package:erp/app/shell.dart';
import 'package:erp/core/clock.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/features/assistant/chat_page.dart';
import 'package:erp/features/assistant/history_page.dart';
import 'package:erp/features/outsourcing/list_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:erp/features/wages/wage_card_page.dart';
import 'package:erp/features/wages/wage_list_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/assistant.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';
import '../../support/wages.dart';

const offline = SocketException('断网');
final now = DateTime(2026, 12, 30, 10, 30);

void main() {
  /// 打开 App，点“助手”。[turns] 是最近那段对话里的，那段是 [at] 说的。
  Future<FakeAdapter> open(
    WidgetTester tester, {
    List<Map<String, Object?>>? turns,
    DateTime? at,
    Object? status,
    List<String> entries = const ['outsourcing.sewing', 'workshop.wages'],
    void Function(FakeAdapter server)? setUp,
    DateTime Function()? clock,
  }) async {
    final when = at ?? DateTime(2026, 12, 30, 10, 12);
    final server =
        signedInServer(
            who: person(
              assistant: true,
              workbench: [
                {
                  'key': 'all',
                  'title': '车间',
                  'entries': [
                    for (final key in entries) {'key': key, 'title': key},
                  ],
                },
              ],
            ),
          )
          ..on(assistantStatus, status ?? statusReply())
          ..on(
            conversations,
            dataReply([
              if (turns != null) conversationJson('c-1', '最近这段', when),
              conversationJson('c-0', '有什么要我批的', DateTime(2026, 12, 29, 9)),
            ]),
          )
          ..on(
            conversationOf('c-1'),
            dataReply(
              conversationJson('c-1', '最近这段', when, turns: turns ?? []),
            ),
          );
    setUp?.call(server);
    await tester.openApp(
      server,
      overrides: [clockProvider.overrideWithValue(clock ?? () => now)],
    );
    await tester.tap(
      find.descendant(of: find.byType(AppTabBar), matching: find.text('助手')),
    );
    await tester.settle();
    return server;
  }

  final send = find.byKey(const ValueKey('send'));
  final input = find.descendant(
    of: find.byType(ChatInput),
    matching: find.byType(EditableText),
  );

  String typed(WidgetTester tester) =>
      tester.widget<EditableText>(input).controller.text;
  bool stops(WidgetTester tester) =>
      tester.widget<ChatInput>(find.byType(ChatInput)).onStop != null;

  Future<void> ask(WidgetTester tester, String question) async {
    await tester.enterText(input, question);
    await tester.pump();
    await tester.tap(send);
    await tester.settle();
  }

  /// 从上到下写着什么。
  List<String> shown(WidgetTester tester) => [
    for (final widget in tester.allWidgets)
      if (widget is ChatBubble)
        '我 ${widget.text}'
      else if (widget is RichAnswer)
        '答 ${widget.text}'
      else if (widget is AnswerNote)
        '浅 ${widget.text}'
      else if (widget is GoButton)
        '去 ${widget.label}${widget.aside.isEmpty ? '' : '｜${widget.aside}'}'
            '${widget.onTap == null ? '' : ' >'}'
      else if (widget is SuggestionChips)
        '问 ${widget.items.join('、')}',
  ];

  Finder icon(String name) => find.byWidgetPredicate(
    (widget) => widget is AppIcon && widget.name == name,
  );

  group('进来', () {
    testWidgets('the tab is there only for those who have the assistant', (
      tester,
    ) async {
      await tester.openApp(signedInServer(who: person(assistant: false)));
      expect(
        find.descendant(of: find.byType(AppTabBar), matching: find.text('助手')),
        findsNothing,
      );
    });

    testWidgets('closed, it says why and nothing can be typed', (tester) async {
      final server = await open(
        tester,
        status: statusReply(enabled: false, reason: '企业智能体现在关着，请联系管理员。'),
      );
      expect(find.text('企业智能体现在关着，请联系管理员。'), findsOneWidget);
      expect(find.byType(ChatInput), findsNothing);
      expect(server.count(conversations), 0);
    });

    testWidgets('it goes on with what was said today', (tester) async {
      await open(tester, turns: [turnJson(answer: '在丝印')]);
      expect(shown(tester), ['我 0147 现在到哪了', '答 在丝印']);
    });

    testWidgets('yesterday is over: a blank page', (tester) async {
      final server = await open(
        tester,
        turns: [turnJson(answer: '在丝印')],
        at: DateTime(2026, 12, 29, 23, 59),
      );
      expect(shown(tester), isEmpty);
      expect(find.byType(ChatInput), findsOneWidget);
      expect(server.count(conversationOf('c-1')), 0);
    });

    testWidgets('without a connection it says so and can try again', (
      tester,
    ) async {
      final server = await open(tester, status: offline);
      expect(find.text('没连上'), findsOneWidget);
      expect(find.byType(ChatInput), findsNothing);
      server.replace(assistantStatus, statusReply());
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(find.byType(ChatInput), findsOneWidget);
    });

    testWidgets('one still being answered is taken up', (tester) async {
      await open(
        tester,
        turns: [turnJson(status: 'RUNNING')],
        setUp: (server) =>
            server.on(pollTurn, dataReply(turnJson(answer: '在丝印'))),
      );
      expect(shown(tester).last, '浅 正在查');
      expect(stops(tester), isTrue);
      await tester.pump(const Duration(milliseconds: 700));
      await tester.settle();
      expect(shown(tester).last, '答 在丝印');
      expect(stops(tester), isFalse);
    });
  });

  group('提问', () {
    testWidgets('the words appear at once, then 正在查, then the answer', (
      tester,
    ) async {
      final server = await open(tester);
      final created = Completer<Object>();
      server
        ..on(askTurn, created.future)
        ..on(pollTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, dataReply(turnJson(status: 'RUNNING', answer: '在')))
        ..on(pollTurn, dataReply(turnJson(answer: '在丝印')));
      await ask(tester, ' 0147 现在到哪了 ');
      expect(shown(tester), ['我 0147 现在到哪了', '浅 正在查']);
      expect(typed(tester), '');

      created.complete(dataReply(turnJson(status: 'QUEUED')));
      await tester.pump(const Duration(milliseconds: 100));
      expect(server.last(askTurn).body, {'question': '0147 现在到哪了'});
      expect(shown(tester), ['我 0147 现在到哪了', '浅 正在查']);
      await tester.pump(const Duration(milliseconds: 750));
      await tester.pump(const Duration(milliseconds: 750));
      await tester.pump();
      expect(shown(tester), ['我 0147 现在到哪了', '答 在']);
      await tester.pump(const Duration(milliseconds: 750));
      await tester.settle();
      expect(shown(tester), ['我 0147 现在到哪了', '答 在丝印']);

      // 接着问的，还在这一段里。
      server.replace(
        askTurn,
        dataReply(turnJson(id: 't-2', question: '车缝呢', answer: '没发料')),
      );
      await ask(tester, '车缝呢');
      expect(server.last(askTurn).body, {
        'question': '车缝呢',
        'conversation_id': 'c-1',
      });
      expect(shown(tester).skip(2), ['我 车缝呢', '答 没发料']);
    });

    testWidgets('pressing twice asks once; while it answers nothing is sent', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(stopOf('t-1'), dataReply(turnJson(status: 'RUNNING')));
      await tester.enterText(input, '在吗');
      await tester.pump();
      await tester.tap(send);
      await tester.tap(send);
      await tester.settle();
      expect(server.count(askTurn), 1);
      await tester.enterText(input, '下一句');
      await tester.pump();
      expect(stops(tester), isTrue);
      expect(typed(tester), '下一句');
    });

    testWidgets('停止 keeps what has come', (tester) async {
      final server = await open(tester);
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, dataReply(turnJson(status: 'RUNNING', answer: '月亮椅')))
        ..on(
          stopOf('t-1'),
          dataReply(
            turnJson(status: 'STOPPED', statusLabel: '已停止', answer: '月亮椅墨绿'),
          ),
        );
      await ask(tester, '0147 现在到哪了');
      await tester.pump(const Duration(milliseconds: 700));
      await tester.settle();
      await tester.tap(send);
      await tester.settle();
      expect(shown(tester), ['我 0147 现在到哪了', '答 月亮椅墨绿']);
      expect(stops(tester), isFalse);
      final polled = server.count(pollTurn);
      await tester.pump(const Duration(seconds: 3));
      expect(server.count(pollTurn), polled);
    });

    testWidgets('stopped before a word came, the server says so', (
      tester,
    ) async {
      await open(
        tester,
        turns: [turnJson(status: 'STOPPED', statusLabel: '已停止')],
      );
      expect(shown(tester), ['我 0147 现在到哪了', '浅 已停止']);
    });

    testWidgets('refused, it says why below the words and they can be sent '
        'again', (tester) async {
      final server = await open(tester);
      server.on(
        askTurn,
        FakeReply(409, json: errorBody('上一问还没答完，请等它答完，或先停止。')),
      );
      await ask(tester, '在吗');
      expect(shown(tester), ['我 在吗', '浅 上一问还没答完，请等它答完，或先停止。']);
      expect(typed(tester), '在吗');
      expect(stops(tester), isFalse);
      server.replace(askTurn, dataReply(turnJson(question: '在吗', answer: '在')));
      await tester.tap(send);
      await tester.settle();
      expect(shown(tester), ['我 在吗', '答 在']);
    });

    testWidgets('no answer to the asking: if it landed it goes on', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(askTurn, offline)
        ..replace(
          conversations,
          dataReply([conversationJson('c-9', '在吗', now)]),
        )
        ..on(
          conversationOf('c-9'),
          dataReply(
            conversationJson(
              'c-9',
              '在吗',
              now,
              turns: [
                turnJson(conversation: 'c-9', question: '在吗', answer: '在'),
              ],
            ),
          ),
        );
      await ask(tester, '在吗');
      expect(shown(tester), ['我 在吗', '答 在']);
      expect(typed(tester), '');
      expect(server.count(askTurn), 1);
    });

    testWidgets('no answer to the asking and it did not land', (tester) async {
      final server = await open(tester);
      server.on(askTurn, offline);
      await ask(tester, '有什么要我批的');
      // 昨天问过一样的话，那不是这一次的。
      expect(shown(tester), ['我 有什么要我批的', '浅 没连上']);
      expect(typed(tester), '有什么要我批的');
    });

    testWidgets('no answer and no way to look: it looks first next time', (
      tester,
    ) async {
      final server = await open(tester);
      server
        ..on(askTurn, offline)
        ..replace(conversations, offline);
      await ask(tester, '在吗');
      expect(shown(tester), ['我 在吗', '浅 没连上']);
      // 其实收下了：再点发送只接着看，不再问一遍。
      server
        ..replace(
          conversations,
          dataReply([conversationJson('c-9', '在吗', now)]),
        )
        ..on(
          conversationOf('c-9'),
          dataReply(
            conversationJson(
              'c-9',
              '在吗',
              now,
              turns: [
                turnJson(conversation: 'c-9', question: '在吗', answer: '在'),
              ],
            ),
          ),
        );
      await tester.tap(send);
      await tester.settle();
      expect(server.count(askTurn), 1);
      expect(shown(tester), ['我 在吗', '答 在']);
    });

    testWidgets('nothing can be sent until the conversation has come', (
      tester,
    ) async {
      final answer = Completer<Object>();
      final server = await open(
        tester,
        turns: [turnJson(answer: '在丝印')],
        setUp: (server) => server.replace(conversationOf('c-1'), answer.future),
      );
      await tester.enterText(input, '车缝呢');
      await tester.pump();
      await tester.tap(send);
      await tester.settle();
      expect(server.count(askTurn), 0);
      expect(typed(tester), '车缝呢');
      answer.complete(
        dataReply(
          conversationJson('c-1', '', now, turns: [turnJson(answer: '在丝印')]),
        ),
      );
      await tester.settle();
      server.on(
        askTurn,
        dataReply(turnJson(id: 't-2', question: '车缝呢', answer: '没发料')),
      );
      await tester.tap(send);
      await tester.settle();
      expect(shown(tester).skip(2), ['我 车缝呢', '答 没发料']);
    });

    testWidgets('a late reply to 停止 does not undo the ending', (tester) async {
      final server = await open(tester);
      final stopped = Completer<Object>();
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, dataReply(turnJson(status: 'STOPPED', answer: '全文')))
        ..on(stopOf('t-1'), stopped.future);
      await ask(tester, '0147 现在到哪了');
      await tester.tap(send);
      await tester.pump(const Duration(milliseconds: 700));
      await tester.settle();
      stopped.complete(dataReply(turnJson(status: 'RUNNING', answer: '全')));
      await tester.settle();
      expect(shown(tester).last, '答 全文');
      expect(stops(tester), isFalse);
    });

    testWidgets('停止 before the server took it stops it once it has', (
      tester,
    ) async {
      final server = await open(tester);
      final created = Completer<Object>();
      server
        ..on(askTurn, created.future)
        ..on(
          stopOf('t-1'),
          dataReply(turnJson(status: 'STOPPED', statusLabel: '已停止')),
        );
      await ask(tester, '0147 现在到哪了');
      await tester.tap(send);
      await tester.settle();
      created.complete(dataReply(turnJson(status: 'QUEUED')));
      await tester.settle();
      expect(server.count(stopOf('t-1')), 1);
      expect(shown(tester).last, '浅 已停止');
    });

    testWidgets('taken while in the background, it is quiet until back', (
      tester,
    ) async {
      final server = await open(tester);
      final created = Completer<Object>();
      server
        ..on(askTurn, created.future)
        ..on(pollTurn, dataReply(turnJson(answer: '在丝印')));
      await ask(tester, '0147 现在到哪了');
      await tester.background();
      created.complete(dataReply(turnJson(status: 'QUEUED')));
      await tester.pump(const Duration(seconds: 5));
      expect(server.count(pollTurn), 0);
      await tester.foreground();
      expect(shown(tester).last, '答 在丝印');
    });

    testWidgets('left open overnight, it is a blank page in the morning', (
      tester,
    ) async {
      var today = now;
      await open(
        tester,
        turns: [turnJson(answer: '在丝印')],
        clock: () => today,
      );
      await tester.background();
      today = DateTime(2026, 12, 31, 8);
      await tester.foreground();
      expect(shown(tester), isEmpty);
      expect(find.byType(ChatInput), findsOneWidget);
    });

    testWidgets('a reply that makes no sense counts as none', (tester) async {
      final server = await open(tester);
      server.on(askTurn, dataReply({'x': 1}));
      await ask(tester, '在吗');
      expect(shown(tester), ['我 在吗', '浅 没连上']);
      expect(stops(tester), isFalse);
    });

    testWidgets('a question that failed shows what the server says', (
      tester,
    ) async {
      await open(
        tester,
        turns: [turnJson(status: 'FAILED', error: '模型服务没有回应，请再问一次。')],
      );
      expect(shown(tester).last, '浅 模型服务没有回应，请再问一次。');
    });

    testWidgets('five failures and it says 没取到回答; opening it again asks '
        'again', (tester) async {
      final server = await open(tester);
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, offline);
      await ask(tester, '0147 现在到哪了');
      for (var i = 0; i < 12; i++) {
        await tester.pump(const Duration(milliseconds: 500));
      }
      expect(shown(tester), ['我 0147 现在到哪了', '浅 没取到回答']);
      expect(stops(tester), isFalse);
      server.replace(
        conversationOf('c-1'),
        dataReply(
          conversationJson('c-1', '', now, turns: [turnJson(answer: '在丝印')]),
        ),
      );
      await tester.background();
      await tester.foreground();
      expect(shown(tester), ['我 0147 现在到哪了', '答 在丝印']);
    });

    testWidgets('in the background it is quiet; back, it goes on without '
        'asking anew', (tester) async {
      final server = await open(tester);
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, dataReply(turnJson(status: 'RUNNING', answer: '一半')));
      await ask(tester, '0147 现在到哪了');
      await tester.pump(const Duration(milliseconds: 700));
      await tester.background();
      final polled = server.count(pollTurn);
      await tester.pump(const Duration(seconds: 20));
      expect(server.count(pollTurn), polled);
      server.replace(pollTurn, dataReply(turnJson(answer: '全了')));
      await tester.foreground();
      expect(shown(tester), ['我 0147 现在到哪了', '答 全了']);
      expect(server.count(askTurn), 1);
    });
  });

  group('回答里的东西', () {
    testWidgets('a page the phone has opens; another is for the computer', (
      tester,
    ) async {
      final server = await open(
        tester,
        turns: [
          turnJson(
            answer: '工价有 3 份等你批。',
            actions: [
              goTo(
                '工价审批',
                '/workshop/wage-schemes?status=TO_APPROVE',
                now: true,
              ),
              goTo('月亮椅车缝工价', '/workshop/wage-schemes/$wageId'),
              goTo('SC-2612-0147 车缝单', '/workshop/outsourcing/tube/$orderId'),
              goTo('委外加工', '/workshop/outsourcing'),
              goTo('采购跟踪', '/purchase-orders/tasks'),
            ],
          ),
        ],
      );
      expect(shown(tester).skip(2), [
        '去 工价审批 >',
        '去 月亮椅车缝工价 >',
        '去 SC-2612-0147 车缝单 >',
        '去 委外加工 >',
        '去 采购跟踪｜在电脑上办',
      ]);
      // 不自己打开。
      expect(find.byType(WageListPage), findsNothing);
      server
        ..on(wageInbox, inboxReply())
        ..on(wageCardOf(wageId), cardReply())
        ..on(sewingOf(orderId), dataReply(sewingDetail()))
        ..on(options, craftsReply)
        ..on(orders, drawnOrders);
      for (final (label, page) in [
        ('工价审批', WageListPage),
        ('月亮椅车缝工价', WageCardPage),
        ('车缝单', SewingOrderPage),
        ('委外加工', OutsourcingListPage),
      ]) {
        await tester.tap(find.textContaining(label));
        await tester.settle();
        expect(find.byType(page), findsOneWidget);
        await tester.goBack();
      }
      await tester.tap(find.textContaining('采购跟踪'));
      await tester.settle();
      expect(find.byType(ChatPage), findsOneWidget);
    });

    testWidgets('what is done step by step is done on the computer', (
      tester,
    ) async {
      // 要办的事带着电脑上的操作引导：手机开得了那个列表，也办不了这件事。
      const guide = {'name': '新建丝印外发单', 'key': 'printing-order', 'keyword': ''};
      await open(
        tester,
        turns: [
          turnJson(
            answer: '填的东西多。',
            actions: [
              {...goTo('委外加工', '/workshop/outsourcing'), 'guide': guide},
              {
                ...goTo('待办', ''),
                'todos': [
                  {
                    'label': '该开、还没开的丝印外协单',
                    'count': 2,
                    'path': '/workshop/outsourcing',
                    'guide': guide,
                  },
                ],
              },
            ],
          ),
        ],
      );
      expect(shown(tester).skip(2), ['去 委外加工｜在电脑上办', '去 该开、还没开的丝印外协单 2｜在电脑上办']);
    });

    testWidgets('someone without the way in does it on the computer', (
      tester,
    ) async {
      await open(
        tester,
        entries: ['outsourcing.sewing'],
        turns: [
          turnJson(
            answer: '有 3 份。',
            actions: [goTo('工价审批', '/workshop/wage-schemes')],
          ),
        ],
      );
      expect(shown(tester).last, '去 工价审批｜在电脑上办');
    });

    testWidgets('a number can be tapped when the phone has its page', (
      tester,
    ) async {
      final server = await open(
        tester,
        turns: [
          turnJson(
            answer: 'WF261230001 还差 600，SC-2612-0147 没发料。',
            links: {
              'WF261230001': '/workshop/outsourcing/tube/$orderId',
              'SC-2612-0147': '/production-tasks/$orderId',
            },
          ),
        ],
      );
      final answer = tester.widget<RichAnswer>(find.byType(RichAnswer));
      expect(answer.links, ['WF261230001']);
      server.on(sewingOf(orderId), dataReply(sewingDetail()));
      answer.onLink!('WF261230001');
      await tester.settle();
      expect(find.byType(SewingOrderPage), findsOneWidget);
    });

    testWidgets('todos: a button for each kind, with how many', (tester) async {
      await open(
        tester,
        turns: [
          turnJson(
            answer: '你有这些要办。',
            actions: [
              {
                ...goTo('待办', ''),
                'todos': [
                  {
                    'label': '待审批的工价方案',
                    'count': 3,
                    'path': '/workshop/wage-schemes?status=TO_APPROVE',
                  },
                  {'label': '等我验收的工作', 'count': 2, 'path': '/factory-work'},
                  {'label': '张伟的事', 'count': 1, 'path': ''},
                ],
              },
            ],
          ),
        ],
      );
      expect(shown(tester).skip(2), [
        '去 待审批的工价方案 3 >',
        '去 等我验收的工作 2｜在电脑上办',
        '去 张伟的事 1',
      ]);
    });

    testWidgets('warnings are small, cards not drawn take one line', (
      tester,
    ) async {
      await open(
        tester,
        turns: [
          turnJson(
            answer: '拟好了。',
            warnings: ['数是早上的', '有 2 张没算'],
            more: {
              'proposals': [
                {'id': 'x'},
              ],
              'watches': [
                {'id': 'y'},
              ],
            },
          ),
        ],
      );
      expect(shown(tester).skip(2), ['浅 这一步在电脑上办', '浅 数是早上的', '浅 有 2 张没算']);
      expect(
        [
          for (final note in tester.widgetList<AnswerNote>(
            find.byType(AnswerNote),
          ))
            note.small,
        ],
        [false, true, true],
      );
    });
  });

  group('接下来可以问的', () {
    final last = turnJson(
      id: 't-2',
      question: '丝印呢',
      answer: '还差 320。',
      followups: [
        followup('late', '催永兴丝印'),
        followup('done', '问过的', used: true),
        followup('buy', '看采购'),
      ],
    );

    testWidgets('only below the last answer, without those used', (
      tester,
    ) async {
      await open(
        tester,
        turns: [
          turnJson(answer: '在丝印', followups: [followup('x', '旧的')]),
          last,
        ],
      );
      expect(shown(tester), [
        '我 0147 现在到哪了',
        '答 在丝印',
        '我 丝印呢',
        '答 还差 320。',
        '问 催永兴丝印、看采购',
      ]);
    });

    testWidgets('one that asks goes on polling', (tester) async {
      final server = await open(tester, turns: [last]);
      server
        ..on(
          followupOf('t-2'),
          dataReply({
            'turn': turnJson(id: 't-3', question: '催一下永兴丝印', status: 'QUEUED'),
            'action': null,
          }),
        )
        ..on(
          pollTurn,
          dataReply(turnJson(id: 't-3', question: '催一下永兴丝印', answer: '好')),
        );
      await tester.tap(find.text('催永兴丝印'));
      await tester.tap(find.text('催永兴丝印'), warnIfMissed: false);
      await tester.settle();
      expect(server.count(followupOf('t-2')), 1);
      expect(server.last(followupOf('t-2')).body, {'key': 'late'});
      expect(shown(tester).last, '浅 正在查');
      await tester.pump(const Duration(milliseconds: 700));
      await tester.settle();
      expect(shown(tester), ['我 丝印呢', '答 还差 320。', '我 催一下永兴丝印', '答 好']);
    });

    testWidgets('one that leads to a page the phone has opens it', (
      tester,
    ) async {
      final server = await open(tester, turns: [last]);
      server
        ..on(
          followupOf('t-2'),
          dataReply({
            'turn': null,
            'action': goTo('工价方案', '/workshop/wage-schemes'),
          }),
        )
        ..on(wageInbox, inboxReply());
      await tester.tap(find.text('看采购'));
      await tester.settle();
      expect(find.byType(WageListPage), findsOneWidget);
      await tester.goBack();
      expect(shown(tester).last, '问 催永兴丝印');
    });

    testWidgets('one that leads elsewhere leaves a button that says so', (
      tester,
    ) async {
      final server = await open(tester, turns: [last]);
      server.on(
        followupOf('t-2'),
        dataReply({
          'turn': null,
          'action': goTo('采购跟踪', '/purchase-orders/tasks'),
        }),
      );
      await tester.tap(find.text('看采购'));
      await tester.settle();
      expect(shown(tester).skip(2), ['去 采购跟踪｜在电脑上办', '问 催永兴丝印']);
    });

    testWidgets('no answer to the press: if it landed it goes on', (
      tester,
    ) async {
      final server = await open(tester, turns: [last]);
      server
        ..on(followupOf('t-2'), offline)
        ..replace(conversationOf('c-1'), offline);
      await tester.tap(find.text('催永兴丝印'));
      await tester.settle();
      expect(shown(tester).last, '浅 没连上');
      server.replace(
        conversationOf('c-1'),
        dataReply(
          conversationJson(
            'c-1',
            '',
            now,
            turns: [
              last,
              turnJson(id: 't-3', question: '催一下永兴丝印', answer: '好'),
            ],
          ),
        ),
      );
      await tester.tap(find.text('催永兴丝印'));
      await tester.settle();
      expect(server.count(followupOf('t-2')), 1);
      expect(shown(tester), ['我 丝印呢', '答 还差 320。', '我 催一下永兴丝印', '答 好']);
    });

    testWidgets('refused, it says why and can be pressed again', (
      tester,
    ) async {
      final server = await open(tester, turns: [last]);
      server.on(
        followupOf('t-2'),
        FakeReply(409, json: errorBody('今天的额度用完了。')),
      );
      await tester.tap(find.text('看采购'));
      await tester.settle();
      expect(shown(tester).skip(2), ['问 催永兴丝印、看采购', '浅 今天的额度用完了。']);
    });
  });

  group('以前的对话', () {
    testWidgets('a conversation from there is shown; the plus starts anew', (
      tester,
    ) async {
      final server = await open(tester, turns: [turnJson(answer: '在丝印')]);
      server.on(
        conversationOf('c-0'),
        dataReply(
          conversationJson(
            'c-0',
            '有什么要我批的',
            DateTime(2026, 12, 29, 9),
            turns: [
              turnJson(conversation: 'c-0', question: '有什么要我批的', answer: '3 份'),
            ],
          ),
        ),
      );
      await tester.tap(icon(AppIcons.history));
      await tester.settle();
      expect(find.byType(HistoryPage), findsOneWidget);
      await tester.tap(find.text('有什么要我批的'));
      await tester.settle();
      expect(find.byType(HistoryPage), findsNothing);
      expect(shown(tester), ['我 有什么要我批的', '答 3 份']);

      server.on(askTurn, dataReply(turnJson(question: '还有吗', answer: '没了')));
      await ask(tester, '还有吗');
      expect((server.last(askTurn).body! as Map)['conversation_id'], 'c-0');

      await tester.tap(icon(AppIcons.plus));
      await tester.settle();
      expect(shown(tester), isEmpty);
      await ask(tester, '新的一段');
      expect(server.last(askTurn).body, {'question': '新的一段'});
    });

    testWidgets('one that cannot be fetched can be tried again', (
      tester,
    ) async {
      final server = await open(tester);
      server.on(conversationOf('c-0'), offline);
      await tester.tap(icon(AppIcons.history));
      await tester.settle();
      await tester.tap(find.text('有什么要我批的'));
      await tester.settle();
      expect(find.text('没连上'), findsOneWidget);
      server.replace(
        conversationOf('c-0'),
        dataReply(
          conversationJson('c-0', '', now, turns: [turnJson(answer: '好')]),
        ),
      );
      await tester.tap(find.text('再试一次'));
      await tester.settle();
      expect(shown(tester).last, '答 好');
    });

    testWidgets('an answer to the one left behind does not come here', (
      tester,
    ) async {
      final server = await open(tester);
      final answer = Completer<Object>();
      server
        ..on(askTurn, dataReply(turnJson(status: 'RUNNING')))
        ..on(pollTurn, answer.future);
      await ask(tester, '0147 现在到哪了');
      await tester.pump(const Duration(milliseconds: 700));
      await tester.tap(icon(AppIcons.plus));
      await tester.settle();
      answer.complete(dataReply(turnJson(answer: '在丝印')));
      await tester.settle();
      expect(shown(tester), isEmpty);
      expect(stops(tester), isFalse);
    });
  });

  testWidgets('it stays at the newest unless one has scrolled up', (
    tester,
  ) async {
    final server = await open(
      tester,
      turns: [
        for (var i = 0; i < 12; i++)
          turnJson(id: 't-$i', question: '第 $i 问', answer: '一行\n' * 4),
      ],
    );
    double left() => tester
        .widget<SingleChildScrollView>(
          find
              .descendant(
                of: find.byType(ChatPage),
                matching: find.byType(SingleChildScrollView),
              )
              .first,
        )
        .controller!
        .position
        .extentAfter;
    expect(left(), 0);
    server.on(
      askTurn,
      dataReply(turnJson(id: 't-99', question: '再问', answer: '一行\n' * 9)),
    );
    await ask(tester, '再问');
    expect(left(), 0);

    // 弹出键盘，最后一句还看得见。
    tester.view.viewInsets = const FakeViewPadding(bottom: 300 * 2);
    await tester.settle();
    expect(left(), 0);
    tester.view.viewInsets = FakeViewPadding.zero;
    await tester.settle();

    server
      ..replace(askTurn, dataReply(turnJson(id: 't-100', status: 'RUNNING')))
      ..on(
        pollTurn,
        dataReply(turnJson(id: 't-100', status: 'RUNNING', answer: '一行\n' * 9)),
      );
    await ask(tester, '又问');
    await tester.drag(find.byType(ChatPage), const Offset(0, 400));
    await tester.pump();
    final before = left();
    expect(before, greaterThan(200));
    await tester.pump(const Duration(milliseconds: 700));
    await tester.settle();
    expect(left(), greaterThan(before));
  });

  group('和稿子比', () {
    testWidgets('问一张单', (tester) async {
      await open(
        tester,
        turns: [
          turnJson(
            answer:
                '月亮椅墨绿 **1200** 件，**12-31** 交，现在卡在丝印。\n\n'
                '- 裁剪：做完了\n- 丝印：回了 880，还差 320，超 3 天\n- 车缝：还没发料',
            actions: [
              goTo('SC-2612-0147 车缝单', '/workshop/outsourcing/tube/$orderId'),
            ],
            followups: [followup('a', '催永兴丝印'), followup('b', '车缝什么时候能发料')],
          ),
        ],
      );
      await tester.settleImages();
      await expectShot(tester, find.byType(Shell), 'page_chat_answer');
    });

    testWidgets('带路', (tester) async {
      await open(
        tester,
        turns: [
          turnJson(
            question: '有什么要我批的',
            answer: '工价有 3 份等你批。',
            actions: [goTo('工价审批', '/workshop/wage-schemes')],
          ),
          turnJson(
            id: 't-2',
            question: '帮我建一张丝印单',
            answer: '丝印单要选裁片和加工厂，填的东西多。',
            actions: [
              goTo('丝印外发', '/workshop/outsourcing/screen-printing/new'),
            ],
          ),
        ],
      );
      await tester.settleImages();
      await expectShot(tester, find.byType(Shell), 'page_chat_guide');
    });

    testWidgets('表格，正在答', (tester) async {
      await open(
        tester,
        turns: [
          turnJson(
            question: '这周到期的外发单',
            answer:
                '这周到期 3 张，有 1 张已经超期。\n\n| 单号 | 加工厂 | 还差 |\n|---|---|---|\n'
                '| SC-2612-0147 | 永兴丝印 | 320 |\n| SC-2612-0150 | 顺发车缝 | 600 |\n'
                '| SC-2612-0158 | 顺发车缝 | 450 |',
          ),
          turnJson(id: 't-2', question: '0150 的料齐了吗', status: 'RUNNING'),
        ],
        setUp: (server) => server.on(pollTurn, Completer<Object>().future),
      );
      await tester.settleImages();
      await expectShot(tester, find.byType(Shell), 'page_chat_table_busy');
    });
  });

  testWidgets('nothing bursts on a small phone with big letters', (
    tester,
  ) async {
    await open(
      tester,
      turns: [
        turnJson(
          question: '露营椅、折叠桌布套、沙滩椅、月亮椅这几样的车缝都到哪了' * 3,
          answer: '- 裁剪：做完了\n- 丝印：${'还差很多' * 20}\n\n1. ${'先点这里' * 20}',
          actions: [goTo('露营椅、折叠桌布套、沙滩椅、月亮椅的外发单', '/x')],
          followups: [followup('a', '露营椅、折叠桌布套、沙滩椅、月亮椅什么时候能发料')],
          warnings: ['数是早上的' * 12],
        ),
      ],
    );
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    tester.view.physicalSize = const Size(360 * 2, 640 * 2);
    await tester.settle();
    expect(tester.takeException(), isNull);
    await tester.enterText(input, '一行\n' * 12);
    tester.view.viewInsets = const FakeViewPadding(bottom: 280 * 2);
    await tester.settle();
    expect(tester.takeException(), isNull);
  });
}
