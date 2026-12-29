import 'package:erp/design/theme.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// 测试里用的主题：和 App 一样，只是中文指到测试带的字体上。
ThemeData testTheme() {
  final theme = buildTheme();
  return theme.copyWith(
    textTheme: theme.textTheme.apply(
      fontFamily: 'Roboto',
      fontFamilyFallback: ['NotoSansSC'],
    ),
  );
}

extension Phone on WidgetTester {
  /// 屏幕设成设计稿的大小：390 × 844，两倍图，顶上留 54、底下留 24。
  void usePhone({double height = 844}) {
    view
      ..devicePixelRatio = 2
      ..physicalSize = Size(390 * 2, height * 2)
      ..padding = const FakeViewPadding(top: 54 * 2, bottom: 24 * 2)
      ..viewPadding = const FakeViewPadding(top: 54 * 2, bottom: 24 * 2);
    addTearDown(view.reset);
  }

  /// 把几个组件从上往下排开，高度刚好包住。
  Future<void> pumpComponents(
    List<Widget> children, {
    double height = 844,
  }) async {
    usePhone(height: height);
    await pumpWidget(
      MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: testTheme(),
        home: Scaffold(
          body: Align(
            alignment: Alignment.topCenter,
            child: RepaintBoundary(
              key: const ValueKey('components'),
              child: ColoredBox(
                color: buildTheme().scaffoldBackgroundColor,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: children,
                ),
              ),
            ),
          ),
        ),
      ),
    );
    await settleImages();
  }

  /// 图标是异步读进来的，等它们画上去再截图。
  Future<void> settleImages() async {
    await pump();
    if (find.byType(SvgPicture).evaluate().isNotEmpty) {
      await runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 60)),
      );
    }
    await pump();
  }
}

final components = find.byKey(const ValueKey('components'));

/// 按设计稿的两倍图截下来，和 test/goldens/ 里的基准比。
Future<void> expectShot(WidgetTester tester, Finder finder, String name) async {
  RenderObject? render = tester.renderObject(finder);
  while (render is! RenderRepaintBoundary) {
    render = render!.parent;
  }
  final boundary = render;
  final image = await tester.runAsync(() => boundary.toImage(pixelRatio: 2));
  await expectLater(
    image,
    matchesGoldenFile(Uri.base.resolve('test/goldens/$name.png')),
  );
  image!.dispose();
}
