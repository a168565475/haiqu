import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../design/components/components.dart';
import 'order_detail.dart';
import 'order_view.dart';
import 'pending_pickup.dart';
import 'pickup_page.dart';
import 'strings.dart';

class PrintingOrderPage extends ConsumerWidget {
  const PrintingOrderPage(this.id, {super.key});

  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = printingOrderProvider(id);

    Future<void> reload() => reloadOrder(ref, provider);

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
      order: ref.watch(provider),
      reload: reload,
      bottom: (order) => order.canPickup
          ? BottomBar(
              child: PrimaryButton(
                label: OutsourcingStrings.pickup,
                onPressed: pickUp,
              ),
            )
          : null,
      sections: (order) => [
        order.head.hero(
          doneLabel: OutsourcingStrings.returned,
          outOfLabel: OutsourcingStrings.dispatched,
          missing: order.missing,
        ),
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
          RecordSection(
            title: OutsourcingStrings.pickups,
            records: order.pickups,
          ),
      ],
    );
  }
}
