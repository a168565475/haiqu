import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';

/// 仓管：没有“查看外发单”，从仓库那条路看车缝单。
void main() {
  Future<FakeAdapter> open(WidgetTester tester, {String? scope}) async {
    final server =
        signedInServer(
            who: person(
              roles: ['仓管'],
              workbench: [
                {
                  'key': 'outsourcing',
                  'title': '外发',
                  'entries': [
                    {
                      'key': 'outsourcing.sewing',
                      'title': '车缝',
                      'scope': ?scope,
                    },
                  ],
                },
              ],
            ),
          )
          ..on(options, craftsReply)
          ..on(orders, drawnOrders)
          ..on(sewing, dataReply(sewingDetail()));
    await tester.openApp(server);
    await tester.tap(find.text('工作台'));
    await tester.settle();
    await tester.tap(find.text('车缝'));
    await tester.settle();
    return server;
  }

  Set<String?> scopes(FakeAdapter server) => {
    for (final request in server.sent)
      if (request.path.contains('outsourcing-orders'))
        request.query['warehouse_stage'],
  };

  testWidgets('everything is asked the warehouse way, and only 车缝 is listed', (
    tester,
  ) async {
    final server = await open(tester, scope: 'warehouse');
    final tabs = tester.widget<SubTabs>(find.byType(SubTabs));
    expect([for (final tab in tabs.items) tab.title], ['车缝']);

    await tester.tap(find.byType(OrderTicket));
    await tester.settle();
    expect(find.byType(SewingOrderPage), findsOneWidget);
    await tester.goBack();

    await tester.tap(
      find.byWidgetPredicate(
        (widget) => widget is AppIcon && widget.name == AppIcons.search,
      ),
    );
    await tester.settle();
    await tester.enterText(find.byType(EditableText), '0158');
    await tester.settle();
    await tester.pump(const Duration(seconds: 1));
    await tester.settle();
    expect(server.last(orders).query['search'], '0158');
    // 搜到的丝印单他打不开，不列。
    expect(find.byType(OrderTicket), findsOneWidget);
    expect(scopes(server), {'all'});
  });

  testWidgets('someone who may view orders is not sent that way', (
    tester,
  ) async {
    final server = await open(tester);
    await tester.tap(find.byType(OrderTicket).first);
    await tester.settle();
    expect(scopes(server), {null});
  });
}
