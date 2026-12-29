import 'dart:io';

import 'package:erp/app/shell.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/auth/login_page.dart';
import 'package:erp/features/todo/todo_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/features.dart';
import '../../support/phone.dart';

Map<String, Object?> board(String title, int value, {String? kind}) => {
  'title': title,
  'value': value,
  'target': kind == null ? null : {'kind': kind},
};

Map<String, Object?> row(
  String title, {
  String number = '',
  String sub = '',
  String side = '',
  String tone = '',
  Map<String, Object?>? target,
}) => {
  'title': title,
  'number': number,
  'sub': sub,
  'side': side,
  'tone': tone,
  'target': target,
};

Map<String, Object?> section(
  String title,
  List<Map<String, Object?>> rows, {
  int? count,
  String state = 'ok',
}) => {
  'key': title,
  'title': title,
  'count': count ?? rows.length,
  'state': state,
  'rows': rows,
  'more': (count ?? rows.length) > rows.length,
};

FakeReply todoReply({
  List<Map<String, Object?>> board = const [],
  List<Map<String, Object?>> sections = const [],
}) => FakeReply(
  200,
  json: {
    'data': {'board': board, 'sections': sections, 'badges': <String, int>{}},
  },
);

void main() {
  Future<FakeAdapter> open(
    WidgetTester tester,
    Object reply, {
    List<String> kinds = const ['known'],
    bool assistant = false,
  }) async {
    final server = signedInServer(who: person(assistant: assistant))
      ..replace(todo, reply);
    await tester.openApp(
      server,
      overrides: [
        clockProvider.overrideWithValue(() => DateTime(2026, 12, 29, 9)),
        withModules([fakeModule(kinds: kinds), fakeAssistant]),
      ],
    );
    return server;
  }

  testWidgets('looks like the drawing', (tester) async {
    await open(
      tester,
      todoReply(
        board: [
          board('工价待批', 3, kind: 'known'),
          board('报工待核实', 12, kind: 'known'),
          board('工作待验收', 1, kind: 'known'),
        ],
        sections: [
          section('有问题的单', [
            row(
              '丝印回货差 320 件',
              number: 'SC-2612-0147',
              sub: '月亮椅 墨绿',
              side: '超 3 天',
              tone: 'danger',
            ),
            row(
              '车缝还没发料',
              number: 'SC-2612-0158',
              sub: '露营椅 卡其',
              side: '超 1 天',
              tone: 'danger',
            ),
            row(
              '管材还差 400 根',
              number: 'SC-2612-0139',
              sub: '折叠椅 军绿',
              side: '明天开工',
            ),
            row(
              '喷塑 2 天没有回货',
              number: 'SC-2612-0150',
              sub: '沙滩椅 蓝白条',
              side: '12-31 交',
            ),
            row(
              '纸箱没下采购单',
              number: 'SC-2612-0144',
              sub: '折叠桌 原木',
              side: '01-02 交',
            ),
          ]),
          section('我安排的事', [
            row('核对 0139 管材数量', sub: '李娜', side: '等你验收', tone: 'action'),
            row('催永兴丝印回货', sub: '张伟', side: '今天到期'),
          ]),
        ],
      ),
      assistant: true,
    );
    expect(find.text('12月29日 周二'), findsOneWidget);
    await tester.settleImages();
    await expectShot(tester, find.byType(Shell), 'page_todo');
  });

  testWidgets('rows and board items with an unknown target kind are hidden', (
    tester,
  ) async {
    await open(
      tester,
      todoReply(
        board: [
          board('超期没回', 2, kind: 'known'),
          board('新花样', 4, kind: 'from_the_future'),
          board('只看数', 1),
        ],
        sections: [
          section('超期没回', [
            row('月亮椅', target: {'kind': 'known', 'id': '7'}),
            row('看不懂的', target: {'kind': 'from_the_future'}),
            row('没有去处的'),
          ]),
          section('全都看不懂', [
            row('看不懂的二', target: {'kind': 'from_the_future'}),
          ]),
        ],
      ),
    );
    expect(find.byType(BoardRow), findsNWidgets(2));
    expect(find.text('新花样'), findsNothing);
    expect(find.text('看不懂的'), findsNothing);
    expect(find.text('月亮椅'), findsOneWidget);
    expect(find.text('没有去处的'), findsOneWidget);
    expect(find.text('全都看不懂'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('tapping a row opens its page above the tabs', (tester) async {
    await open(
      tester,
      todoReply(
        sections: [
          section('超期没回', [
            row('月亮椅', target: {'kind': 'known', 'id': '7'}),
          ]),
        ],
      ),
    );
    await tester.tap(find.text('月亮椅'));
    await tester.settle();
    expect(find.text('去向 known 7'), findsOneWidget);
    expect(find.byType(AppTabBar), findsNothing);

    await tester.binding.handlePopRoute();
    await tester.settle();
    expect(find.byType(TodoPage), findsOneWidget);
    expect(find.byType(AppTabBar), findsOneWidget);
  });

  testWidgets('tapping a board item opens its page', (tester) async {
    await open(tester, todoReply(board: [board('工价待批', 3, kind: 'known')]));
    await tester.tap(find.text('工价待批'));
    await tester.settle();
    expect(find.text('去向 known '), findsOneWidget);
  });

  testWidgets('all zero shows 没有要办的事', (tester) async {
    await open(
      tester,
      todoReply(
        board: [
          board('超期没回', 0, kind: 'known'),
          board('本周到期', 0, kind: 'known'),
          board('交给我的事', 0, kind: 'known'),
        ],
      ),
      assistant: true,
    );
    expect(find.text('没有要办的事'), findsOneWidget);
    await tester.settleImages();
    await expectShot(tester, find.byType(Shell), 'page_todo_zero');
  });

  testWidgets('an empty registry on the server also reads 没有要办的事', (
    tester,
  ) async {
    await open(tester, emptyTodoReply);
    expect(find.text('没有要办的事'), findsOneWidget);
  });

  testWidgets('things this version cannot show are not called nothing', (
    tester,
  ) async {
    await open(
      tester,
      todoReply(board: [board('新花样', 4, kind: 'from_the_future')]),
    );
    expect(find.text('没有要办的事'), findsNothing);
  });

  testWidgets('a source that was never scanned is not called nothing', (
    tester,
  ) async {
    await open(
      tester,
      todoReply(
        sections: [section('有问题的单', [], count: 0, state: 'not_scanned')],
      ),
    );
    expect(find.text('没有要办的事'), findsNothing);
    expect(find.text('有问题的单'), findsOneWidget);
    expect(find.text('0'), findsNothing);
  });

  testWidgets('a failed load shows 没连上 and 再试一次 reloads', (tester) async {
    final server = await open(tester, const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    await tester.settleImages();
    await expectShot(tester, find.byType(TodoPage), 'page_todo_offline');

    server.replace(todo, emptyTodoReply);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('没连上'), findsNothing);
    expect(find.text('没有要办的事'), findsOneWidget);
  });

  testWidgets('an answer that makes no sense also reads 没连上', (tester) async {
    await open(tester, const FakeReply(200, json: {'data': null}));
    expect(find.text('没连上'), findsOneWidget);
  });

  testWidgets('pulling down reloads', (tester) async {
    final server = await open(tester, emptyTodoReply);
    await tester.fling(find.text('没有要办的事'), const Offset(0, 300), 1000);
    await tester.settle();
    await tester.settle();
    expect(server.count(todo), 2);
  });

  testWidgets('a 401 while loading returns to the login page', (tester) async {
    await open(tester, FakeReply(401, json: errorBody('没登录')));
    expect(find.byType(LoginPage), findsOneWidget);
  });
}
