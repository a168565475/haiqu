import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/pending_record.dart';
import 'package:erp/features/outsourcing/sewing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'fake_adapter.dart';
import 'open_page.dart';
import 'outsourcing.dart';
import 'pickup.dart';

/// 发料、回货的假回应。名字、单号、数都用设计稿 `14`–`16` 那一套编的。
String cutTargetsOf(String id) =>
    'GET /api/v1/tube-outsourcing-orders/$id/cut-dispatch-targets/';
String receiptTargetsOf(String id) =>
    'GET /api/v1/tube-outsourcing-orders/$id/receipt-targets/';
String cutDispatchOf(String id) =>
    'POST /api/v1/tube-outsourcing-orders/$id/plan-dispatch/';
String receiptOf(String id) =>
    'POST /api/v1/tube-outsourcing-orders/$id/plan-receipt/';

final cutTargets = cutTargetsOf('s-0158');
final receiptTargets = receiptTargetsOf('s-0158');
final cutDispatch = cutDispatchOf('s-0158');
final receipt = receiptOf('s-0158');

String requestResult(String id) =>
    'GET /api/v1/tube-outsourcing-orders/request-result/$id/';

/// 一种裁片：名字、属于哪个部位、可发多少。
typedef Piece = (String name, String parent, int limit);

/// 一个部位：名字、还差多少。
typedef Part = (String name, int remaining);

/// 稿 `14` 右的四种裁片。
const drawnPieces = <Piece>[
  ('面片', '坐布', 600),
  ('面片', '靠背', 600),
  ('套片', '扶手套', 1200),
  ('袋身', '收纳袋', 0),
];

/// 稿 `15` 的四个部位。
const drawnParts = <Part>[('坐布', 0), ('靠背', 0), ('扶手套', 200), ('收纳袋', 400)];

Map<String, Object?> _product(String plan, String color) => {
  'plan_id': plan,
  'order_id': plan,
  'etag': '"$plan-v3"',
  'product_name': '露营椅',
  'color_name': color,
};

/// 发料能发多少。不给 [colors] 就是一张单色的。
FakeReply cutTargetsReply({
  List<Piece> pieces = drawnPieces,
  Map<String, List<Piece>>? colors,
  List<String> factories = const ['顺发车缝', '陈师傅'],
  String today = '2026-12-30',
  String version = 'v3',
}) => dataReply({
  'today': today,
  'group': colors != null,
  'factory_names': factories,
  'products': [
    for (final (index, MapEntry(key: color, value: pieces))
        in (colors ?? {'卡其': pieces}).entries.indexed)
      {
        ..._product(colors == null ? 's-0158' : 's-${index + 1}', color),
        if (colors == null) 'etag': '"s-0158-$version"',
        'inputs': [
          for (final (name, parent, limit) in pieces)
            {
              'component_identity': 'c-$parent$name',
              'name': name,
              'parent_name': parent,
              'unit': '片',
              'target_quantity': limit,
              'dispatched_quantity': 0,
              'max_quantity': limit,
              'blocker': '',
            },
        ],
      },
  ],
});

const drawnWarehouses = [
  {
    'id': 'w-cloth',
    'name': '裁剪布面仓',
    'zones': [
      {'id': 'z-cloth', 'name': '默认'},
    ],
  },
  {
    'id': 'w-done',
    'name': '成品布面仓',
    'zones': [
      {'id': 'z-done', 'name': '默认'},
    ],
  },
];

/// 回货还差多少、能入哪些仓。不给 [colors] 就是一张单色的。
FakeReply receiptTargetsReply({
  List<Part> parts = drawnParts,
  Map<String, List<Part>>? colors,
  List<Map<String, Object?>> warehouses = drawnWarehouses,
  String? warehouse = 'w-done',
  String? zone = 'z-done',
  String today = '2026-12-30',
}) => dataReply({
  'today': today,
  'group': colors != null,
  'warehouses': warehouses,
  'default_warehouse_id': warehouse,
  'default_zone_id': zone,
  'products': [
    for (final (index, MapEntry(key: color, value: parts))
        in (colors ?? {'卡其': parts}).entries.indexed)
      {
        ..._product(colors == null ? 's-0158' : 's-${index + 1}', color),
        'lines': [
          for (final (name, remaining) in parts)
            {
              'order_line_id': 'l-$color$name',
              'name': name,
              'factory_name': '顺发车缝',
              'unit': '件',
              'plan_quantity': 600,
              'received_quantity': 600 - remaining,
              'remaining_quantity': remaining,
            },
        ],
      },
  ],
});

/// 稿 `16` 的四个颜色。
final drawnShades = [
  for (final (index, (color, done)) in [
    ('卡其', 1000),
    ('墨绿', 500),
    ('黑', 0),
    ('灰', 0),
  ].indexed)
    shade('s-${index + 1}', color, done, 1000, due: '2027-01-05'),
];

/// 稿 `16` 右的各色还差多少。
const drawnColorParts = <String, List<Part>>{
  '卡其': [('坐布', 0), ('靠背', 0)],
  '墨绿': [('坐布', 250), ('靠背', 250)],
  '黑': [('坐布', 500), ('靠背', 500)],
  '灰': [('坐布', 500), ('靠背', 500)],
};

/// 发料、回货那两页在测试里怎么开、怎么填。看的和登记拉货一样，用 [PickupTester]。
extension FieldTester on WidgetTester {
  /// 打开一张单色的车缝单，什么都能办。
  Future<FakeAdapter> openSewing({
    bool canDispatchCut = true,
    bool canReceive = true,
    PendingRecord? pending,
  }) async {
    final server = signedInServer()
      ..on(
        sewing,
        dataReply(
          sewingDetail(canDispatchCut: canDispatchCut, canReceive: canReceive),
        ),
      );
    await openOver(
      server,
      const SewingOrderPage('s-0158'),
      stored: storedRecord(pending),
    );
    return server;
  }

  /// 打开稿 `16` 的四色合单。
  Future<FakeAdapter> openMerged() async {
    final server = signedInServer()
      ..onShades(
        drawnShades,
        task: 'SC-2612-0171',
        doable: {for (final shade in drawnShades) shade.id},
      );
    await openOver(server, const SewingOrderPage('s-1'));
    return server;
  }

  /// 按底下的“发料”或“回货”。
  Future<void> pressButton(String button) async {
    await tap(find.widgetWithText(PrimaryButton, button));
    await settle();
  }

  /// 单色的登记发料，能发多少由 [reply] 说。
  Future<FakeAdapter> openCutDispatch([Object? reply]) async {
    final server = await openSewing();
    server.on(cutTargets, reply ?? cutTargetsReply());
    await pressButton('发料');
    return server;
  }

  /// 单色的登记回货。
  Future<FakeAdapter> openReceipt([Object? reply]) async {
    final server = await openSewing();
    server.on(receiptTargets, reply ?? receiptTargetsReply());
    await pressButton('回货');
    return server;
  }

  Finder boxAt(int index) => find.descendant(
    of: find.byType(QtyRow).at(index),
    matching: find.byType(EditableText),
  );

  /// 第几行填多少，从 0 数。裁片会重名，所以按行填。
  Future<void> fillAt(Map<int, int> quantities) async {
    for (final MapEntry(:key, :value) in quantities.entries) {
      await enterText(boxAt(key), '$value');
    }
    await pump();
  }

  List<int> get filled => [
    for (final row in widgetList<QtyRow>(find.byType(QtyRow))) row.value,
  ];

  /// 点开写着 [label] 的那一行。
  Future<void> open(String label) async {
    await tap(find.text(label));
    await settle();
  }

  AppDialog get dialog => widget<AppDialog>(find.byType(AppDialog));

  /// 成功页、整单页上的几行字。
  Map<String, String> get values => {
    for (final row in widgetList<KvRow>(find.byType(KvRow)))
      row.label: [for (final part in row.value!) part.text].join(' '),
  };
}
