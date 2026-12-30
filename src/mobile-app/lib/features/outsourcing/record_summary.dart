import 'outsourcing_api.dart';
import 'strings.dart';

/// 登记的一行。[color] 是合单里的哪个颜色，不是合单的是空的。
typedef SummaryLine = ({String name, String color, int quantity});

/// 登记了什么：成功页和“上次那一笔”都照它显示，能存成 JSON。
class RecordSummary {
  RecordSummary({
    this.kind = RecordKind.pickup,
    required this.productName,
    required this.colorName,
    required this.taskNumber,
    this.from = '',
    required this.to,
    this.orderNumber = '',
    required this.unit,
    required this.date,
    required this.total,
    required this.lines,
  });

  /// 键名是第 2 步只有拉货时定的，手机上存着的还要读得出来，不改。
  factory RecordSummary.fromJson(Json json) => RecordSummary(
    kind: RecordKind.values.byName(json['kind'] as String? ?? 'pickup'),
    productName: json['product_name'] as String,
    colorName: json['color_name'] as String,
    taskNumber: json['task_number'] as String,
    from: json['from_factory'] as String,
    to: json['to_factories'] as String,
    orderNumber: json['order_number'] as String,
    unit: json['unit'] as String,
    date: DateTime.parse(json['date'] as String),
    total: json['total'] as int,
    lines: [
      for (final line in (json['lines'] as List).cast<Json>())
        (
          name: line['name'] as String,
          color: line['color'] as String? ?? '',
          quantity: line['quantity'] as int,
        ),
    ],
  );

  final RecordKind kind;
  final String productName;
  final String colorName;
  final String taskNumber;

  /// 拉货是丝印厂，发料是裁床，回货没有。
  final String from;

  /// 拉货、发料是送到的车缝厂，回货是入的仓。
  final String to;

  /// 拉货送到的车缝单号，别的没有。
  final String orderNumber;

  /// 几行单位不一样时是空的。
  final String unit;
  final DateTime date;
  final int total;
  final List<SummaryLine> lines;

  /// “拉走 1000 件”“发出 2000 片”“回货 650 件”。
  String get what => switch (kind) {
    RecordKind.pickup => OutsourcingStrings.pickedUp(total, unit),
    RecordKind.dispatch => OutsourcingStrings.sent(total, unit),
    RecordKind.receipt => OutsourcingStrings.received(total, unit),
  };

  /// 从哪到哪、哪一天。
  String get where => kind == RecordKind.receipt
      ? OutsourcingStrings.lastInto(to, date)
      : OutsourcingStrings.lastWhere(from, to, date);

  String get dateLabel => switch (kind) {
    RecordKind.pickup => OutsourcingStrings.pickupDate,
    RecordKind.dispatch => OutsourcingStrings.dispatchDate,
    RecordKind.receipt => OutsourcingStrings.receiptDate,
  };

  Json toJson() => {
    'kind': kind.name,
    'product_name': productName,
    'color_name': colorName,
    'task_number': taskNumber,
    'from_factory': from,
    'to_factories': to,
    'order_number': orderNumber,
    'unit': unit,
    'date': isoDate(date),
    'total': total,
    'lines': [
      for (final line in lines)
        {'name': line.name, 'color': line.color, 'quantity': line.quantity},
    ],
  };
}
