import '../../core/api_client.dart';
import '../../core/uuid.dart';
import 'last_warehouse.dart';
import 'outsourcing_api.dart';
import 'record_form.dart';
import 'record_summary.dart';
import 'strings.dart';

/// 发料、回货共用的：一张单（合单的几个颜色）每一行填了多少。
abstract class FieldForm extends RecordForm {
  FieldForm(this._api, this.order, {required this.only});

  final ApiClient _api;

  /// 从哪张车缝单进来的，合单的是整单的头。
  final OrderRow order;

  /// 只看合单里的这一个颜色。
  final bool only;

  FieldTargets? _targets;

  /// （哪个颜色，哪一行）→ 数量。
  final _quantities = <(String, String), int>{};

  Future<FieldTargets> _ask();

  @override
  Future<void> fetch() async => _targets = await _ask();

  @override
  bool get ready => _targets != null;

  @override
  DateTime get today => _targets!.today;

  List<FieldProduct> get products => _targets?.products ?? const [];

  /// 从整单页登合单时，每一段上面的小标题，只剩一个颜色在外面做的也写。别的是空的：
  /// 顶上已经写着颜色。
  String headOf(FieldProduct product) => only || !_targets!.merged
      ? ''
      : products.every((other) => other.productName == product.productName)
      ? product.colorName
      : '${product.productName} ${product.colorName}'.trim();

  int quantityOf(FieldProduct product, FieldLine line) =>
      _quantities[(product.planId, line.id)] ?? 0;

  void setQuantity(FieldProduct product, FieldLine line, int quantity) {
    _quantities[(product.planId, line.id)] = quantity;
    changed();
  }

  /// 填的不能比 [FieldLine.open] 多。
  bool get capped;

  /// 能多填的，已经够了的行不动。
  @override
  void fillAll() {
    for (final (product, line) in _lines) {
      if (capped || line.open > 0) {
        _quantities[(product.planId, line.id)] = line.open;
      }
    }
    changed();
  }

  Iterable<(FieldProduct, FieldLine)> get _lines sync* {
    for (final product in products) {
      for (final line in product.lines) {
        yield (product, line);
      }
    }
  }

  List<(FieldProduct, FieldLine)> get _filled => [
    for (final (product, line) in _lines)
      if (quantityOf(product, line) > 0) (product, line),
  ];

  /// 填得比 [FieldLine.open] 多的，各多几个。
  List<({FieldProduct product, FieldLine line, int extra})> get over => [
    for (final (product, line) in _filled)
      if (quantityOf(product, line) > line.open)
        (
          product: product,
          line: line,
          extra: quantityOf(product, line) - line.open,
        ),
  ];

  @override
  int get total => _filled.fold(0, (sum, at) => sum + quantityOf(at.$1, at.$2));

  FieldDraft _draft(
    RecordKind kind,
    String remark, {
    String warehouseId = '',
    String zoneId = '',
  }) {
    final quantities = <String, Map<String, int>>{};
    for (final (product, line) in _filled) {
      (quantities[product.planId] ??= {})[line.id] = quantityOf(product, line);
    }
    return FieldDraft(
      kind: kind,
      requestId: newUuid(),
      etag: _filled.first.$1.etag,
      merged: _targets!.merged,
      date: date,
      remark: remark.trim(),
      quantities: quantities,
      warehouseId: warehouseId,
      zoneId: zoneId,
    );
  }

  RecordSummary _summary(
    RecordKind kind, {
    String from = '',
    required String to,
  }) => RecordSummary(
    kind: kind,
    productName: order.productName,
    colorName: order.colorName,
    taskNumber: order.taskNumber,
    from: from,
    to: to,
    unit: commonUnit([for (final (_, line) in _filled) line.unit]),
    date: date,
    total: total,
    lines: [
      for (final (product, line) in _filled)
        (
          name: line.name,
          sub: [
            headOf(product),
            line.parentName,
          ].where((words) => words.isNotEmpty).join('　'),
          quantity: quantityOf(product, line),
        ),
    ],
  );
}

/// 登记发料：裁床直接发给车缝厂的裁片。
class CutDispatchForm extends FieldForm {
  CutDispatchForm(super._api, super.order, {required super.only});

  @override
  Future<FieldTargets> _ask() =>
      fetchCutDispatchTargets(_api, order.id, only: only);

  String get factories =>
      _targets!.factoryNames.join(OutsourcingStrings.separator);

  @override
  bool get capped => true;

  @override
  bool get fits => over.isEmpty;

  @override
  RecordDraft draft(String remark) => _draft(RecordKind.dispatch, remark);

  @override
  RecordSummary summary() => _summary(
    RecordKind.dispatch,
    from: OutsourcingStrings.cuttingRoom,
    to: factories,
  );
}

/// 登记回货：车缝厂做好的部位，入哪个仓。可以比还差的多。
class ReceiptForm extends FieldForm {
  ReceiptForm(
    super._api,
    super.order, {
    required super.only,
    required this._last,
  });

  /// 这个人上次选的仓。
  final LastWarehouse _last;

  Warehouse? _warehouse;
  Zone? _zone;

  List<Warehouse> get warehouses => _targets?.warehouses ?? const [];
  Warehouse? get warehouse => _warehouse;
  Zone? get zone => _zone;

  /// 已经选了的留着；还没选过的先看上次选的，再看服务器给的。
  @override
  Future<FieldTargets> _ask() async {
    final targets = await fetchReceiptTargets(_api, order.id, only: only);
    final last = await _last.read();
    Warehouse? find(String? id) =>
        targets.warehouses.where((one) => one.id == id).firstOrNull;
    _warehouse =
        find(_warehouse?.id) ?? find(last) ?? find(targets.warehouseId);
    final zones = _warehouse?.zones ?? const <Zone>[];
    Zone? zone(String? id) => zones.where((one) => one.id == id).firstOrNull;
    _zone = zone(_zone?.id) ?? zone(targets.zoneId) ?? _only(zones);
    return targets;
  }

  static Zone? _only(List<Zone> zones) =>
      zones.length == 1 ? zones.single : null;

  void chooseWarehouse(Warehouse warehouse) {
    _last.write(warehouse.id).ignore();
    if (warehouse.id == _warehouse?.id) return;
    _warehouse = warehouse;
    _zone = _only(warehouse.zones);
    changed();
  }

  void chooseZone(Zone zone) {
    _zone = zone;
    changed();
  }

  @override
  bool get capped => false;

  @override
  bool get fits => _zone != null;

  @override
  RecordDraft draft(String remark) => _draft(
    RecordKind.receipt,
    remark,
    warehouseId: _warehouse!.id,
    zoneId: _zone!.id,
  );

  @override
  RecordSummary summary() => _summary(RecordKind.receipt, to: _warehouse!.name);
}
