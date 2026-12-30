import 'dart:io';

import 'package:erp/features/outsourcing/order_by_id_page.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';

/// 只知道编号时（如助手带路），先看它是丝印单还是车缝单。
void main() {
  final asTube = sewingOf('p-0147');
  final refused = FakeReply(403, json: errorBody('没有权限'));

  testWidgets('a sewing order', (tester) async {
    final server = signedInServer()..on(sewing, dataReply(sewingDetail()));
    await tester.openOver(server, const OrderByIdPage('s-0158'));
    expect(find.byType(SewingOrderPage), findsOneWidget);
    expect(find.text('部位'), findsOneWidget);
  });

  testWidgets('a printing order', (tester) async {
    final server = signedInServer()
      ..on(
        asTube,
        dataReply({...printingDetail(), 'screen_print_pieces': true}),
      )
      ..on(printing, dataReply(printingDetail()));
    await tester.openOver(server, const OrderByIdPage('p-0147'));
    expect(find.byType(PrintingOrderPage), findsOneWidget);
    expect(find.text('裁片'), findsOneWidget);
  });

  testWidgets('any other kind is for the computer', (tester) async {
    final server = signedInServer()
      ..on(sewing, dataReply(sewingDetail(fromPieces: false)));
    await tester.openOver(server, const OrderByIdPage('s-0158'));
    expect(find.text('在电脑上办'), findsOneWidget);
    expect(find.byType(SewingOrderPage), findsNothing);
  });

  testWidgets('someone who may see printing orders only', (tester) async {
    final server = signedInServer()
      ..on(asTube, refused)
      ..on(printing, dataReply(printingDetail()));
    await tester.openOver(server, const OrderByIdPage('p-0147'));
    expect(find.byType(PrintingOrderPage), findsOneWidget);
  });

  testWidgets('neither, or no connection', (tester) async {
    final server = signedInServer()
      ..on(asTube, const SocketException('断网'))
      ..on(printing, refused);
    await tester.openOver(server, const OrderByIdPage('p-0147'));
    expect(find.text('没连上'), findsOneWidget);
    server.replace(
      asTube,
      dataReply({...printingDetail(), 'screen_print_pieces': true}),
    );
    server.replace(printing, dataReply(printingDetail()));
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.byType(PrintingOrderPage), findsOneWidget);
  });
}
