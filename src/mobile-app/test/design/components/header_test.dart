import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

void main() {
  testWidgets('dark header with a board', (tester) async {
    await tester.pumpComponents([
      const DarkHeader(title: '待办', sub: '12月29日 周二'),
      Board(
        children: [
          BoardRow(title: '工价待批', value: 3, onTap: () {}),
          BoardRow(title: '报工待核实', value: 12, onTap: () {}),
          BoardRow(title: '工作待验收', value: 0, onTap: () {}),
        ],
      ),
    ]);
    await expectShot(tester, components, 'header_board');
  });

  testWidgets('dark header on its own and with group tabs', (tester) async {
    await tester.pumpComponents([
      const DarkHeader(title: '待办', sub: '12月29日 周二', plain: true),
      DarkHeader(
        title: '工作台',
        child: GroupTabs(
          titles: const ['常用', '生产', '车间', '外发', '采购', '仓库', '财务'],
          selected: 0,
          onTap: (_) {},
        ),
      ),
      const PersonHeader(name: '张伟', roles: '外协'),
    ]);
    await expectShot(tester, components, 'header_plain_tabs_person');
  });

  testWidgets('white header of a second level page', (tester) async {
    await tester.pumpComponents([NavBar(title: '改密码', onBack: () {})]);
    await expectShot(tester, components, 'nav_bar');
  });

  testWidgets('a zero board row has no chevron and a dimmed number', (
    tester,
  ) async {
    var taps = 0;
    await tester.pumpComponents([
      Board(
        children: [
          BoardRow(title: '超期没回', value: 0, onTap: () => taps++),
          BoardRow(title: '本周到期', value: 3, onTap: () => taps++),
        ],
      ),
    ]);
    expect(
      find.descendant(
        of: find.widgetWithText(BoardRow, '超期没回'),
        matching: find.byType(AppIcon),
      ),
      findsNothing,
    );
    expect(
      find.descendant(
        of: find.widgetWithText(BoardRow, '本周到期'),
        matching: find.byType(AppIcon),
      ),
      findsOneWidget,
    );
    final zero = tester.widget<Text>(find.text('0')).style!.color!;
    final three = tester.widget<Text>(find.text('3')).style!.color!;
    expect(zero.a, lessThan(three.a));
    // 数字上下对齐，不因为少了箭头就往右跑
    expect(
      tester.getTopRight(find.text('0')).dx,
      moreOrLessEquals(tester.getTopRight(find.text('3')).dx),
    );
  });

  testWidgets('the back arrow goes back', (tester) async {
    var backs = 0;
    await tester.pumpComponents([NavBar(title: '改密码', onBack: () => backs++)]);
    await tester.tap(find.byType(AppIcon));
    expect(backs, 1);
  });

  testWidgets('the back arrow is at least 44 wide and high to hit', (
    tester,
  ) async {
    await tester.pumpComponents([NavBar(title: '改密码', onBack: () {})]);
    final size = tester.getSize(
      find
          .ancestor(
            of: find.byType(AppIcon),
            matching: find.byType(GestureDetector),
          )
          .first,
    );
    expect(size.width, greaterThanOrEqualTo(44));
    expect(size.height, greaterThanOrEqualTo(44));
  });

  testWidgets('status bar icons are light on dark and dark on white', (
    tester,
  ) async {
    SystemUiOverlayStyle bars() => tester
        .widget<AnnotatedRegion<SystemUiOverlayStyle>>(
          find.byType(AnnotatedRegion<SystemUiOverlayStyle>).last,
        )
        .value;
    Brightness? icons() => bars().statusBarIconBrightness;
    await tester.pumpComponents([const DarkHeader(title: '待办')]);
    expect(icons(), Brightness.light);
    expect(bars().systemNavigationBarContrastEnforced, isFalse);
    await tester.pumpComponents([NavBar(title: '改密码', onBack: () {})]);
    expect(icons(), Brightness.dark);
    // 系统自己加的那层灰底关掉，底部按键直接落在页面上
    expect(bars().systemNavigationBarContrastEnforced, isFalse);
  });
}
