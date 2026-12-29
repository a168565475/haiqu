import 'fake_adapter.dart';

/// 外发接口的假回应。名字、单号、数都用设计稿那一套编的。
const options = 'GET /api/v1/unified-outsourcing-orders/options/';
const orders = 'GET /api/v1/unified-outsourcing-orders/';
const printing = 'GET /api/v1/cut-piece-printing-orders/p-0147/';
const sewing = 'GET /api/v1/tube-outsourcing-orders/s-0158/';
const targets = 'GET /api/v1/cut-piece-printing-orders/p-0147/pickup-targets/';
const dispatch = 'POST /api/v1/tube-outsourcing-orders/s-0101/plan-dispatch/';

String pickupResult(String id) =>
    'GET /api/v1/cut-piece-printing-orders/pickup-result/$id/';

FakeReply dataReply(Object? data) => FakeReply(200, json: {'data': data});

final craftsReply = dataReply({
  'crafts': [
    {'id': 'c-spray', 'name': '喷塑', 'outsourcing_code': 'POWDER_COATING'},
    {'id': 'c-sew', 'name': '车缝', 'outsourcing_code': 'SEWING'},
    {'id': 'c-print', 'name': '丝印', 'outsourcing_code': 'SCREEN_PRINTING'},
  ],
  'factories': <Object>[],
});

Map<String, Object?> printingRow({
  String id = 'p-0147',
  String task = 'SC-2612-0147',
  String product = '月亮椅',
  String color = '墨绿',
  List<String> factories = const ['永兴丝印'],
  int sent = 1200,
  int received = 300,
  int transferred = 580,
  String due = '2026-12-26',
  int overdue = 3,
  String status = 'PROCESSING',
}) => {
  'id': id,
  'detail_access': 'CUT_PIECE_PRINTING',
  'craft': {
    'id': 'c-print',
    'name': '丝印',
    'outsourcing_code': 'SCREEN_PRINTING',
  },
  'production_task_number': task,
  'product': {'product_name': product, 'color_name': color},
  'factory_names': factories,
  'delivery_date': due,
  'overdue_days': overdue,
  'status': status,
  'plan_summary': {
    'bom_quantity': '1200',
    'dispatched_quantity': '$sent',
    'received_quantity': '$received',
    'transferred_quantity': '$transferred',
    'receivable_quantity': '${sent - received - transferred}',
    'quantity_totals': [
      {
        'unit': '件',
        'dispatched_quantity': '$sent',
        'received_quantity': '$received',
        'transferred_quantity': '$transferred',
        'receivable_quantity': '${sent - received - transferred}',
      },
    ],
  },
};

Map<String, Object?> sewingRow({
  String id = 's-0158',
  String task = 'SC-2612-0158',
  String product = '露营椅',
  String color = '卡其',
  List<String> factories = const ['顺发车缝', '陈师傅'],
  int planned = 2400,
  int received = 1800,
  String due = '2027-01-02',
  int overdue = 0,
  String status = 'PROCESSING',
}) => {
  'id': id,
  'detail_access': 'TUBE',
  'craft': {'id': 'c-sew', 'name': '车缝', 'outsourcing_code': 'SEWING'},
  'production_task_number': task,
  'product': {'product_name': product, 'color_name': color},
  'factory_names': factories,
  'delivery_date': due,
  'overdue_days': overdue,
  'status': status,
  'plan_summary': {
    'bom_quantity': '$planned',
    'dispatched_quantity': '2800',
    'received_quantity': '$received',
    'quantity_totals': <Object>[],
  },
};

FakeReply pageReply(
  List<Map<String, Object?>> rows, {
  int? total,
  int page = 1,
  int pages = 1,
}) => FakeReply(
  200,
  json: {
    'data': rows,
    'meta': {
      'page': page,
      'page_size': 20,
      'total': total ?? rows.length,
      'total_pages': pages,
    },
  },
);

/// 丝印单详情，照 `03` 左。
Map<String, Object?> printingDetail({
  bool canPickup = true,
  bool pickedUp = true,
  int overdue = 3,
}) => {
  'id': 'p-0147',
  'product_name': '月亮椅',
  'color': '墨绿',
  'task_number': 'SC-2612-0147',
  'craft_name': '丝印',
  'expected_return_date': '2026-12-26',
  'overdue_days': overdue,
  'status': 'PROCESSING',
  'lines': [
    for (final (name, sent, received, transferred) in [
      ('前幅', 300, 100, 200),
      ('后幅', 300, 100, 200),
      ('侧片', 600, 100, 180),
    ])
      {
        'part_name': name,
        'factory_name': '永兴丝印',
        'bom_quantity': '$sent',
        'dispatched_quantity': '$sent',
        'received_quantity': '$received',
        'transferred_quantity': '$transferred',
        'receivable_quantity': '${sent - received - transferred}',
      },
  ],
  'transferred_records': [
    if (pickedUp)
      for (final (date, quantities) in [
        ('2026-12-27', [200, 200, 180]),
        ('2026-12-24', [100, 200]),
      ])
        {
          'actual_dispatch_date': date,
          'actor_name': '张伟',
          'sewing_plan_number': 'CF-2612-0093',
          'lines': [
            for (final quantity in quantities)
              {'unit': '件', 'quantity': '$quantity', 'factory_name': '顺发车缝'},
          ],
        },
  ],
  'permissions': {'can_dispatch': false, 'can_pickup': canPickup},
};

/// 车缝单详情，照 `09`。[factories] 是四个部位各归哪一家。
Map<String, Object?> sewingDetail({
  List<String> factories = const ['顺发车缝', '顺发车缝', '陈师傅', '陈师傅'],
}) => {
  'id': 's-0158',
  'product_name': '露营椅',
  'color': '卡其',
  'task_number': 'SC-2612-0158',
  'craft_name': '车缝',
  'expected_return_date': '2027-01-02',
  'overdue_days': 0,
  'status': 'PROCESSING',
  'lines': [
    for (final (index, (name, received)) in [
      ('坐布', 600),
      ('靠背', 600),
      ('扶手套', 400),
      ('收纳袋', 200),
    ].indexed)
      {
        'part_name': name,
        'factory_name': factories[index],
        'bom_quantity': '600',
        // 发的是裁片，部位行里的已发、可收恒为 0。
        'dispatched_quantity': '0',
        'received_quantity': '$received',
        'receivable_quantity': '0',
      },
  ],
  'inputs': [
    for (final (name, parent, target, sent) in [
      ('面片', '坐布', '600', '600'),
      ('面片', '靠背', '600', '600'),
      ('套片', '扶手套', '1200', '1200'),
      ('袋身', '收纳袋', '600', '400'),
    ])
      <String, Object?>{
        'part_name': name,
        'parent_name': parent,
        'target_quantity': target,
        'dispatched_quantity': sent,
      },
  ],
  // 接口给的回货记录是旧的在前。
  'receipt_records': [
    for (final (date, total, lines) in [
      ('2026-12-25', 1000, [('坐布', 400), ('靠背', 400), ('扶手套', 200)]),
      (
        '2026-12-28',
        800,
        [('坐布', 200), ('靠背', 200), ('扶手套', 200), ('收纳袋', 200)],
      ),
    ])
      {
        'receipt_date': date,
        'total_received_quantity': '$total',
        'lines': [
          for (final (name, quantity) in lines)
            {'part_name': name, 'unit': '件', 'received_quantity': '$quantity'},
        ],
      },
  ],
  'dispatch_records': [
    for (final (date, who, kind, total) in [
      ('2026-12-24', '张伟', 'PROCESSOR', 300),
      ('2026-12-22', '张伟', 'PROCESSOR', 500),
      ('2026-12-20', '刘洋', 'PUBLIC_PIECE', 2000),
    ])
      {
        'actual_dispatch_date': date,
        'actor_name': who,
        'source_kind': kind,
        'total_quantity': '$total',
        'lines': [
          {
            'unit': '片',
            'quantity': '$total',
            if (kind == 'PROCESSOR')
              'processor_source': {'factory_id': 'f-1', 'factory_name': '永兴丝印'},
          },
        ],
      },
  ],
  'permissions': {'can_dispatch': false},
};

Map<String, Object?> pickupLine(
  String name,
  int pickable, {
  String parent = '',
  String factory = '永兴丝印',
}) => {
  'component_identity': 'c-$name$parent$factory',
  'print_order_line_id': 'l-$name$parent$factory',
  'part_name': name,
  'parent_name': parent,
  'unit': '件',
  'source_factory_id': 'f-$factory',
  'source_factory_name': factory,
  'pickable': pickable,
};

Map<String, Object?> pickupTarget({
  String? planId = 's-0101',
  String number = 'CF-2612-0101',
  String color = '卡其',
  List<String> factories = const ['顺发车缝'],
  bool merged = false,
  String reason = '',
  List<Map<String, Object?>>? lines,
}) {
  final rows =
      lines ??
      [
        pickupLine('坐布', 400),
        pickupLine('靠背', 400),
        pickupLine('扶手套', 280),
        pickupLine('收纳袋', 150),
      ];
  return {
    'plan_id': planId,
    'order_number': planId == null ? '' : number,
    'etag': planId == null ? '' : '"$planId-v3"',
    'merged': merged,
    'task_number': 'SC-2612-0158',
    'product_name': '露营椅',
    'color_name': color,
    'factory_names': factories,
    'available': reason.isEmpty,
    'reason': reason,
    'total': [for (final line in rows) line['pickable']! as int]
        .fold<int>(0, (sum, value) => sum + value),
    'lines': rows,
  };
}

FakeReply targetsReply(
  List<Map<String, Object?>> targets, {
  String today = '2026-12-29',
}) => dataReply({'today': today, 'targets': targets});

/// 设计稿 `02` 右的六张丝印单。
final drawnPrintingRows = [
  printingRow(),
  printingRow(
    id: 'p-0158',
    task: 'SC-2612-0158',
    product: '露营椅',
    color: '卡其',
    factories: ['永兴丝印', '宏达印花'],
    sent: 3000,
    received: 450,
    transferred: 1000,
    due: '2026-12-28',
    overdue: 1,
  ),
  printingRow(
    id: 'p-0152',
    task: 'SC-2612-0152',
    product: '折叠椅',
    color: '黑',
    factories: ['台州市路桥区永兴丝网印刷加工厂（二车间）'],
    sent: 2400,
    received: 400,
    transferred: 2000,
    due: '2026-12-30',
    overdue: 0,
  ),
  printingRow(
    id: 'p-0163',
    task: 'SC-2612-0163',
    color: '黑',
    sent: 1800,
    received: 1800,
    transferred: 0,
    due: '2026-12-31',
    overdue: 0,
  ),
  printingRow(
    id: 'p-0155',
    task: 'SC-2612-0155',
    product: '沙滩椅',
    color: '蓝白条',
    factories: ['宏达印花'],
    sent: 600,
    received: 0,
    transferred: 0,
    due: '2027-01-04',
    overdue: 0,
  ),
  printingRow(
    id: 'p-0161',
    task: 'SC-2612-0161',
    product: '折叠桌布套',
    color: '灰',
    factories: ['宏达印花'],
    sent: 800,
    received: 0,
    transferred: 0,
    due: '2027-01-06',
    overdue: 0,
  ),
];

/// 外发列表的服务器：丝印六张（两张超期），车缝四张（一张超期）；搜什么都回 0158 那两张。
Object drawnOrders(SentRequest request) {
  final query = request.query;
  if (query.containsKey('search')) {
    return pageReply([sewingRow(), drawnPrintingRows[1]]);
  }
  final overdue = query['overdue'] == 'true';
  return query['craft_id'] == 'c-print'
      ? pageReply(overdue ? drawnPrintingRows.sublist(0, 2) : drawnPrintingRows)
      : pageReply([sewingRow()], total: overdue ? 1 : 4);
}
