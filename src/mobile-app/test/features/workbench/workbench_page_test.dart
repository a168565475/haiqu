import 'dart:io';

import 'package:erp/app/shell.dart';
import 'package:erp/core/device.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/workbench/usage_store.dart';
import 'package:erp/features/workbench/workbench_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/features.dart';
import '../../support/phone.dart';

/// 一组入口：key 用“组.名字”，名字就是显示的字。
Map<String, Object?> group(String title, List<String> names) => {
  'key': title,
  'title': title,
  'entries': [
    for (final name in names) {'key': '$title.$name', 'title': name},
  ],
};

List<String> keysOf(List<Map<String, Object?>> groups) => [
  for (final group in groups)
    for (final entry in group['entries']! as List)
      (entry as Map)['key'] as String,
];

final everything = [
  group('生产', ['生产订单', 'BOM', '计划排产', '作业计划', '材料跟踪', '车间日报']),
  group('车间', ['打卡', '报工', '报工核实', '工价审批', '领料', '车间入库']),
  group('外发', ['丝印', '车缝', '喷塑', '管材委外']),
  group('采购', ['采购单', '采购跟踪', '包材采购']),
  group('仓库', ['收货', '发料']),
  group('财务', ['应付']),
];

/// 长到要滚好几屏。
final long = [
  for (final title in ['生产', '车间', '外发', '采购'])
    group(title, [for (var i = 1; i <= 15; i++) '$title$i']),
  group('财务', ['应付']),
];

List<String> groupTitles(WidgetTester tester) => [
  for (final title in tester.widgetList<GroupTitle>(find.byType(GroupTitle)))
    title.text,
];

List<String> tiles(WidgetTester tester) => [
  for (final tile in tester.widgetList<KeyTile>(find.byType(KeyTile)))
    tile.title,
];

void main() {
  Future<FakeAdapter> open(
    WidgetTester tester,
    List<Map<String, Object?>> groups, {
    List<String>? known,
    Map<String, int> badges = const {},
    bool assistant = false,
  }) async {
    final server =
        signedInServer(
          who: person(workbench: groups, assistant: assistant),
        )..replace(
          todo,
          FakeReply(
            200,
            json: {
              'data': {
                'board': <Object>[],
                'sections': <Object>[],
                'badges': badges,
              },
            },
          ),
        );
    await tester.openApp(
      server,
      overrides: [
        withModules([
          fakeModule(entries: known ?? keysOf(groups)),
          fakeAssistant,
        ]),
      ],
    );
    await tester.tap(find.text('工作台'));
    await tester.settle();
    return server;
  }

  Future<void> use(WidgetTester tester, String name) async {
    await tester.tap(find.widgetWithText(KeyTile, name).last);
    await tester.settle();
    await tester.binding.handlePopRoute();
    await tester.settle();
  }

  testWidgets('looks like the drawing', (tester) async {
    await open(
      tester,
      everything,
      assistant: true,
      badges: {'车间.报工核实': 12, '车间.工价审批': 3, '外发.丝印': 2, '外发.喷塑': 1},
    );
    for (final name in ['报工核实', '报工核实', '报工核实', '工价审批', '工价审批', '生产订单']) {
      await use(tester, name);
    }
    await tester.settleImages();
    await expectShot(tester, find.byType(Shell), 'page_workbench');
  });

  testWidgets('unknown entries are hidden and an emptied group disappears', (
    tester,
  ) async {
    await open(
      tester,
      [
        group('车间', ['报工核实', '工价审批']),
        group('外发', ['丝印', '新功能']),
      ],
      known: ['外发.丝印'],
    );
    expect(tiles(tester), ['丝印']);
    expect(groupTitles(tester), ['外发']);
    expect(find.text('车间'), findsNothing);
  });

  testWidgets('a badge shows the count from todo.badges', (tester) async {
    await open(
      tester,
      [
        group('外发', ['丝印', '车缝']),
      ],
      badges: {'外发.丝印': 2, '别处.没有的': 9},
    );
    expect(find.widgetWithText(KeyTile, '2'), findsOneWidget);
    expect(tester.widget<KeyTile>(find.widgetWithText(KeyTile, '车缝')).badge, 0);
  });

  testWidgets('常用 appears only with six or more entries and follows usage', (
    tester,
  ) async {
    await open(tester, [
      group('车间', ['打卡', '报工', '报工核实', '工价审批']),
      group('外发', ['丝印', '车缝']),
    ]);
    expect(groupTitles(tester), ['车间', '外发']);

    await use(tester, '车缝');
    await use(tester, '丝印');
    await use(tester, '丝印');
    expect(groupTitles(tester), ['常用', '车间', '外发']);
    expect(tiles(tester).take(2), ['丝印', '车缝']);
  });

  testWidgets('five entries have no 常用', (tester) async {
    await open(tester, [
      group('车间', ['打卡', '报工', '报工核实', '工价审批', '领料']),
    ]);
    await use(tester, '报工');
    expect(groupTitles(tester), ['车间']);
  });

  testWidgets('常用 holds at most six', (tester) async {
    await open(tester, everything);
    for (final name in ['打卡', '报工', '领料', '丝印', '车缝', '喷塑', '采购单']) {
      await tester.ensureVisible(find.widgetWithText(KeyTile, name).last);
      await use(tester, name);
    }
    final all = tiles(tester);
    expect(all.length - keysOf(everything).length, 6);
  });

  testWidgets('usage is remembered after the app is closed', (tester) async {
    final server = await open(tester, everything);
    await use(tester, '车缝');
    await tester.reopenApp(
      server,
      overrides: [
        withModules([fakeModule(entries: keysOf(everything))]),
      ],
    );
    await tester.tap(find.text('工作台'));
    await tester.settle();
    expect(tiles(tester).first, '车缝');
  });

  testWidgets('常用 belongs to the person, not to the phone', (tester) async {
    final server = await open(tester, everything);
    await use(tester, '车缝');
    expect(groupTitles(tester).first, '常用');

    server
      ..on(
        'DELETE /api/v1/app/devices/${await deviceId()}/',
        const FakeReply(204),
      )
      ..on(logout, signedOutReply)
      ..on(login, signedInAs(8, '另一个人', session: 'second'));
    await tester.tap(find.text('我的'));
    await tester.settle();
    await tester.tap(find.text('退出登录'));
    await tester.settle();
    server.replace(me, signedOutReply);
    await tester.signIn();
    await tester.tap(find.text('工作台'));
    await tester.settle();
    expect(groupTitles(tester), isNot(contains('常用')));
  });

  testWidgets('no entries shows the empty line', (tester) async {
    await open(tester, []);
    expect(find.text('还没有能用的功能'), findsOneWidget);
    expect(find.byType(GroupTabs), findsNothing);
  });

  testWidgets('tapping a key opens the page above the shell without the tab '
      'bar', (tester) async {
    await open(tester, [
      group('外发', ['丝印']),
    ]);
    await tester.tap(find.text('丝印'));
    await tester.settle();
    expect(find.text('入口 外发.丝印'), findsOneWidget);
    expect(find.byType(AppTabBar), findsNothing);
  });

  testWidgets('tapping a group name jumps to that group', (tester) async {
    await open(tester, long);
    final tabs = find.byType(GroupTabs);
    double top(String title) =>
        tester.getTopLeft(find.widgetWithText(GroupTitle, title)).dy;
    final under = tester.getBottomLeft(tabs).dy;

    await tester.tap(find.descendant(of: tabs, matching: find.text('外发')));
    await tester.pump();
    expect(top('外发'), moreOrLessEquals(under, epsilon: 1));
    expect(tester.widget<GroupTabs>(tabs).selected, 2);

    // 最后一组滚不到顶上，选中的照样是它
    await tester.tap(find.descendant(of: tabs, matching: find.text('财务')));
    await tester.pump();
    expect(find.text('应付').hitTestable(), findsOneWidget);
    expect(tester.widget<GroupTabs>(tabs).selected, 4);
  });

  testWidgets('scrolling by hand moves the selected group name', (
    tester,
  ) async {
    await open(tester, long);
    await tester.drag(find.byType(KeyGrid).first, const Offset(0, -400));
    await tester.settle();
    expect(tester.widget<GroupTabs>(find.byType(GroupTabs)).selected, 1);
  });

  testWidgets('the selected group name is right after 常用 has appeared', (
    tester,
  ) async {
    await open(tester, long);
    await use(tester, '生产1');
    expect(groupTitles(tester).first, '常用');
    await tester.drag(find.byType(KeyGrid).first, const Offset(0, -500));
    await tester.settle();
    // 常用、生产、车间：滚过了生产，到了车间
    expect(tester.widget<GroupTabs>(find.byType(GroupTabs)).selected, 2);
  });

  testWidgets('without a connection it reads 没连上 and can be retried', (
    tester,
  ) async {
    final server = signedInServer();
    await tester.openApp(server);
    server.replace(config, const SocketException('断网'));
    await tester.reopenApp(server);
    await tester.tap(find.text('工作台'));
    await tester.settle();
    expect(find.text('没连上'), findsOneWidget);
    expect(find.text('还没有能用的功能'), findsNothing);

    server.replace(config, configReply(person: person()));
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.text('还没有能用的功能'), findsOneWidget);
  });

  testWidgets('right after login a failed fetch is not called empty', (
    tester,
  ) async {
    final server = signedOutServer();
    await tester.openApp(server);
    server
      ..on(login, signedInReply)
      ..on(devices, deviceReply)
      ..on(todo, emptyTodoReply)
      ..replace(config, const SocketException('断网'));
    await tester.signIn();
    await tester.tap(find.text('工作台'));
    await tester.settle();
    expect(find.byType(WorkbenchPage), findsOneWidget);
    expect(find.text('没连上'), findsOneWidget);
  });

  test('a damaged usage record starts over', () {
    expect(UsageStore.parse('不是 json'), isEmpty);
    expect(UsageStore.parse('{"a": "x", "b": 2}'), {'b': 2});
    expect(UsageStore.parse(null), isEmpty);
  });
}
