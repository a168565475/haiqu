import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/design/tokens.g.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/phone.dart';

void main() {
  const tokens = AppTokens();

  testWidgets('fields and buttons', (tester) async {
    await tester.pumpComponents([
      AppField(
        label: '手机号',
        controller: TextEditingController(text: '138 0013 8000'),
        hint: '请输入',
        number: true,
      ),
      AppField(label: '密码', controller: TextEditingController(), hint: '请输入'),
      AppField(
        label: '密码',
        controller: TextEditingController(text: '12345678'),
        hint: '请输入',
        secret: true,
        bad: true,
      ),
      const FieldError('手机号或密码不对'),
      PrimaryButton(label: '登录', onPressed: () {}),
      SecondaryButton(label: '再试一次', onPressed: () {}),
      const BottomBar(child: PrimaryButton(label: '保存')),
    ]);
    await expectShot(tester, components, 'fields_buttons');
  });

  testWidgets('empty states', (tester) async {
    await tester.pumpComponents([
      const EmptyState('没有要办的事'),
      EmptyState('没连上', actionLabel: '再试一次', onAction: () {}),
    ]);
    await expectShot(tester, components, 'empty_states');
  });

  testWidgets('tab bar', (tester) async {
    await tester.pumpComponents([
      AppTabBar(
        items: const [
          AppTab(icon: AppIcons.todo, label: '待办'),
          AppTab(icon: AppIcons.grid, label: '工作台'),
          AppTab(icon: AppIcons.chat, label: '助手'),
          AppTab(icon: AppIcons.user, label: '我的'),
        ],
        selected: 0,
        onTap: (_) {},
      ),
    ]);
    await expectShot(tester, components, 'tab_bar');
  });

  testWidgets('a disabled primary button does not fire', (tester) async {
    await tester.pumpComponents([const PrimaryButton(label: '保存')]);
    await tester.tap(find.text('保存'));
    final box = tester.widget<DecoratedBox>(
      find.descendant(
        of: find.byType(PrimaryButton),
        matching: find.byType(DecoratedBox),
      ),
    );
    expect((box.decoration as BoxDecoration).color, tokens.accentOff);
  });

  testWidgets('an enabled primary button fires once per tap', (tester) async {
    var taps = 0;
    await tester.pumpComponents([
      PrimaryButton(label: '保存', onPressed: () => taps++),
    ]);
    await tester.tap(find.text('保存'));
    expect(taps, 1);
  });

  testWidgets('EmptyState with an action shows the button and fires it', (
    tester,
  ) async {
    var retries = 0;
    await tester.pumpComponents([
      EmptyState('没连上', actionLabel: '再试一次', onAction: () => retries++),
    ]);
    await tester.tap(find.text('再试一次'));
    expect(retries, 1);
  });

  testWidgets('AppField in the bad state draws the red border', (tester) async {
    BoxBorder? border() {
      final box = tester.widget<DecoratedBox>(
        find
            .descendant(
              of: find.byType(AppField),
              matching: find.byType(DecoratedBox),
            )
            .first,
      );
      return (box.decoration as BoxDecoration).border;
    }

    final controller = TextEditingController();
    await tester.pumpComponents([
      AppField(label: '密码', controller: controller, hint: '请输入', bad: true),
    ]);
    expect(border()!.top.color, tokens.red);
    await tester.pumpComponents([
      AppField(label: '密码', controller: controller, hint: '请输入'),
    ]);
    expect(border(), isNull);
  });

  testWidgets('tapping anywhere on a field lets you type in it', (
    tester,
  ) async {
    final controller = TextEditingController();
    await tester.pumpComponents([
      AppField(label: '手机号', controller: controller, hint: '请输入'),
    ]);
    await tester.tap(find.text('手机号'));
    await tester.pump();
    tester.testTextInput.enterText('138');
    expect(controller.text, '138');
  });

  testWidgets('words can be typed in Chinese, passwords and quantities get a '
      'keyboard of their own', (tester) async {
    Future<(String, bool)> keyboardOf(Widget field) async {
      await tester.pumpComponents([field]);
      await tester.showKeyboard(find.byType(EditableText));
      final asked = tester.testTextInput.setClientArgs!;
      return (
        (asked['inputType'] as Map)['name'] as String,
        // 安卓上关掉联想就是安全键盘，打不了中文
        asked['enableSuggestions'] as bool,
      );
    }

    final input = TextEditingController();
    expect(
      await keyboardOf(InputRow(label: '备注', controller: input, hint: '')),
      ('TextInputType.text', true),
    );
    expect(
      await keyboardOf(
        NavBar.search(
          controller: input,
          hint: '',
          onChanged: (_) {},
          onBack: () {},
        ),
      ),
      ('TextInputType.text', true),
    );
    expect(
      await keyboardOf(SecretRow(label: '密码', controller: input, hint: '')),
      ('TextInputType.text', false),
    );
    expect(
      await keyboardOf(
        QtyRow(
          label: '坐布',
          note: '',
          limit: 1,
          unit: '件',
          value: 0,
          onChanged: (_) {},
        ),
      ),
      ('TextInputType.number', false),
    );
  });

  testWidgets('the hint is level with the label and goes away when typing', (
    tester,
  ) async {
    await tester.pumpComponents([
      AppField(label: '密码', controller: TextEditingController(), hint: '请输入'),
    ]);
    // 量的是字真正落在哪，不是格子
    double baseline(String text) {
      final box = tester.renderObject<RenderBox>(find.text(text));
      return box.localToGlobal(Offset.zero).dy +
          box.getDryBaseline(box.constraints, TextBaseline.alphabetic)!;
    }

    expect(baseline('请输入'), moreOrLessEquals(baseline('密码'), epsilon: 0.6));

    await tester.enterText(find.byType(EditableText), 'a');
    await tester.pump();
    expect(find.text('请输入'), findsNothing);
  });

  testWidgets('the message under a password row starts where its label does', (
    tester,
  ) async {
    await tester.pumpComponents([
      SecretRow(
        label: '新密码',
        controller: TextEditingController(),
        hint: '请输入',
        error: '密码太短',
      ),
    ]);
    expect(
      tester.getTopLeft(find.text('密码太短')).dx,
      tester.getTopLeft(find.text('新密码')).dx,
    );
  });

  testWidgets('a secret field hides what was typed', (tester) async {
    await tester.pumpComponents([
      AppField(
        label: '密码',
        controller: TextEditingController(text: 'abc'),
        hint: '请输入',
        secret: true,
      ),
    ]);
    expect(
      tester.widget<EditableText>(find.byType(EditableText)).obscureText,
      isTrue,
    );
  });

  testWidgets('tapping a tab reports its index', (tester) async {
    int? tapped;
    await tester.pumpComponents([
      AppTabBar(
        items: const [
          AppTab(icon: AppIcons.todo, label: '待办'),
          AppTab(icon: AppIcons.user, label: '我的'),
        ],
        selected: 0,
        onTap: (index) => tapped = index,
      ),
    ]);
    await tester.tap(find.text('我的'));
    expect(tapped, 1);
  });

  group('BrandScaffold', () {
    Future<void> pumpLogin(WidgetTester tester, {double keyboard = 0}) async {
      tester.usePhone();
      tester.view.viewInsets = FakeViewPadding(bottom: keyboard * 2);
      await tester.pumpWidget(
        MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: testTheme(),
          home: BrandScaffold(
            brand: '嗨趣',
            children: [
              AppField(
                label: '手机号',
                controller: TextEditingController(text: '138 0013 8000'),
                hint: '请输入',
                number: true,
              ),
              AppField(
                label: '密码',
                controller: TextEditingController(),
                hint: '请输入',
                secret: true,
              ),
              SheetButton(label: '登录', onPressed: () {}),
            ],
          ),
        ),
      );
      await tester.settleImages();
    }

    testWidgets('looks like the login drawing', (tester) async {
      await pumpLogin(tester);
      await expectShot(tester, find.byType(BrandScaffold), 'brand_scaffold');
    });

    testWidgets('the button stays above the keyboard', (tester) async {
      await pumpLogin(tester, keyboard: 320);
      expect(tester.takeException(), isNull);
      expect(
        tester.getBottomLeft(find.byType(SheetButton)).dy,
        lessThan(844 - 320),
      );
    });

    testWidgets('without children it is the plain brand page', (tester) async {
      tester.usePhone();
      await tester.pumpWidget(
        MaterialApp(
          theme: testTheme(),
          home: const BrandScaffold(brand: '嗨趣'),
        ),
      );
      expect(find.text('嗨趣'), findsOneWidget);
      final background = tester.widget<Scaffold>(find.byType(Scaffold));
      expect(background.backgroundColor, tokens.brand);
    });
  });
}
