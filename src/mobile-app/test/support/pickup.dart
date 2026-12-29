import 'package:erp/design/components/components.dart';
import 'package:erp/features/outsourcing/printing_order_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'fake_adapter.dart';
import 'open_page.dart';
import 'outsourcing.dart';

/// 设计稿 `11` 左的三张：两张能送，一张还没有车缝单。
/// 宏达印花没有可拉的，但有它在，“从”那一行就带箭头。
final drawnTargets = [
  pickupTarget(
    lines: [
      pickupLine('坐布', 400),
      pickupLine('靠背', 400),
      pickupLine('扶手套', 280),
      pickupLine('收纳袋', 150),
      pickupLine('坐布', 0, factory: '宏达印花'),
    ],
  ),
  pickupTarget(
    planId: 's-0102',
    number: 'CF-2612-0102',
    color: '军绿',
    factories: ['顺发车缝', '陈师傅'],
    lines: [pickupLine('坐布', 600)],
  ),
  pickupTarget(planId: null, color: '黑', reason: '还没有车缝单', lines: []),
];

/// 登记拉货这一页在测试里怎么填、怎么看。
extension PickupTester on WidgetTester {
  /// 从丝印单点“登记拉货”进来。[reply] 是几个去向，或者整个回应。
  Future<FakeAdapter> openPickup(
    Object reply, {
    String today = '2026-12-29',
  }) async {
    final server = signedInServer()
      ..on(printing, dataReply(printingDetail()))
      ..on(
        targets,
        reply is List<Map<String, Object?>>
            ? targetsReply(reply, today: today)
            : reply,
      );
    await openOver(server, const PrintingOrderPage('p-0147'));
    await tap(find.text('登记拉货'));
    await settle();
    return server;
  }

  /// 在弹出来的“送到”里选这个颜色的。
  Future<void> choose(String color) async {
    await tap(
      find.descendant(
        of: find.byType(PickRow),
        matching: find.textContaining(color),
      ),
    );
    await settle();
  }

  Finder quantityOf(String name) => find.descendant(
    of: find.byWidgetPredicate(
      (widget) => widget is QtyRow && widget.label == name,
    ),
    matching: find.byType(EditableText),
  );

  Future<void> fill(Map<String, int> quantities) async {
    for (final MapEntry(:key, :value) in quantities.entries) {
      await enterText(quantityOf(key), '$value');
    }
    await pump();
  }

  Future<void> submit() async {
    await tap(
      find.descendant(
        of: find.byType(BottomBar),
        matching: find.byType(PrimaryButton),
      ),
    );
    await settle();
  }

  Map<String, int> get quantities => {
    for (final row in widgetList<QtyRow>(find.byType(QtyRow)))
      row.label: row.value,
  };

  int? get sum => widget<BottomBar>(find.byType(BottomBar)).sum;

  bool get canSubmit =>
      widget<PrimaryButton>(find.byType(PrimaryButton)).onPressed != null;

  KvRow row(String label) => widget<KvRow>(
    find.byWidgetPredicate(
      (widget) => widget is KvRow && widget.label == label,
    ),
  );

  List<String> valueOf(String label) => [
    for (final part in row(label).value!) part.text,
  ];

  (String, String, String) get titleBlock {
    final block = widget<TitleBlock>(find.byType(TitleBlock));
    return (block.name, block.soft, block.number);
  }
}
