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
}
