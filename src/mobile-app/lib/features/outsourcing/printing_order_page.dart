import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../design/components/components.dart';
import 'order_detail.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'pending_pickup.dart';
import 'pickup_page.dart';
import 'strings.dart';

class PrintingOrderPage extends ConsumerWidget {
  /// 合单的显示整单，给哪一款的编号都一样。
  const PrintingOrderPage(this.id, {super.key}) : _whole = true;

  /// 只看合单里的这一个颜色。
  const PrintingOrderPage.color(this.id, {super.key}) : _whole = false;

  final String id;
  final bool _whole;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    Future<void> reload() => _whole
        ? reloadOrders(
            ref,
            orders: printingOrderProvider,
            shown: wholePrintingOrderProvider(id),
          )
        : reloadOrders(
            ref,
            orders: printingOrderProvider(id),
            shown: printingOrderProvider(id),
          );

    Future<void> pickUp() async {
      await context.openPage(PickupPage(printingOrderId: id));
      if (!context.mounted) return;
      // 没等到结果就返回的，在这里告诉他登记上没有。
      await resolvePendingPickup(
        context,
        ref,
        show: (page) => context.openPage(page).ignore(),
      );
      if (context.mounted) await reload();
    }

    return OrderDetail(
      title: OutsourcingStrings.printingOrder,
      order: _whole
          ? ref.watch(wholePrintingOrderProvider(id))
          : ref
                .watch(printingOrderProvider(id))
                .whenData((order) => WholeOrder([order])),
      reload: reload,
      bottom: (order) => order.parts.any((part) => part.canPickup)
          ? BottomBar(
              child: PrimaryButton(
                label: OutsourcingStrings.pickup,
                onPressed: pickUp,
              ),
            )
          : null,
      sections: (order) {
        final hero = order.head.hero(
          doneLabel: OutsourcingStrings.returned,
          outOfLabel: OutsourcingStrings.dispatched,
          missing: order.missing,
        );
        return order.merged
            ? [
                ColorTickets(
                  hero: hero,
                  order: order,
                  onOpen: (id) => context.openPage(PrintingOrderPage.color(id)),
                ),
              ]
            : [hero, ..._sections(order.parts.single)];
      },
    );
  }

  List<Widget> _sections(PrintingOrder order) => [
    SectionBlock(
      title: OutsourcingStrings.pieces,
      children: [
        DetailTable(
          columns: const [
            OutsourcingStrings.part,
            OutsourcingStrings.dispatched,
            OutsourcingStrings.returned,
            OutsourcingStrings.missing,
          ],
          rows: [
            for (final piece in order.pieces)
              TableLine(
                piece.name,
                values: [piece.sent, piece.returned],
                missing: piece.missing,
              ),
          ],
        ),
      ],
    ),
    if (order.pickups.isNotEmpty)
      RecordSection(title: OutsourcingStrings.pickups, records: order.pickups),
  ];
}
