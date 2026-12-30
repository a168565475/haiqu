import 'package:erp/features/outsourcing/list_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/field.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/pickup.dart';

/// 小屏手机（360 宽）加上系统字放到最大，哪一屏都不能撑破。
void main() {
  void smallPhone(WidgetTester tester) {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    tester.view.physicalSize = const Size(360 * 2, 640 * 2);
  }

  testWidgets('the list', (tester) async {
    final server = signedInServer()
      ..on(options, craftsReply)
      ..on(orders, drawnOrders);
    await tester.openOver(server, const OutsourcingListPage());
    smallPhone(tester);
    await tester.settle();
    expect(tester.takeException(), isNull);
  });

  testWidgets('车缝单', (tester) async {
    final server = signedInServer()..on(sewing, dataReply(sewingDetail()));
    await tester.openOver(server, const SewingOrderPage('s-0158'));
    smallPhone(tester);
    await tester.settle();
    expect(tester.takeException(), isNull);
  });

  testWidgets('丝印单, the form, the sheets, the dialog and the done page', (
    tester,
  ) async {
    final server = await tester.openPickup(drawnTargets);
    smallPhone(tester);
    await tester.settle();
    expect(tester.takeException(), isNull);
    await tester.choose('卡其');
    await tester.fill({'坐布': 400});
    expect(tester.takeException(), isNull);

    server
      ..on(dispatch, const FakeReply(502, html: '忙'))
      ..on(dispatch, FakeReply(409, json: errorBody('“坐布”只剩 180 件可拉。' * 4)))
      ..on(dispatch, dataReply({}));
    await tester.submit(); // 没收到结果
    expect(tester.note, isNotNull);
    expect(tester.takeException(), isNull);
    final body = server.last(dispatch).body! as Map<String, dynamic>;
    server.on(
      pickupResult(body['client_request_id'] as String),
      dataReply({'registered': false}),
    );
    await tester.submit(); // 没登记上
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('知道了'));
    await tester.settle();
    await tester.submit(); // 登记成功
    expect(find.text('已登记'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('完成'));
    await tester.settle();
    expect(find.text('丝印单'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('登记发料, 登记回货 of several colours, the question and the done '
      'page', (tester) async {
    final server = await tester.openMerged();
    smallPhone(tester);
    await tester.settle();
    expect(tester.takeException(), isNull);

    server.on(
      cutTargetsOf('s-1'),
      cutTargetsReply(
        factories: ['台州市路桥区永兴丝网印刷加工厂（二车间）', '顺发车缝'],
        colors: {'卡其': drawnPieces, '墨绿': drawnPieces},
      ),
    );
    await tester.pressButton('发料');
    expect(tester.takeException(), isNull);
    await tester.goBack();

    server
      ..on(
        receiptTargetsOf('s-1'),
        receiptTargetsReply(colors: drawnColorParts),
      )
      ..on(receiptOf('s-1'), dataReply({}));
    await tester.pressButton('回货');
    await tester.fillAt({0: 9999999, 1: 9, 2: 999, 3: 999});
    expect(tester.takeException(), isNull);
    await tester.submit();
    expect(tester.dialog.title, '比还差的多');
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('照这个登记'));
    await tester.settle();
    expect(find.text('已登记'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
