import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/features/outsourcing/outsourcing_api.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_adapter.dart';
import '../../support/outsourcing.dart';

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

  test('only printing and sewing crafts are kept, printing first', () async {
    server.on(options, craftsReply);
    final crafts = await fetchCrafts(api);
    expect(
      [for (final craft in crafts) (craft.id, craft.name, craft.code)],
      [('c-print', '丝印', printingCode), ('c-sew', '车缝', sewingCode)],
    );
  });

  test(
    'the list asks for open orders by due date, and adds overdue when told',
    () async {
      server.on(orders, pageReply([]));
      await fetchOrders(api, craftId: 'c-print');
      expect(server.last(orders).query, {
        'open_only': 'true',
        'ordering': 'delivery_date',
        'craft_id': 'c-print',
        'page': '1',
      });
      await fetchOrders(api, craftId: 'c-print', overdue: true, page: 2);
      expect(server.last(orders).query, {
        'open_only': 'true',
        'ordering': 'delivery_date',
        'craft_id': 'c-print',
        'overdue': 'true',
        'page': '2',
      });
    },
  );

  test('a search drops the craft and the open filter', () async {
    server.on(orders, pageReply([]));
    await fetchOrders(api, craftId: 'c-print', search: '0158', overdue: true);
    expect(server.last(orders).query, {
      'search': '0158',
      'ordering': 'delivery_date',
      'page': '1',
    });
  });

  test('a page knows its total and whether there is more', () async {
    server
      ..on(orders, pageReply([printingRow()], total: 23, pages: 2))
      ..on(orders, pageReply([printingRow()], total: 23, page: 2, pages: 2));
    final first = await fetchOrders(api);
    expect((first.total, first.hasMore), (23, true));
    final second = await fetchOrders(api, page: 2);
    expect((second.total, second.hasMore), (23, false));
  });

  Future<OrderRow> only(Map<String, Object?> json) async {
    server.replace(orders, pageReply([json]));
    return (await fetchOrders(api)).rows.single;
  }

  test(
    'a printing row counts what was taken away as returned: 880 of 1200',
    () async {
      final row = await only(printingRow());
      expect((row.done, row.outOf), (880, 1200));
      expect((row.productName, row.colorName), ('月亮椅', '墨绿'));
      expect(row.taskNumber, 'SC-2612-0147');
      expect(row.factoryNames, ['永兴丝印']);
      expect((row.craftCode, row.craftName), (printingCode, '丝印'));
      expect((row.id, row.access), ('p-0147', 'CUT_PIECE_PRINTING'));
      expect((row.dueDate, row.overdueDays), (DateTime(2026, 12, 26), 3));
      expect((row.printing, row.ended), (true, false));
    },
  );

  test('a sewing row is returned of planned: 1800 of 2400', () async {
    final row = await only(sewingRow());
    expect((row.done, row.outOf), (1800, 2400));
    expect((row.printing, row.access), (false, 'TUBE'));
  });

  test('completed and cancelled orders have ended', () async {
    for (final (status, ended) in [
      ('PENDING_DISPATCH', false),
      ('PROCESSING', false),
      ('COMPLETED', true),
      ('CANCELLED', true),
    ]) {
      expect((await only(printingRow(status: status))).ended, ended);
    }
  });

  test('a merged row in several units adds the units up', () async {
    final row = await only({
      ...printingRow(),
      // 合单里单位不一样时，总数是空的，只有分单位的。
      'plan_summary': {
        'dispatched_quantity': null,
        'received_quantity': null,
        'quantity_totals': [
          {
            'unit': '件',
            'dispatched_quantity': '600',
            'received_quantity': '100',
            'transferred_quantity': '200',
          },
          {
            'unit': '套',
            'dispatched_quantity': '50',
            'received_quantity': '0',
            'transferred_quantity': '10',
          },
        ],
      },
    });
    expect((row.done, row.outOf), (310, 650));
  });

  group('several colours merged into one order', () {
    test('a row is named by the product and how many colours', () async {
      final row = await only(mergedRow(sewingRow(), sewingShades));
      expect((row.productName, row.colorName), ('露营椅', '3 色'));
      // 数本来就是整单的。
      expect((row.done, row.outOf), (1800, 2400));
    });

    test('different products read as the first one and how many', () async {
      final row = await only(
        mergedRow(sewingRow(), [
          ...sewingShades,
          shade('s-4', '灰', 0, 10, product: '折叠桌布套'),
        ]),
      );
      expect((row.productName, row.colorName), ('露营椅', '等 4 款'));
    });

    test('an order of one product keeps its colour', () async {
      final row = await only({
        ...sewingRow(),
        'product_count': 1,
        'sewing_products': <Object>[],
      });
      expect((row.productName, row.colorName), ('露营椅', '卡其'));
    });

    WholeOrder<SewingOrder> whole(List<Shade> shades) => WholeOrder([
      for (final shade in shades)
        SewingOrder.fromJson(
          jsonDecode(jsonEncode(shadeDetail(shade, shades)))
              as Map<String, dynamic>,
        ),
    ]);

    test('the whole adds its colours up', () {
      final order = whole(sewingShades);
      expect(order.merged, isTrue);
      expect((order.head.done, order.head.outOf), (2400, 4400));
      expect(order.missing, 2000);
      expect((order.head.productName, order.head.colorName), ('露营椅', '3 色'));
      expect(order.head.taskNumber, 'SC-2612-0158');
      expect(order.head.factoryNames, ['顺发车缝', '陈师傅']);
    });

    test('its due date is the earliest of the colours still open', () {
      final open = whole(sewingShades).head;
      expect((open.dueDate, open.overdueDays), (DateTime(2026, 12, 28), 1));

      final late = whole([
        sewingShades[0],
        shade('s-2', '军绿', 1200, 1200, due: '2026-12-28', status: 'COMPLETED'),
        sewingShades[2],
      ]).head;
      expect((late.dueDate, late.overdueDays), (DateTime(2027, 1, 2), 0));
      expect(late.ended, isFalse);
    });

    test('it has ended when every colour has', () {
      Shade ended(String id, String status) =>
          shade(id, id, 1, 1, status: status);
      final done = whole([ended('a', 'COMPLETED'), ended('b', 'CANCELLED')]);
      expect((done.head.ended, done.head.cancelled), (true, false));
      final gone = whole([ended('a', 'CANCELLED'), ended('b', 'CANCELLED')]);
      expect(gone.head.cancelled, isTrue);
    });

    test('one order alone is itself', () async {
      server.replace(sewing, dataReply(sewingDetail()));
      final only = await fetchSewingOrder(api, 's-0158');
      final order = WholeOrder([only]);
      expect(order.merged, isFalse);
      expect(order.head, same(only.head));
      expect(order.missing, 600);
    });
  });

  test('a row and the head behind it say the same', () async {
    server.on(printing, dataReply(printingDetail()));
    final row = await only(printingRow());
    final head = (await fetchPrintingOrder(api, 'p-0147')).head;
    for (final read in <Object? Function(OrderRow)>[
      (order) => order.productName,
      (order) => order.colorName,
      (order) => order.taskNumber,
      (order) => order.factoryNames.join('、'),
      (order) => (order.done, order.outOf),
      (order) => (order.dueDate, order.overdueDays, order.status),
    ]) {
      expect(read(row), read(head));
    }
  });

  test('a row done entirely in house has no factory', () async {
    final row = await only(sewingRow(factories: []));
    expect(row.factoryNames, isEmpty);
    final blank = await only(sewingRow(factories: ['', '顺发车缝']));
    expect(blank.factoryNames, ['顺发车缝']);
  });

  test('an order without a due date has none', () async {
    final row = await only({...printingRow(), 'delivery_date': null});
    expect(row.dueDate, isNull);
  });

  group('丝印单', () {
    test('has its head, pieces and pickups', () async {
      server.on(printing, dataReply(printingDetail()));
      final order = await fetchPrintingOrder(api, 'p-0147');
      expect((order.head.done, order.head.outOf), (880, 1200));
      expect((order.head.productName, order.head.colorName), ('月亮椅', '墨绿'));
      expect(order.head.taskNumber, 'SC-2612-0147');
      expect(order.head.factoryNames, ['永兴丝印']);
      expect((order.head.overdueDays, order.missing), (3, 320));
      expect(
        [
          for (final piece in order.pieces)
            (piece.name, piece.sent, piece.returned, piece.missing),
        ],
        [('前幅', 300, 300, 0), ('后幅', 300, 300, 0), ('侧片', 600, 280, 320)],
      );
      expect(
        [
          for (final record in order.pickups)
            (record.title, record.sub, record.number, record.date),
        ],
        [
          ('拉走 580 件', '张伟　送到顺发车缝', 'CF-2612-0093', DateTime(2026, 12, 27)),
          ('拉走 300 件', '张伟　送到顺发车缝', 'CF-2612-0093', DateTime(2026, 12, 24)),
        ],
      );
    });

    test('says whether this person may pick up', () async {
      server
        ..on(printing, dataReply(printingDetail(canPickup: true)))
        ..on(printing, dataReply(printingDetail(canPickup: false)))
        ..on(printing, dataReply({...printingDetail(), 'permissions': {}}));
      expect((await fetchPrintingOrder(api, 'p-0147')).canPickup, isTrue);
      expect((await fetchPrintingOrder(api, 'p-0147')).canPickup, isFalse);
      expect((await fetchPrintingOrder(api, 'p-0147')).canPickup, isFalse);
    });
  });

  group('车缝单', () {
    Future<SewingOrder> open([Map<String, Object?>? json]) {
      server.replace(sewing, dataReply(json ?? sewingDetail()));
      return fetchSewingOrder(api, 's-0158');
    }

    test('has its head, parts and pieces', () async {
      final order = await open();
      expect((order.head.done, order.head.outOf), (1800, 2400));
      expect(order.missing, 600);
      expect(order.head.factoryNames, ['顺发车缝', '陈师傅']);
      expect(
        [
          for (final part in order.parts)
            (part.name, part.planned, part.returned, part.missing),
        ],
        [
          ('坐布', 600, 600, 0),
          ('靠背', 600, 600, 0),
          ('扶手套', 600, 400, 200),
          ('收纳袋', 600, 200, 400),
        ],
      );
      expect(
        [
          for (final piece in order.pieces)
            (piece.name, piece.sub, piece.planned, piece.sent),
        ],
        [
          ('面片', '坐布', 600, 600),
          ('面片', '靠背', 600, 600),
          ('套片', '扶手套', 1200, 1200),
          ('袋身', '收纳袋', 600, 400),
        ],
      );
    });

    test(
      'shows the factory under a part only when there is more than one',
      () async {
        final several = await open();
        expect(
          [for (final part in several.parts) part.sub],
          ['顺发车缝', '顺发车缝', '陈师傅', '陈师傅'],
        );
        final one = await open(sewingDetail(factories: List.filled(4, '顺发车缝')));
        expect([for (final part in one.parts) part.sub], ['', '', '', '']);
      },
    );

    test('more returned than planned is not short', () async {
      final json = sewingDetail();
      final lines = json['lines']! as List<Map<String, Object?>>;
      lines.first['received_quantity'] = '610';
      final order = await open(json);
      expect(order.parts.first.missing, 0);
      expect(order.missing, 600);
    });

    test('a piece nothing was sent of counts as 0', () async {
      final json = sewingDetail();
      final inputs = json['inputs']! as List<Map<String, Object?>>;
      inputs.last['dispatched_quantity'] = null;
      expect((await open(json)).pieces.last.sent, 0);
    });

    test('receipts come newest first, with what each part returned', () async {
      final order = await open();
      expect(
        [
          for (final record in order.receipts)
            (record.title, record.sub, record.date),
        ],
        [
          ('回货 800 件', '坐布 200　靠背 200　扶手套 200　收纳袋 200', DateTime(2026, 12, 28)),
          ('回货 1000 件', '坐布 400　靠背 400　扶手套 200', DateTime(2026, 12, 25)),
        ],
      );
    });

    test('a dispatch record from the printer reads 从永兴丝印拉来', () async {
      final order = await open();
      expect(
        [for (final record in order.dispatches) (record.title, record.sub)],
        [
          ('发出 300 片', '张伟　从永兴丝印拉来'),
          ('发出 500 片', '张伟　从永兴丝印拉来'),
          ('发出 2000 片', '刘洋　仓库发出'),
        ],
      );
    });

    test('a dispatch straight from the workshop reads 车间直发', () async {
      final json = sewingDetail();
      final records = json['dispatch_records']! as List<Map<String, Object?>>;
      for (final (index, kind) in ['CUTTING', 'SEWING'].indexed) {
        records[index]['source_kind'] = kind;
      }
      final order = await open(json);
      expect(order.dispatches[0].sub, '张伟　车间直发');
      expect(order.dispatches[1].sub, '张伟　车间直发');
    });
  });

  group('登记拉货', () {
    final draft = PickupDraft(
      requestId: 'r-1',
      planId: 's-0101',
      etag: '"s-0101-v3"',
      merged: false,
      date: DateTime(2026, 12, 9),
      remark: '少一包',
      quantities: {'c-1': 400, 'c-2': 200},
      printLineIds: {'c-1': 'l-1', 'c-2': 'l-2'},
    );
    const inputs = [
      {
        'component_identity': 'c-1',
        'quantity': 400,
        'print_order_line_id': 'l-1',
      },
      {
        'component_identity': 'c-2',
        'quantity': 200,
        'print_order_line_id': 'l-2',
      },
    ];

    test('the targets say where to and how much', () async {
      server.on(
        targets,
        targetsReply([
          pickupTarget(),
          pickupTarget(planId: null, color: '黑', reason: '还没有车缝单', lines: []),
        ]),
      );
      final answer = await fetchPickupTargets(api, 'p-0147');
      expect(answer.today, DateTime(2026, 12, 29));
      final [open, closed] = answer.targets;
      expect(
        (open.planId, open.orderNumber, open.etag, open.merged),
        ('s-0101', 'CF-2612-0101', '"s-0101-v3"', false),
      );
      expect(
        (open.productName, open.colorName, open.taskNumber),
        ('露营椅', '卡其', 'SC-2612-0158'),
      );
      expect((open.available, open.total), (true, 1230));
      expect(open.factoryNames, ['顺发车缝']);
      final line = open.lines.first;
      expect((line.name, line.unit, line.pickable), ('坐布', '件', 400));
      expect((line.componentId, line.printLineId), ('c-坐布永兴丝印', 'l-坐布永兴丝印'));
      expect(
        (line.sourceFactoryId, line.sourceFactoryName),
        ('f-永兴丝印', '永兴丝印'),
      );
      expect(
        (closed.planId, closed.available, closed.reason),
        (null, false, '还没有车缝单'),
      );
    });

    test('two pieces of the same name get their part in front', () async {
      server.on(
        targets,
        targetsReply([
          pickupTarget(
            lines: [
              pickupLine('面片', 1, parent: '坐布'),
              pickupLine('面片', 2, parent: '靠背'),
              pickupLine('袋身', 3, parent: '收纳袋'),
            ],
          ),
        ]),
      );
      final target = (await fetchPickupTargets(api, 'p-0147')).targets.single;
      expect(
        [for (final line in target.lines) target.nameOf(line)],
        ['坐布 面片', '靠背 面片', '袋身'],
      );
    });

    test('toBody for a single order and for a merged one', () {
      expect(draft.toBody(), {
        'client_request_id': 'r-1',
        'actual_dispatch_date': '2026-12-09',
        'remark': '少一包',
        'source_kind': 'PROCESSOR',
        'inputs': inputs,
      });
      final merged = PickupDraft.fromJson({...draft.toJson(), 'merged': true});
      expect(merged.toBody(), {
        'client_request_id': 'r-1',
        'actual_dispatch_date': '2026-12-09',
        'remark': '少一包',
        'products': [
          {
            'plan_id': 's-0101',
            'batches': [
              {'source_kind': 'PROCESSOR', 'inputs': inputs},
            ],
          },
        ],
      });
    });

    test('a draft survives toJson and fromJson', () {
      final read = PickupDraft.fromJson(
        jsonDecode(jsonEncode(draft.toJson())) as Map<String, dynamic>,
      );
      expect(read.toJson(), draft.toJson());
      expect(read.toBody(), draft.toBody());
      expect((read.etag, read.planId), (draft.etag, draft.planId));
    });

    test('submitPickup posts to the sewing order with If-Match', () async {
      server.on(dispatch, dataReply({}));
      await submitPickup(api, draft);
      final sent = server.last(dispatch);
      expect(sent.headers['If-Match'], '"s-0101-v3"');
      expect(sent.body, draft.toBody());
    });

    test('fetchPickupResult asks for that very request', () async {
      server
        ..on(pickupResult('r-1'), dataReply({'registered': true}))
        ..on(pickupResult('r-2'), dataReply({'registered': false}));
      expect(await fetchPickupResult(api, 'r-1'), isTrue);
      expect(await fetchPickupResult(api, 'r-2'), isFalse);
    });
  });
}
