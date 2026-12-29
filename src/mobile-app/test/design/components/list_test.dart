import 'package:erp/design/components/components.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

void main() {
  testWidgets('sections with rows and plates', (tester) async {
    await tester.pumpComponents([
      const SectionList(
        children: [
          SectionBlock(
            title: '有问题的单',
            count: 5,
            children: [
              ListRow(
                title: '丝印回货差 320 件',
                number: 'SC-2612-0147',
                sub: '月亮椅 墨绿',
                side: '超 3 天',
                tone: 'danger',
              ),
              ListRow(
                title: '管材还差 400 根',
                number: 'SC-2612-0139',
                sub: '折叠椅 军绿',
                side: '明天开工',
              ),
              ListRow(
                title: '喷塑 2 天没有回货',
                number: 'SC-2612-0152',
                sub: '台州市路桥区永兴丝网印刷加工厂（二车间）',
                side: '12-31 交',
              ),
            ],
          ),
          SectionBlock(
            title: '我安排的事',
            count: 2,
            children: [
              ListRow(
                title: '核对 0139 管材数量',
                sub: '李娜',
                side: '等你验收',
                tone: 'action',
              ),
              ListRow(title: '催永兴丝印回货', sub: '张伟', side: '今天到期'),
            ],
          ),
        ],
      ),
    ]);
    await expectShot(tester, components, 'sections');
  });

  testWidgets('settings rows', (tester) async {
    await tester.pumpComponents([
      SectionList(
        children: [
          SectionBlock(
            children: [
              KvRow(label: '改密码', onTap: () {}),
              const KvRow(label: '版本', number: '1.0.0'),
            ],
          ),
          SectionBlock(
            children: [DangerRow(label: '退出登录', onTap: () {})],
          ),
        ],
      ),
    ]);
    await expectShot(tester, components, 'settings_rows');
  });

  testWidgets('password rows', (tester) async {
    await tester.pumpComponents([
      SectionBlock(
        children: [
          SecretRow(
            label: '现在的密码',
            controller: TextEditingController(text: '123456'),
            hint: '请输入',
          ),
          SecretRow(
            label: '新密码',
            controller: TextEditingController(text: '12345678'),
            hint: '请输入',
          ),
          SecretRow(
            label: '再输一次',
            controller: TextEditingController(),
            hint: '请输入',
          ),
        ],
      ),
    ]);
    await expectShot(tester, components, 'password_rows');
  });

  testWidgets('workbench groups', (tester) async {
    await tester.pumpComponents([
      const GroupTitle('车间'),
      KeyGrid(
        children: [
          KeyTile(title: '打卡', onTap: () {}),
          KeyTile(title: '报工', onTap: () {}),
          KeyTile(title: '报工核实', badge: 12, onTap: () {}),
          KeyTile(title: '工价审批', badge: 3, onTap: () {}),
        ],
      ),
    ]);
    await expectShot(tester, components, 'workbench_keys');
  });

  testWidgets('a row without number and sub has only its title', (
    tester,
  ) async {
    await tester.pumpComponents([const ListRow(title: '催回货')]);
    expect(
      find.descendant(of: find.byType(ListRow), matching: find.byType(Text)),
      findsOneWidget,
    );
  });

  testWidgets('a row with onTap fires it', (tester) async {
    var taps = 0;
    await tester.pumpComponents([ListRow(title: '催回货', onTap: () => taps++)]);
    await tester.tap(find.text('催回货'));
    expect(taps, 1);
  });

  testWidgets('a key without a count has no badge', (tester) async {
    await tester.pumpComponents([
      KeyGrid(
        children: [KeyTile(title: '车缝', badge: 0, onTap: () {})],
      ),
    ]);
    expect(find.text('0'), findsNothing);
  });

  testWidgets('larger system text does not overflow', (tester) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpComponents([
      const DarkHeader(title: '待办', sub: '12月29日 周二'),
      Board(
        children: [BoardRow(title: '报工待核实', value: 12, onTap: () {})],
      ),
      const ListRow(
        title: '丝印回货差 320 件',
        number: 'SC-2612-0147',
        sub: '月亮椅 墨绿',
        side: '超 3 天',
        tone: 'danger',
      ),
      KeyGrid(
        children: [KeyTile(title: '工价审批', badge: 12, onTap: () {})],
      ),
      const KvRow(label: '版本', number: '1.0.0'),
    ]);
    expect(tester.takeException(), isNull);
  });
}
