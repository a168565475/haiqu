import 'dart:io';

import 'package:erp/core/clock.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/features/assistant/history_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/assistant.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/outsourcing.dart';
import '../../support/phone.dart';

void main() {
  Future<FakeAdapter> open(WidgetTester tester, Object reply) async {
    final server = signedInServer()..on(conversations, reply);
    await tester.openOver(
      server,
      const HistoryPage(),
      overrides: [
        clockProvider.overrideWithValue(() => DateTime(2026, 12, 30, 10, 30)),
      ],
    );
    return server;
  }

  final drawn = dataReply([
    for (final (index, (title, at)) in [
      ('0147 现在到哪了', DateTime(2026, 12, 30, 10, 12)),
      ('这周到期的外发单', DateTime(2026, 12, 30, 9, 40)),
      ('有什么要我批的', DateTime(2026, 12, 29, 18)),
      ('月亮椅车缝工价多少', DateTime(2026, 12, 29, 0, 1)),
      ('永兴丝印还有几张没回', DateTime(2026, 12, 27, 15)),
      ('折叠椅管材到了没有', DateTime(2026, 12, 26, 8)),
    ].indexed)
      conversationJson('c-$index', title, at),
  ]);

  testWidgets('looks like the drawing', (tester) async {
    await open(tester, drawn);
    await tester.settleImages();
    await expectShot(tester, find.byType(HistoryPage), 'page_chat_history');
  });

  testWidgets('today by the clock, yesterday, then the date', (tester) async {
    await open(tester, drawn);
    expect(
      [
        for (final row in tester.widgetList<ListRow>(find.byType(ListRow)))
          (row.title, row.side),
      ],
      [
        ('0147 现在到哪了', '10:12'),
        ('这周到期的外发单', '09:40'),
        ('有什么要我批的', '昨天'),
        ('月亮椅车缝工价多少', '昨天'),
        ('永兴丝印还有几张没回', '12-27'),
        ('折叠椅管材到了没有', '12-26'),
      ],
    );
  });

  testWidgets('with none it says so', (tester) async {
    await open(tester, dataReply(<Object>[]));
    expect(find.text('没有以前的对话'), findsOneWidget);
  });

  testWidgets('without a connection it says so and can try again', (
    tester,
  ) async {
    final server = await open(tester, const SocketException('断网'));
    expect(find.text('没连上'), findsOneWidget);
    server.replace(conversations, drawn);
    await tester.tap(find.text('再试一次'));
    await tester.settle();
    expect(find.byType(ListRow), findsNWidgets(6));
  });
}
