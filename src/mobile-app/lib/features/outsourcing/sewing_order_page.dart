import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../design/components/components.dart';
import 'order_detail.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'strings.dart';

final _sewingOrderProvider = FutureProvider.family<SewingOrder, String>(
  (ref, id) => fetchSewingOrder(ref.watch(apiClientProvider), id),
  isAutoDispose: true,
  retry: (_, _) => null,
);

/// 只看不改，底下没有按钮。
class SewingOrderPage extends ConsumerWidget {
  const SewingOrderPage(this.id, {super.key});

  final String id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = _sewingOrderProvider(id);

    Future<void> reload() async {
      ref.invalidate(provider);
      await ref.read(provider.future).then((_) {}, onError: (_) {});
    }

    return OrderDetail(
      title: OutsourcingStrings.sewingOrder,
      order: ref.watch(provider),
      reload: reload,
      sections: (order) => [
        order.head.hero(
          doneLabel: OutsourcingStrings.returned,
          outOfLabel: OutsourcingStrings.planned,
          missing: order.missing,
        ),
        SectionBlock(
          title: OutsourcingStrings.part,
          children: [
            DetailTable(
              columns: const [
                '',
                OutsourcingStrings.planned,
                OutsourcingStrings.returned,
                OutsourcingStrings.missing,
              ],
              rows: [
                for (final part in order.parts)
                  TableLine(
                    part.name,
                    sub: part.sub,
                    values: [part.planned, part.returned],
                    missing: part.missing,
                  ),
              ],
            ),
          ],
        ),
        if (order.pieces.isNotEmpty)
          SectionBlock(
            title: OutsourcingStrings.sentPieces,
            children: [
              DetailTable(
                columns: const [
                  '',
                  OutsourcingStrings.toSend,
                  OutsourcingStrings.dispatched,
                ],
                rows: [
                  for (final piece in order.pieces)
                    TableLine(
                      piece.name,
                      sub: piece.sub,
                      values: [piece.planned, piece.sent],
                    ),
                ],
              ),
            ],
          ),
        if (order.receipts.isNotEmpty)
          RecordSection(
            title: OutsourcingStrings.receipts,
            records: order.receipts,
          ),
        if (order.dispatches.isNotEmpty)
          RecordSection(
            title: OutsourcingStrings.dispatches,
            records: order.dispatches,
          ),
      ],
    );
  }
}
