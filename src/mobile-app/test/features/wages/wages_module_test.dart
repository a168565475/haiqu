import 'package:erp/design/components/components.dart';
import 'package:erp/features/wages/module.dart';
import 'package:erp/features/wages/wage_card_page.dart';
import 'package:erp/features/wages/wage_list_page.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/app.dart';
import '../../support/fake_adapter.dart';
import '../../support/open_page.dart';
import '../../support/todo.dart';
import '../../support/wages.dart';

void main() {
  test('the module knows its entry and its two targets', () {
    expect(wagesModule.entries.keys, ['workshop.wages']);
    expect(wagesModule.targets.keys, ['wage_approvals', 'wage']);
  });

  testWidgets('待办 and 工作台 lead to it, and one fewer waits afterwards', (
    tester,
  ) async {
    FakeReply waiting(int count) => todoReply(
      board: [board('工价待批', count, kind: 'wage_approvals')],
      sections: [
        section('工价待批', [
          row(
            '月亮椅',
            soft: '车缝',
            number: 'SC-2612-0147',
            sub: '李娜 12-28',
            side: '等你批',
            tone: 'action',
            target: {'kind': 'wage', 'id': 'w-0147'},
          ),
        ], count: count),
      ],
      badges: {'workshop.wages': count},
    );
    final server =
        signedInServer(
            who: person(
              roles: ['厂长'],
              workbench: [
                {
                  'key': 'workshop',
                  'title': '车间',
                  'entries': [
                    {'key': 'workshop.wages', 'title': '工价审批'},
                  ],
                },
              ],
            ),
          )
          ..replace(todo, waiting(5))
          ..on(wageInbox, inboxReply())
          ..on(wageCard, cardReply())
          ..on(wageApprove, decidedReply('APPROVED'));
    await tester.openApp(server);
    await tester.tap(find.text('工价待批').first);
    await tester.settle();
    expect(find.byType(WageListPage), findsOneWidget);
    await tester.goBack();

    await tester.tap(find.textContaining('月亮椅'));
    await tester.settle();
    expect(find.byType(WageCardPage), findsOneWidget);
    server
      ..replace(todo, waiting(4))
      ..replace(wageCard, cardReply(canDecide: false, standing: '已批准'));
    await tester.tap(find.text('批准'));
    await tester.settle();
    await tester.goBack();
    expect(tester.widget<BoardRow>(find.byType(BoardRow)).value, 4);

    await tester.tap(find.text('工作台'));
    await tester.settle();
    expect(tester.widget<KeyTile>(find.byType(KeyTile)).badge, 4);
    await tester.tap(find.text('工价审批'));
    await tester.settle();
    expect(find.byType(WageListPage), findsOneWidget);
  });
}
