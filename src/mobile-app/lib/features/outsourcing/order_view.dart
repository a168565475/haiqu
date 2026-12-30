import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'strings.dart';

extension OrderView on OrderRow {
  /// 交期那个位置的字：超几天，哪天交；结束了的写结束了。
  String get side => cancelled
      ? OutsourcingStrings.cancelled
      : ended
      ? OutsourcingStrings.ended
      : overdueDays > 0
      ? OutsourcingStrings.overdue(overdueDays)
      : dueDate == null
      ? ''
      : OutsourcingStrings.due(dueDate!);

  /// 超期的是红牌子。
  String get tone => !ended && overdueDays > 0 ? 'danger' : '';

  String get factories => factoryNames.join(OutsourcingStrings.separator);

  OrderHero hero({
    required String doneLabel,
    required String outOfLabel,
    required int missing,
  }) => OrderHero(
    name: productName,
    soft: colorName,
    number: taskNumber,
    factories: factories,
    done: done,
    doneLabel: doneLabel,
    outOf: outOf,
    outOfLabel: outOfLabel,
    missing: missing,
    missingLabel: OutsourcingStrings.missing,
    side: side,
    tone: tone,
  );

  OrderTicket ticket({required VoidCallback onTap}) => OrderTicket(
    name: productName,
    soft: colorName,
    number: taskNumber,
    factories: factories,
    done: done,
    outOf: outOf,
    side: side,
    tone: tone,
    onTap: onTap,
  );

  /// 合单里的一个颜色：单号都一样，不再写。加工厂、交期各色不一样时才写。
  OrderTicket colorTicket(
    ({String name, String soft}) name, {
    required bool factories,
    required bool side,
    required VoidCallback onTap,
  }) => OrderTicket(
    name: name.name,
    soft: name.soft,
    number: '',
    factories: factories ? this.factories : '',
    done: done,
    outOf: outOf,
    side: side ? this.side : '',
    tone: tone,
    onTap: onTap,
  );
}
