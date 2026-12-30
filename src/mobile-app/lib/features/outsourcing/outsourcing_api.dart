import '../../core/api_client.dart';
import '../../core/api_error.dart';
import 'strings.dart';

const printingCode = 'SCREEN_PRINTING', sewingCode = 'SEWING';

const _orders = '/api/v1/unified-outsourcing-orders/';
const _printing = '/api/v1/cut-piece-printing-orders/';
const _sewing = '/api/v1/tube-outsourcing-orders/';

/// 去向里的 `access` 是它的打开丝印单，别的打开车缝单。
const printingAccess = 'CUT_PIECE_PRINTING';

const _completed = 'COMPLETED', _cancelled = 'CANCELLED';

typedef Json = Map<String, dynamic>;

class Craft {
  const Craft({required this.id, required this.name, required this.code});

  final String id;
  final String name;
  final String code;
}

/// 几个颜色合成一张的单（合单）里的一款。
class OrderColor {
  OrderColor({required this.id, required this.product, required this.color});

  factory OrderColor.fromJson(Json json) => OrderColor(
    id: json['id'] as String,
    product: json['product_name'] as String? ?? '',
    color: json['color_name'] as String? ?? '',
  );

  final String id;
  final String product;
  final String color;

  static List<OrderColor> listOf(Json json) => [
    for (final color in _list(json['sewing_products'] ?? const []))
      OrderColor.fromJson(color),
  ];
}

/// 合单怎么叫：产品都一样是“露营椅”“4 色”，不一样是第一款的名字和“等 4 款”。
({String name, String soft}) _mergedName(List<OrderColor> colors) => (
  name: colors.first.product,
  soft: _sameProduct(colors)
      ? OutsourcingStrings.colorCount(colors.length)
      : OutsourcingStrings.productCount(colors.length),
);

bool _sameProduct(List<OrderColor> colors) =>
    colors.every((color) => color.product == colors.first.product);

/// 一张外发单：列表里的一行，也是详情的头。
class OrderRow {
  OrderRow({
    required this.id,
    required this.access,
    required this.craftCode,
    required this.craftName,
    required this.taskNumber,
    required this.productName,
    required this.colorName,
    required this.status,
    required this.factoryNames,
    required this.dueDate,
    required this.overdueDays,
    required this.done,
    required this.outOf,
  });

  factory OrderRow.fromJson(Json json) {
    final craft = json['craft'] as Json;
    // 和单子详情同一个来源的名字和加工厂。行上另有一份排产时存的 product 和混着
    // 本厂的 factory_names，用了会和点进去的头对不上。
    final product = json['current_product'] as Json;
    final summary = json['plan_summary'] as Json;
    final code = craft['outsourcing_code'] as String;
    // 待办里也是这样认的：超级管理员看裁片丝印单，列表给的是 TUBE；印在车缝好
    // 的部位上的单工艺也是丝印，却不是裁片丝印单，丝印单的接口里没有它。
    final colors = OrderColor.listOf(json);
    final merged = colors.length > 1 ? _mergedName(colors) : null;
    final cutPieces = _list(summary['quantity_totals'])
        .any((amount) => amount.containsKey('receivable_quantity'));
    return OrderRow(
      id: json['id'] as String,
      access: cutPieces ? printingAccess : json['detail_access'] as String,
      craftCode: code,
      craftName: craft['name'] as String,
      taskNumber: json['production_task_number'] as String,
      productName: merged?.name ?? product['product_name'] as String? ?? '',
      colorName: merged?.soft ?? product['color_name'] as String? ?? '',
      status: json['status'] as String,
      factoryNames: _names(json['line_factory_names']),
      dueDate: _date(json['delivery_date']),
      overdueDays: json['overdue_days'] as int,
      done:
          _total(summary, 'received_quantity') +
          _total(summary, 'transferred_quantity'),
      outOf: _total(
        summary,
        code == printingCode ? 'dispatched_quantity' : 'bom_quantity',
      ),
    );
  }

  /// 详情的头在最外层，数是下面各行加起来的。
  factory OrderRow._ofDetail(
    Json json, {
    required String access,
    required String code,
    required int done,
    required int outOf,
  }) => OrderRow(
    id: json['id'] as String,
    access: access,
    craftCode: code,
    craftName: json['craft_name'] as String? ?? '',
    taskNumber: json['task_number'] as String,
    productName: json['product_name'] as String? ?? '',
    colorName: json['color'] as String? ?? '',
    status: json['status'] as String,
    factoryNames: _factories(json['lines'] as List),
    dueDate: _date(json['expected_return_date']),
    overdueDays: json['overdue_days'] as int,
    done: done,
    outOf: outOf,
  );

  final String id;

  /// 打开哪种详情：[printingAccess] 是丝印单，`TUBE` 是车缝单。
  final String access;
  final String craftCode;
  final String craftName;
  final String taskNumber;
  final String productName;
  final String colorName;
  final String status;
  final List<String> factoryNames;
  final DateTime? dueDate;

  /// 超期几天，服务器算的；没超期是 0。
  final int overdueDays;

  /// 丝印：已回，含拉走送车缝的；车缝：已回。
  final int done;

  /// 丝印：已发；车缝：计划。
  final int outOf;

  bool get printing => access == printingAccess;

  /// 打开这张单的去向，和待办里给的一样。
  Map<String, dynamic> get target => {
    'kind': 'outsourcing_order',
    'id': id,
    'access': access,
  };

  bool get cancelled => status == _cancelled;

  bool get ended => cancelled || status == _completed;
}

class OrderPage {
  OrderPage({required this.rows, required this.total, required this.hasMore});

  final List<OrderRow> rows;
  final int total;
  final bool hasMore;
}

/// 明细表的一行：丝印单的裁片、车缝单的部位和发出的裁片都用它，没有的数是 0。
class PartLine {
  PartLine({
    required this.name,
    this.sub = '',
    this.planned = 0,
    this.sent = 0,
    this.returned = 0,
    this.missing = 0,
  });

  final String name;
  final String sub;
  final int planned;
  final int sent;
  final int returned;
  final int missing;
}

/// 拉货、回货、发料的一笔。
class RecordRow {
  RecordRow({
    required this.title,
    required this.sub,
    this.number = '',
    required this.date,
  });

  final String title;
  final String sub;

  /// 小字最后面的单号。
  final String number;
  final DateTime date;
}

/// 一款的单子详情，丝印单、车缝单都是。
abstract interface class OrderDetails {
  OrderRow get head;
  int get missing;

  /// 和它合在一张单里的各款，含它自己；不是合单的不到两款。
  List<OrderColor> get colors;
}

/// 整张单：不是合单的就一款，合单的几款按单子上的先后。
class WholeOrder<T extends OrderDetails> {
  WholeOrder(this.parts);

  final List<T> parts;

  bool get merged => parts.length > 1;

  int get missing => _sum(parts, (part) => part.missing);

  /// 数是各款加起来的，加工厂合在一起；交期看还没结束的里最早的那一款。
  late final OrderRow head = merged ? _mergedHead() : parts.single.head;

  OrderRow _mergedHead() {
    final heads = [for (final part in parts) part.head];
    final open = [
      for (final head in heads)
        if (!head.ended) head,
    ];
    final soonest = (open.isEmpty ? heads : open).reduce(
      (a, b) => _before(b.dueDate, a.dueDate) ? b : a,
    );
    final name = _mergedName(parts.first.colors);
    return OrderRow(
      id: heads.first.id,
      access: heads.first.access,
      craftCode: heads.first.craftCode,
      craftName: heads.first.craftName,
      taskNumber: heads.first.taskNumber,
      productName: name.name,
      colorName: name.soft,
      status: open.isNotEmpty
          ? soonest.status
          : heads.every((head) => head.cancelled)
          ? _cancelled
          : _completed,
      factoryNames: {for (final head in heads) ...head.factoryNames}.toList(),
      dueDate: soonest.dueDate,
      overdueDays: soonest.overdueDays,
      done: _sum(heads, (head) => head.done),
      outOf: _sum(heads, (head) => head.outOf),
    );
  }

  /// 这一款在“颜色”那一段里怎么叫：产品都一样就只写颜色。
  ({String name, String soft}) nameOf(T part) {
    final colors = parts.first.colors;
    final color = colors.firstWhere((color) => color.id == part.head.id);
    return _sameProduct(colors)
        ? (name: color.color, soft: '')
        : (name: color.product, soft: color.color);
  }
}

class PrintingOrder implements OrderDetails {
  PrintingOrder({
    required this.head,
    required this.colors,
    required this.pieces,
    required this.pickups,
    required this.canPickup,
  });

  factory PrintingOrder.fromJson(Json json) {
    final pieces = [
      for (final line in _list(json['lines']))
        PartLine(
          name: line['part_name'] as String,
          sent: _whole(line['dispatched_quantity']),
          returned:
              _whole(line['received_quantity']) +
              _whole(line['transferred_quantity']),
          missing: _whole(line['receivable_quantity']),
        ),
    ];
    return PrintingOrder(
      head: OrderRow._ofDetail(
        json,
        access: printingAccess,
        code: printingCode,
        done: _sum(pieces, (piece) => piece.returned),
        outOf: _sum(pieces, (piece) => piece.sent),
      ),
      colors: OrderColor.listOf(json),
      pieces: pieces,
      pickups: _newestFirst([
        for (final record in _list(json['transferred_records']))
          _pickup(record),
      ]),
      canPickup: (json['permissions'] as Json)['can_pickup'] == true,
    );
  }

  @override
  final OrderRow head;
  @override
  final List<OrderColor> colors;
  final List<PartLine> pieces;
  final List<RecordRow> pickups;
  final bool canPickup;

  @override
  int get missing => _sum(pieces, (piece) => piece.missing);

  static RecordRow _pickup(Json record) {
    final lines = _list(record['lines']);
    return RecordRow(
      title: OutsourcingStrings.pickedUp(
        _sum(lines, (line) => _whole(line['quantity'])),
        _unit(lines),
      ),
      sub: OutsourcingStrings.pickedUpBy(
        record['actor_name'] as String,
        _factories(lines).join(OutsourcingStrings.separator),
      ),
      number: record['sewing_plan_number'] as String,
      date: _date(record['actual_dispatch_date'])!,
    );
  }
}

class SewingOrder implements OrderDetails {
  SewingOrder({
    required this.head,
    required this.colors,
    required this.parts,
    required this.pieces,
    required this.receipts,
    required this.dispatches,
    required this.canDispatchCut,
    required this.canReceive,
  });

  factory SewingOrder.fromJson(Json json) {
    final lines = _list(json['lines']);
    final several = _factories(lines).length > 1;
    final permissions = json['permissions'] as Json;
    final parts = [for (final line in lines) _part(line, factory: several)];
    return SewingOrder(
      head: OrderRow._ofDetail(
        json,
        access: 'TUBE',
        code: sewingCode,
        done: _sum(parts, (part) => part.returned),
        outOf: _sum(parts, (part) => part.planned),
      ),
      colors: OrderColor.listOf(json),
      parts: parts,
      pieces: [
        for (final input in _list(json['inputs']))
          PartLine(
            name: input['part_name'] as String,
            sub: input['parent_name'] as String? ?? '',
            planned: _whole(input['target_quantity']),
            sent: _whole(input['dispatched_quantity']),
          ),
      ],
      receipts: _newestFirst([
        // 接口给的是旧的在前，倒过来，同一天的才是后登记的在前。
        for (final record in _list(json['receipt_records']).reversed)
          _receipt(record),
      ]),
      dispatches: _newestFirst([
        for (final record in _list(json['dispatch_records'])) _dispatch(record),
      ]),
      canDispatchCut: permissions['can_dispatch_cut'] == true,
      canReceive:
          permissions['can_receive'] == true && json['sewing_inputs'] == true,
    );
  }

  @override
  final OrderRow head;
  @override
  final List<OrderColor> colors;
  final List<PartLine> parts;
  final List<PartLine> pieces;
  final List<RecordRow> receipts;
  final List<RecordRow> dispatches;

  /// 能不能登记裁床直接发给车缝厂的裁片。
  final bool canDispatchCut;

  /// 能不能登记回货。不是拿裁片做的单（如印在做好的部位上的）手机上收不了。
  final bool canReceive;

  @override
  int get missing => _sum(parts, (part) => part.missing);

  static PartLine _part(Json line, {required bool factory}) {
    final planned = _whole(line['bom_quantity']);
    final returned = _whole(line['received_quantity']);
    return PartLine(
      name: line['part_name'] as String,
      sub: factory ? line['factory_name'] as String : '',
      planned: planned,
      returned: returned,
      missing: planned > returned ? planned - returned : 0,
    );
  }

  static RecordRow _receipt(Json record) {
    final lines = _list(record['lines']);
    return RecordRow(
      title: OutsourcingStrings.received(
        _whole(record['total_received_quantity']),
        _unit(lines),
      ),
      sub: OutsourcingStrings.receivedParts([
        for (final line in lines)
          (
            line['part_name'] as String? ?? '',
            _whole(line['received_quantity']),
          ),
      ]),
      date: _date(record['receipt_date'])!,
    );
  }

  static RecordRow _dispatch(Json record) {
    final lines = _list(record['lines']);
    final printer = lines.firstOrNull?['processor_source'] as Json?;
    return RecordRow(
      title: OutsourcingStrings.sent(
        _whole(record['total_quantity']),
        _unit(lines),
      ),
      sub: OutsourcingStrings.sentBy(
        record['actor_name'] as String,
        switch (record['source_kind']) {
          'PROCESSOR' => OutsourcingStrings.fromPrinter(
            printer?['factory_name'] as String? ?? '',
          ),
          'CUTTING' || 'SEWING' => OutsourcingStrings.fromWorkshop,
          _ => OutsourcingStrings.fromWarehouse,
        },
      ),
      date: _date(record['actual_dispatch_date'])!,
    );
  }
}

/// 能拉的一种裁片。
class PickupLine {
  PickupLine({
    required this.componentId,
    required this.printLineId,
    required this.name,
    required this.parentName,
    required this.unit,
    required this.sourceFactoryId,
    required this.sourceFactoryName,
    required this.pickable,
  });

  factory PickupLine.fromJson(Json json) => PickupLine(
    componentId: json['component_identity'] as String,
    printLineId: json['print_order_line_id'] as String,
    name: json['part_name'] as String,
    parentName: json['parent_name'] as String? ?? '',
    unit: json['unit'] as String,
    sourceFactoryId: json['source_factory_id'] as String,
    sourceFactoryName: json['source_factory_name'] as String,
    pickable: json['pickable'] as int,
  );

  final String componentId;
  final String printLineId;
  final String name;
  final String parentName;
  final String unit;
  final String sourceFactoryId;
  final String sourceFactoryName;
  final int pickable;
}

/// 可以送去的一张车缝单；不能送的也在，[reason] 写着为什么。
class PickupTarget {
  PickupTarget({
    required this.planId,
    required this.orderNumber,
    required this.etag,
    required this.taskNumber,
    required this.productName,
    required this.colorName,
    required this.reason,
    required this.merged,
    required this.available,
    required this.factoryNames,
    required this.total,
    required this.lines,
  });

  factory PickupTarget.fromJson(Json json) => PickupTarget(
    planId: json['plan_id'] as String?,
    orderNumber: json['order_number'] as String,
    etag: json['etag'] as String,
    taskNumber: json['task_number'] as String,
    productName: json['product_name'] as String,
    colorName: json['color_name'] as String,
    reason: json['reason'] as String,
    merged: json['merged'] as bool,
    available: json['available'] as bool,
    factoryNames: (json['factory_names'] as List).cast<String>(),
    total: json['total'] as int,
    lines: [for (final line in _list(json['lines'])) PickupLine.fromJson(line)],
  );

  final String? planId;
  final String orderNumber;
  final String etag;
  final String taskNumber;
  final String productName;
  final String colorName;
  final String reason;

  /// 多颜色合单，提交要用合单的写法。
  final bool merged;
  final bool available;
  final List<String> factoryNames;
  final int total;
  final List<PickupLine> lines;

  /// 有两种裁片重名时，前面加上它属于哪个部位。
  String nameOf(PickupLine line) {
    final twins = lines.where(
      (other) =>
          other.name == line.name && other.componentId != line.componentId,
    );
    return twins.isEmpty || line.parentName.isEmpty
        ? line.name
        : '${line.parentName} ${line.name}';
  }
}

class PickupTargets {
  PickupTargets({required this.today, required this.targets});

  factory PickupTargets.fromJson(Json json) => PickupTargets(
    today: _date(json['today'])!,
    targets: [
      for (final target in _list(json['targets']))
        PickupTarget.fromJson(target),
    ],
  );

  /// 服务器的今天。
  final DateTime today;
  final List<PickupTarget> targets;
}

/// 发料、回货表单上的一行：发料是一种裁片，回货是一个部位。
class FieldLine {
  FieldLine({
    required this.id,
    required this.name,
    this.parentName = '',
    required this.unit,
    required this.open,
  });

  final String id;
  final String name;

  /// 裁片属于哪个部位。
  final String parentName;
  final String unit;

  /// 发料是可发多少，回货是还差多少。
  final int open;
}

/// 发料、回货表单上的一张单；合单的是一个颜色。
class FieldProduct {
  FieldProduct._(Json json, this.lines)
    : planId = json['plan_id'] as String,
      etag = json['etag'] as String,
      productName = json['product_name'] as String,
      colorName = json['color_name'] as String;

  final String planId;
  final String etag;
  final String productName;
  final String colorName;
  final List<FieldLine> lines;
}

class Zone {
  Zone.fromJson(Json json)
    : id = json['id'] as String,
      name = json['name'] as String;

  final String id;
  final String name;
}

/// 回货能入的一个仓，和它的库区。
class Warehouse {
  Warehouse.fromJson(Json json)
    : id = json['id'] as String,
      name = json['name'] as String,
      zones = [for (final zone in _list(json['zones'])) Zone.fromJson(zone)];

  final String id;
  final String name;
  final List<Zone> zones;
}

/// 一张车缝单现在能发多少裁片，或者各部位还差多少没回。
class FieldTargets {
  FieldTargets.dispatch(Json json)
    : this._(json, [
        for (final product in _list(json['products']))
          FieldProduct._(product, [
            for (final input in _list(product['inputs']))
              FieldLine(
                id: input['component_identity'] as String,
                name: input['name'] as String,
                parentName: input['parent_name'] as String? ?? '',
                unit: input['unit'] as String,
                open: _whole(input['max_quantity']),
              ),
          ]),
      ]);

  FieldTargets.receipt(Json json)
    : this._(json, [
        for (final product in _list(json['products']))
          FieldProduct._(product, [
            for (final line in _list(product['lines']))
              FieldLine(
                id: line['order_line_id'] as String,
                name: line['name'] as String,
                unit: line['unit'] as String,
                open: _whole(line['remaining_quantity']),
              ),
          ]),
      ]);

  FieldTargets._(Json json, this.products)
    : today = _date(json['today'])!,
      merged = json['group'] as bool,
      factoryNames = _names(json['factory_names']),
      warehouses = [
        for (final warehouse in _list(json['warehouses'] ?? const []))
          Warehouse.fromJson(warehouse),
      ],
      warehouseId = json['default_warehouse_id'] as String?,
      zoneId = json['default_zone_id'] as String?;

  /// 服务器的今天。
  final DateTime today;

  /// 多颜色合单，只看一个颜色时也是；提交要用合单的写法。
  final bool merged;
  final List<FieldProduct> products;

  /// 发料送到哪几家。
  final List<String> factoryNames;

  /// 回货能入哪些仓，默认哪个仓、哪个库区。
  final List<Warehouse> warehouses;
  final String? warehouseId;
  final String? zoneId;
}

/// 手机上能登记的三种。
enum RecordKind { pickup, dispatch, receipt }

/// 要登记的一笔。没收到结果时原样再发，所以能存下来。
sealed class RecordDraft {
  /// 第 2 步存下来的没写是哪一种，都是拉货。
  factory RecordDraft.fromJson(Json json) =>
      switch (RecordKind.values.byName(json['kind'] as String? ?? 'pickup')) {
        RecordKind.pickup => PickupDraft.fromJson(json),
        final kind => FieldDraft._read(kind, json),
      };

  RecordKind get kind;
  String get requestId;

  /// 提交到哪张车缝单，和取的时候它的版本。
  String get planId;
  String get etag;

  Map<String, dynamic> toBody();

  Map<String, dynamic> toJson();
}

/// 发料、回货的一笔。
class FieldDraft implements RecordDraft {
  FieldDraft({
    required this.kind,
    required this.requestId,
    required this.etag,
    required this.merged,
    required this.date,
    required this.remark,
    required this.quantities,
    this.warehouseId = '',
    this.zoneId = '',
  });

  FieldDraft._read(this.kind, Json json)
    : requestId = json['request_id'] as String,
      etag = json['etag'] as String,
      merged = json['merged'] as bool,
      date = _date(json['date'])!,
      remark = json['remark'] as String,
      quantities = {
        for (final MapEntry(:key, :value)
            in (json['quantities'] as Json).entries)
          key: (value as Json).cast<String, int>(),
      },
      warehouseId = json['warehouse_id'] as String,
      zoneId = json['zone_id'] as String;

  @override
  final RecordKind kind;
  @override
  final String requestId;
  @override
  final String etag;
  final bool merged;
  final DateTime date;
  final String remark;

  /// 哪张单（合单的是哪个颜色）→ 哪一行 → 数量，只有大于 0 的。
  final Map<String, Map<String, int>> quantities;

  /// 回货入哪个仓、哪个库区。
  final String warehouseId;
  final String zoneId;

  @override
  String get planId => quantities.keys.first;

  bool get _receipt => kind == RecordKind.receipt;

  @override
  Map<String, dynamic> toBody() => {
    'client_request_id': requestId,
    if (_receipt) ...{
      'receipt_date': isoDate(date),
      'warehouse_id': warehouseId,
    } else
      'actual_dispatch_date': isoDate(date),
    'remark': remark,
    if (merged)
      'products': [
        for (final MapEntry(:key, :value) in quantities.entries)
          {
            'plan_id': key,
            if (_receipt) ..._lines(value) else 'batches': [_lines(value)],
          },
      ]
    else
      ..._lines(quantities.values.single),
  };

  Map<String, dynamic> _lines(Map<String, int> quantities) => _receipt
      ? {
          'lines': [
            for (final MapEntry(:key, :value) in quantities.entries)
              {
                'order_line_id': key,
                'received_quantity': value,
                'zone_id': zoneId,
              },
          ],
        }
      : {
          'source_kind': 'CUTTING',
          'inputs': [
            for (final MapEntry(:key, :value) in quantities.entries)
              {'component_identity': key, 'quantity': value},
          ],
        };

  @override
  Map<String, dynamic> toJson() => {
    'kind': kind.name,
    'request_id': requestId,
    'etag': etag,
    'merged': merged,
    'date': isoDate(date),
    'remark': remark,
    'quantities': quantities,
    'warehouse_id': warehouseId,
    'zone_id': zoneId,
  };
}

/// 拉货的一笔。
class PickupDraft implements RecordDraft {
  PickupDraft({
    required this.requestId,
    required this.planId,
    required this.etag,
    required this.merged,
    required this.date,
    required this.remark,
    required this.quantities,
    required this.printLineIds,
  });

  factory PickupDraft.fromJson(Json json) => PickupDraft(
    requestId: json['request_id'] as String,
    planId: json['plan_id'] as String,
    etag: json['etag'] as String,
    merged: json['merged'] as bool,
    date: _date(json['date'])!,
    remark: json['remark'] as String,
    quantities: (json['quantities'] as Json).cast<String, int>(),
    printLineIds: (json['print_line_ids'] as Json).cast<String, String>(),
  );

  @override
  RecordKind get kind => RecordKind.pickup;
  @override
  final String requestId;
  @override
  final String planId;
  @override
  final String etag;
  final bool merged;
  final DateTime date;
  final String remark;

  /// 裁片 → 数量，只有大于 0 的。
  final Map<String, int> quantities;

  /// 裁片 → 丝印单里的哪一行。
  final Map<String, String> printLineIds;

  @override
  Map<String, dynamic> toBody() {
    final batch = {
      'source_kind': 'PROCESSOR',
      'inputs': [
        for (final MapEntry(:key, :value) in quantities.entries)
          {
            'component_identity': key,
            'quantity': value,
            'print_order_line_id': printLineIds[key],
          },
      ],
    };
    return {
      'client_request_id': requestId,
      'actual_dispatch_date': isoDate(date),
      'remark': remark,
      if (merged)
        'products': [
          {
            'plan_id': planId,
            'batches': [batch],
          },
        ]
      else
        ...batch,
    };
  }

  @override
  Map<String, dynamic> toJson() => {
    'kind': kind.name,
    'request_id': requestId,
    'plan_id': planId,
    'etag': etag,
    'merged': merged,
    'date': isoDate(date),
    'remark': remark,
    'quantities': quantities,
    'print_line_ids': printLineIds,
  };
}

/// 仓管没有“查看外发单”，靠仓库那条路看；别人不带。
Map<String, String> _scope({required bool warehouse}) => {
  if (warehouse) 'warehouse_stage': 'all',
};

/// 只留丝印、车缝，丝印在前。仓库那条路看不了丝印单的详情，只留车缝。
Future<List<Craft>> fetchCrafts(ApiClient api, {bool warehouse = false}) async {
  final answer = await api.get(
    '${_orders}options/',
    query: _scope(warehouse: warehouse),
  );
  final crafts = _list((answer['data'] as Json)['crafts']);
  return [
    for (final code in [if (!warehouse) printingCode, sewingCode])
      for (final craft in crafts)
        if (craft['outsourcing_code'] == code)
          Craft(
            id: craft['id'] as String,
            name: craft['name'] as String,
            code: code,
          ),
  ];
}

/// 没有 [search] 时列没结束的；有就在全部单子里搜，不管工艺和超没超期。
Future<OrderPage> fetchOrders(
  ApiClient api, {
  String? craftId,
  String? search,
  bool overdue = false,
  bool warehouse = false,
  int page = 1,
}) async {
  final answer = await api.get(
    _orders,
    query: {
      if (search != null)
        'search': search
      else ...{
        'open_only': true,
        'craft_id': ?craftId,
        if (overdue) 'overdue': true,
      },
      'ordering': 'delivery_date',
      ..._scope(warehouse: warehouse),
      'page': page,
    },
  );
  final meta = answer['meta'] as Json;
  return OrderPage(
    rows: [for (final row in _list(answer['data'])) OrderRow.fromJson(row)],
    total: meta['total'] as int,
    hasMore: (meta['page'] as int) < (meta['total_pages'] as int),
  );
}

Future<PrintingOrder> fetchPrintingOrder(ApiClient api, String id) async =>
    PrintingOrder.fromJson((await api.get('$_printing$id/'))['data'] as Json);

Future<SewingOrder> fetchSewingOrder(
  ApiClient api,
  String id, {
  bool warehouse = false,
}) async {
  final answer = await api.get(
    '$_sewing$id/',
    query: _scope(warehouse: warehouse),
  );
  return SewingOrder.fromJson(answer['data'] as Json);
}

/// 手机上有页面的两种外发单，和没有的。
enum OrderKind { printing, sewing, other }

/// 这个编号是哪一种。只能看丝印单的人，查得到丝印单的就是丝印单。
Future<OrderKind> fetchOrderKind(
  ApiClient api,
  String id, {
  bool warehouse = false,
}) async {
  try {
    final answer = await api.get(
      '$_sewing$id/',
      query: _scope(warehouse: warehouse),
    );
    final order = answer['data'] as Json;
    return order['screen_print_pieces'] == true
        ? OrderKind.printing
        : order['sewing_inputs'] == true
        ? OrderKind.sewing
        : OrderKind.other;
  } on ForbiddenError {
    await fetchPrintingOrder(api, id);
    return OrderKind.printing;
  }
}

Future<PickupTargets> fetchPickupTargets(
  ApiClient api,
  String printingOrderId,
) async => PickupTargets.fromJson(
  (await api.get('$_printing$printingOrderId/pickup-targets/'))['data'] as Json,
);

/// 裁床现在能发多少。合单的给哪一款的编号都是整单，[only] 才只看这一款。
Future<FieldTargets> fetchCutDispatchTargets(
  ApiClient api,
  String id, {
  bool only = false,
}) async => FieldTargets.dispatch(
  await _fieldTargets(api, '$_sewing$id/cut-dispatch-targets/', only: only),
);

/// 各部位还差多少，能入哪些仓。
Future<FieldTargets> fetchReceiptTargets(
  ApiClient api,
  String id, {
  bool only = false,
}) async => FieldTargets.receipt(
  await _fieldTargets(api, '$_sewing$id/receipt-targets/', only: only),
);

Future<Json> _fieldTargets(
  ApiClient api,
  String path, {
  required bool only,
}) async => (await api.get(path, query: {if (only) 'only': 1}))['data'] as Json;

Future<void> submitRecord(ApiClient api, RecordDraft draft) => api.post(
  '$_sewing${draft.planId}/'
  '${draft.kind == RecordKind.receipt ? 'plan-receipt' : 'plan-dispatch'}/',
  body: draft.toBody(),
  headers: {'If-Match': draft.etag},
);

/// 这个人用这个编号登记的那一笔，服务器上有没有。作废了的算没有。
Future<bool> fetchRequestResult(
  ApiClient api,
  RecordKind kind,
  String requestId,
) async {
  final answer = kind == RecordKind.pickup
      ? await api.get('${_printing}pickup-result/$requestId/')
      : await api.get(
          '${_sewing}request-result/$requestId/',
          query: {'kind': kind.name},
        );
  return (answer['data'] as Json)['registered'] as bool;
}

/// `2026-12-29`
String isoDate(DateTime date) => '${date.year}-${OutsourcingStrings.day(date)}';

/// 没有交期的排在最后。
bool _before(DateTime? a, DateTime? b) =>
    a != null && (b == null || a.isBefore(b));

DateTime? _date(Object? value) =>
    value == null ? null : DateTime.parse(value as String);

List<Json> _list(Object? value) => (value as List).cast<Json>();

/// 空的名字不要。
List<String> _names(Object? value) => [
  for (final name in value as List? ?? const [])
    if (name != '') name as String,
];

/// 接口里的数量是字符串，没有的是空。
int _whole(Object? value) => value == null ? 0 : num.parse('$value').round();

/// 合单里单位不一样时没有总数，把各单位的加起来。
int _total(Json summary, String key) => summary[key] == null
    ? _sum(_list(summary['quantity_totals']), (row) => _whole(row[key]))
    : _whole(summary[key]);

int _sum<T>(Iterable<T> rows, int Function(T row) of) =>
    rows.fold(0, (sum, row) => sum + of(row));

String _unit(List<Json> lines) => lines.firstOrNull?['unit'] as String? ?? '';

/// 各行的加工厂，一家只留一个。
List<String> _factories(List<dynamic> lines) => {
  for (final line in lines.cast<Json>())
    if ((line['factory_name'] as String? ?? '').isNotEmpty)
      line['factory_name'] as String,
}.toList();

/// 按日期，新的在前；同一天的照原来的先后。
List<RecordRow> _newestFirst(List<RecordRow> records) {
  final numbered = records.indexed.toList()
    ..sort((a, b) {
      final byDate = b.$2.date.compareTo(a.$2.date);
      return byDate != 0 ? byDate : a.$1.compareTo(b.$1);
    });
  return [for (final (_, record) in numbered) record];
}
