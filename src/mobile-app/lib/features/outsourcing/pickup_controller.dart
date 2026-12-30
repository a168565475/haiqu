import '../../core/api_client.dart';
import '../../core/uuid.dart';
import 'outsourcing_api.dart';
import 'record_form.dart';
import 'record_summary.dart';
import 'strings.dart';

/// 一家丝印厂，和它那里一共可拉多少。
typedef Printer = ({String id, String name, int pickable});

/// 登记拉货这一页：能送到哪、选了哪张、每种裁片填了多少。
class PickupForm extends RecordForm {
  PickupForm(this._api, this._printingOrderId);

  final ApiClient _api;
  final String _printingOrderId;

  PickupTargets? _targets;
  PickupTarget? _target;
  String? _printer;

  /// 裁片 → 数量，只管选着的这家丝印厂的。
  final _quantities = <String, int>{};

  List<PickupTarget> get targets => _targets?.targets ?? const [];

  /// 送到哪张车缝单，还没选就是空的。
  PickupTarget? get target => _target;

  @override
  bool get ready => _target != null;

  /// 除了选着的，还有别的能送时才用得着选。
  bool get canChangeTarget => targets.any(
    (target) => target.available && target.planId != _target?.planId,
  );

  /// 能送的只有一张就直接选上。
  @override
  Future<void> fetch() async {
    final targets = await fetchPickupTargets(_api, _printingOrderId);
    _targets = targets;
    _target = targets.targets
        .where((target) => target.planId == _target?.planId)
        .where((target) => target.planId != null)
        .firstOrNull;
    final open = targets.targets.where((target) => target.available);
    if (_target == null && open.length == 1) _select(open.single);
  }

  void choose(PickupTarget target) {
    if (target.planId == _target?.planId) return;
    _select(target);
    changed();
  }

  void _select(PickupTarget target) {
    _target = target;
    _quantities.clear();
    _printer =
        (printers.where((printer) => printer.pickable > 0).firstOrNull ??
                printers.firstOrNull)
            ?.id;
  }

  /// 选着的车缝单的裁片来自哪几家丝印厂。
  List<Printer> get printers {
    final lines = _target?.lines ?? const <PickupLine>[];
    final names = {
      for (final line in lines) line.sourceFactoryId: line.sourceFactoryName,
    };
    return [
      for (final MapEntry(:key, :value) in names.entries)
        (
          id: key,
          name: value,
          pickable: lines
              .where((line) => line.sourceFactoryId == key)
              .fold(0, (sum, line) => sum + line.pickable),
        ),
    ];
  }

  Printer? get printer =>
      printers.where((printer) => printer.id == _printer).firstOrNull;

  void choosePrinter(String id) {
    if (id == _printer) return;
    _printer = id;
    _quantities.clear();
    changed();
  }

  /// 选着的那家丝印厂的裁片，一种一行。
  List<PickupLine> get lines => [
    for (final line in _target?.lines ?? const <PickupLine>[])
      if (line.sourceFactoryId == _printer) line,
  ];

  int quantityOf(PickupLine line) => _quantities[line.componentId] ?? 0;

  void setQuantity(PickupLine line, int quantity) {
    _quantities[line.componentId] = quantity;
    changed();
  }

  @override
  void fillAll() {
    for (final line in lines) {
      _quantities[line.componentId] = line.pickable;
    }
    changed();
  }

  @override
  int get total => lines.fold(0, (sum, line) => sum + quantityOf(line));

  @override
  bool get fits => lines.every((line) => quantityOf(line) <= line.pickable);

  @override
  DateTime get today => _targets!.today;

  List<PickupLine> get _filled => [
    for (final line in lines)
      if (quantityOf(line) > 0) line,
  ];

  @override
  PickupDraft draft(String remark) {
    final target = _target!;
    return PickupDraft(
      requestId: newUuid(),
      planId: target.planId!,
      etag: target.etag,
      merged: target.merged,
      date: date,
      remark: remark.trim(),
      quantities: {
        for (final line in _filled) line.componentId: quantityOf(line),
      },
      printLineIds: {
        for (final line in _filled) line.componentId: line.printLineId,
      },
    );
  }

  @override
  RecordSummary summary() {
    final target = _target!;
    return RecordSummary(
      productName: target.productName,
      colorName: target.colorName,
      taskNumber: target.taskNumber,
      from: printer!.name,
      to: target.factoryNames.join(OutsourcingStrings.separator),
      orderNumber: target.orderNumber,
      unit: commonUnit(_filled.map((line) => line.unit)),
      date: date,
      total: total,
      lines: [
        for (final line in _filled)
          (name: target.nameOf(line), color: '', quantity: quantityOf(line)),
      ],
    );
  }
}
