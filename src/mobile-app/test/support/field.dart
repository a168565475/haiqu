import 'fake_adapter.dart';
import 'outsourcing.dart';

/// 发料、回货的假回应。名字、单号、数都用设计稿 `14`–`16` 那一套编的。
const cutTargets =
    'GET /api/v1/tube-outsourcing-orders/s-0158/cut-dispatch-targets/';
const receiptTargets =
    'GET /api/v1/tube-outsourcing-orders/s-0158/receipt-targets/';
const cutDispatch =
    'POST /api/v1/tube-outsourcing-orders/s-0158/plan-dispatch/';
const receipt = 'POST /api/v1/tube-outsourcing-orders/s-0158/plan-receipt/';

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
        in (colors ?? {'卡其': drawnPieces}).entries.indexed)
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
        in (colors ?? {'卡其': drawnParts}).entries.indexed)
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
