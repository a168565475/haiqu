import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/session.dart';
import '../../design/components/components.dart';
import 'order_detail.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'pickup_page.dart';
import 'strings.dart';

/// 看着这张单的时候才留着；登记完拉货由成功页叫它重取。
final printingOrderProvider = FutureProvider.family<PrintingOrder, String>(
  (ref, id) => fetchPrintingOrder(ref.watch(apiClientProvider), id),
  isAutoDispose: true,
  retry: (_, _) => null,
);

class PrintingOrderPage extends ConsumerWidget {
  const PrintingOrderPage(this.id, {super.key});

  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = printingOrderProvider(id);

    Future<void> reload() async {
      ref.invalidate(provider);
      // 取不到时页面自己会显示“没连上”。
      await ref.read(provider.future).then((_) {}, onError: (_) {});
    }

    Future<void> pickUp() async {
      await context.openPage(PickupPage(printingOrderId: id));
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
