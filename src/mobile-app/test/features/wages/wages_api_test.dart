import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/features/wages/wages_api.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_adapter.dart';
import '../../support/wages.dart';

void main() {
  late FakeAdapter server;
  late ApiClient api;

  setUp(() {
    server = FakeAdapter();
    api = ApiClient(
      baseUrl: 'http://127.0.0.1:8080',
      cookieJar: CookieJar(),
      adapter: server,
    );
  });

  test('the wages waiting for me', () async {
    server.on(wageInbox, inboxReply());
    final rows = await fetchWageInbox(api);
    expect(rows.length, 5);
    final row = rows[2];
    expect(
      (row.id, row.productName, row.workshopName, row.taskNumber),
      ('w-0152', '折叠椅', '金工', 'SC-2612-0152'),
    );
    expect(
      (row.submittedBy, row.submittedOn, row.perPiece, row.isChange),
      ('周涛', DateTime(2026, 12, 29), '6.20', true),
    );
    expect(rows.first.isChange, isFalse);
  });

  test('one wage as it is to be shown', () async {
    server.on(
      wageCard,
      cardReply(
        remark: '按上次的价',
        events: [
          wageEvent('王强', '退回', '2026-12-29', comment: '合袋的价高了'),
          submitted,
        ],
      ),
    );
    final card = await fetchWageCard(api, 'w-0147');
    expect((card.id, card.etag), ('w-0147', '"w-0147-v1"'));
    expect((card.canDecide, card.standing), (true, ''));
    expect((card.productName, card.workshopName), ('月亮椅', '车缝'));
    expect((card.taskNumber, card.remark), ('SC-2612-0147', '按上次的价'));
    expect(
      (card.submittedBy, card.submittedOn),
      ('李娜', DateTime(2026, 12, 28)),
    );
    expect((card.perPiece, card.wholeOrder), ('4.65', '5580'));
    final [_, _, twice, changed, ...] = card.lines;
    expect(
      (twice.name, twice.note, twice.price, twice.unitPrice, twice.times),
      ('车侧片', '侧片', '1.20', '0.60', 2),
    );
    expect((twice.previousPrice, changed.previousPrice), (null, '0.50'));
    expect(
      [
        for (final event in card.events)
          (event.actor, event.action, event.on, event.comment),
      ],
      [
        ('王强', '退回', DateTime(2026, 12, 29), '合袋的价高了'),
        ('李娜', '提交', DateTime(2026, 12, 28), ''),
      ],
    );
  });

  test('a whole that cannot be worked out has none', () async {
    server.on(wageCard, cardReply(orderTotal: null));
    expect((await fetchWageCard(api, 'w-0147')).wholeOrder, isNull);
  });

  test('approving sends nothing but the version it was seen at', () async {
    server
      ..on(wageCard, cardReply())
      ..on(wageApprove, decidedReply('PENDING_FINAL'))
      ..on(wageApprove, decidedReply('APPROVED'));
    final card = await fetchWageCard(api, 'w-0147');
    // 厂长批过，还要总经理再批。
    expect(await approveWage(api, card), isTrue);
    final sent = server.last(wageApprove);
    expect(sent.headers['If-Match'], '"w-0147-v1"');
    expect(sent.body, <String, dynamic>{});
    expect(await approveWage(api, card), isFalse);
  });

  test('returning sends the reason', () async {
    server
      ..on(wageCard, cardReply())
      ..on(wageReturn, decidedReply('RETURNED'));
    await returnWage(api, await fetchWageCard(api, 'w-0147'), '合袋的价高了');
    final sent = server.last(wageReturn);
    expect(sent.headers['If-Match'], '"w-0147-v1"');
    expect(sent.body, {'comment': '合袋的价高了'});
  });
}
