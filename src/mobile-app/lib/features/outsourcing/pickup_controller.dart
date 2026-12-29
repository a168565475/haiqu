import 'package:flutter/foundation.dart';

import '../../core/api_client.dart';
import '../../core/api_error.dart';
import '../../core/uuid.dart';
import 'outsourcing_api.dart';
import 'strings.dart';

/// 登记了什么：成功页和“上次那一笔”都照它显示，能存成 JSON。
class PickupSummary {
  PickupSummary({
    required this.productName,
    required this.colorName,
    required this.taskNumber,
    required this.fromFactory,
    required this.toFactories,
    required this.orderNumber,
    required this.unit,
    required this.date,
    required this.total,
    required this.lines,
  });

  factory PickupSummary.fromJson(Json json) => PickupSummary(
    productName: json['product_name'] as String,
    colorName: json['color_name'] as String,
    taskNumber: json['task_number'] as String,
    fromFactory: json['from_factory'] as String,
    toFactories: json['to_factories'] as String,
    orderNumber: json['order_number'] as String,
    unit: json['unit'] as String,
    date: DateTime.parse(json['date'] as String),
    total: json['total'] as int,
    lines: [
      for (final line in (json['lines'] as List).cast<Json>())
        (name: line['name'] as String, quantity: line['quantity'] as int),
    ],
  );

  final String productName;
  final String colorName;
  final String taskNumber;
  final String fromFactory;
  final String toFactories;

  /// 送到的车缝单号。
  final String orderNumber;

  /// 几种裁片单位不一样时是空的。
  final String unit;
  final DateTime date;
  final int total;
  final List<({String name, int quantity})> lines;

  Json toJson() => {
    'product_name': productName,
    'color_name': colorName,
    'task_number': taskNumber,
    'from_factory': fromFactory,
    'to_factories': toFactories,
    'order_number': orderNumber,
    'unit': unit,
    'date': isoDate(date),
    'total': total,
    'lines': [
      for (final line in lines) {'name': line.name, 'quantity': line.quantity},
    ],
  };
}

/// 一家丝印厂，和它那里一共可拉多少。
typedef Printer = ({String id, String name, int pickable});

/// 登记拉货这一页：能送到哪、选了哪张、每种裁片填了多少。
class PickupForm extends ChangeNotifier {
  PickupForm(this._api, this._printingOrderId);

  final ApiClient _api;
  final String _printingOrderId;

  PickupTargets? _targets;
  PickupTarget? _target;
  String? _printer;
  DateTime? _date;
  bool _failed = false;
  bool _sending = false;
  bool _unanswered = false;
  bool _disposed = false;

  /// 裁片 → 数量，只管选着的这家丝印厂的。
  final _quantities = <String, int>{};

  bool get failed => _failed;

  /// 发出去了没收到结果，只能原样再发一次。
  bool get unanswered => _unanswered;

  /// 在路上，或者没收到结果：填的都不能改，改了再发就成了另一笔。
  bool get locked => _sending || _unanswered;
  List<PickupTarget> get targets => _targets?.targets ?? const [];

  /// 送到哪张车缝单，还没选就是空的。
  PickupTarget? get target => _target;

  /// 除了选着的，还有别的能送时才用得着选。
  bool get canChangeTarget => targets.any(
    (target) => target.available && target.planId != _target?.planId,
  );

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  /// 上一笔还没弄清，去向先不取。
  void fail() {
    _failed = true;
    _changed();
  }

  /// 能送的只有一张就直接选上。已经选了的再取一次，填的数留着。
  Future<void> load() async {
    try {
      final targets = await fetchPickupTargets(_api, _printingOrderId);
      _targets = targets;
      _failed = false;
      _date ??= targets.today;
      _target = targets.targets
          .where((target) => target.planId == _target?.planId)
          .where((target) => target.planId != null)
          .firstOrNull;
      final open = targets.targets.where((target) => target.available);
      if (_target == null && open.length == 1) _select(open.single);
    } on StaleError {
      return;
    } catch (_) {
      _failed = true;
    }
    _changed();
  }

  void choose(PickupTarget target) {
    if (target.planId == _target?.planId) return;
    _select(target);
    _changed();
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
    _changed();
  }

  /// 选着的那家丝印厂的裁片，一种一行。
  List<PickupLine> get lines => [
    for (final line in _target?.lines ?? const <PickupLine>[])
      if (line.sourceFactoryId == _printer) line,
  ];

  int quantityOf(PickupLine line) => _quantities[line.componentId] ?? 0;

  void setQuantity(PickupLine line, int quantity) {
    _quantities[line.componentId] = quantity;
    _changed();
  }

  void fillAll() {
    for (final line in lines) {
      _quantities[line.componentId] = line.pickable;
    }
    _changed();
  }

  int get total => lines.fold(0, (sum, line) => sum + quantityOf(line));

  bool get _over => lines.any((line) => quantityOf(line) > line.pickable);

  bool get canSubmit => total > 0 && !_over && !_sending;

  /// 开始发、发完有了结果时调。[answered] 是服务器回话了没有。
  void sendingStarted() {
    _sending = true;
    _changed();
  }

  void sendingEnded({required bool answered}) {
    _sending = false;
    _unanswered = !answered;
    _changed();
  }

  /// 服务器的今天。
  DateTime get today => _targets!.today;

  DateTime get date => _date!;

  set date(DateTime value) {
    _date = value;
    _changed();
  }

  List<PickupLine> get _filled => [
    for (final line in lines)
      if (quantityOf(line) > 0) line,
  ];

  /// 填好的这一笔，每次都是新的编号。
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

  PickupSummary summary() {
    final target = _target!;
    final units = {for (final line in _filled) line.unit};
    return PickupSummary(
      productName: target.productName,
      colorName: target.colorName,
      taskNumber: target.taskNumber,
      fromFactory: printer!.name,
      toFactories: target.factoryNames.join(OutsourcingStrings.separator),
      orderNumber: target.orderNumber,
      unit: units.length == 1 ? units.single : '',
      date: date,
      total: total,
      lines: [
        for (final line in _filled)
          (name: target.nameOf(line), quantity: quantityOf(line)),
      ],
    );
  }
}
