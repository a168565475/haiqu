import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../design/components/components.dart';
import 'order_detail.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'strings.dart';

/// 只看不改，底下没有按钮。
class SewingOrderPage extends ConsumerWidget {
  /// 合单的显示整单，给哪一款的编号都一样。
  const SewingOrderPage(this.id, {super.key}) : _whole = true;

  /// 只看合单里的这一个颜色。
  const SewingOrderPage.color(this.id, {super.key}) : _whole = false;

  final String id;
  final bool _whole;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return OrderDetail(
      title: OutsourcingStrings.sewingOrder,
      order: _whole
          ? ref.watch(wholeSewingOrderProvider(id))
          : ref
                .watch(sewingOrderProvider(id))
                .whenData((order) => WholeOrder([order])),
      reload: () => _whole
          ? reloadOrders(
              ref,
              orders: sewingOrderProvider,
              shown: wholeSewingOrderProvider(id),
            )
          : reloadOrders(
              ref,
              orders: sewingOrderProvider(id),
              shown: sewingOrderProvider(id),
            ),
      sections: (order) {
        final hero = order.head.hero(
          doneLabel: OutsourcingStrings.returned,
          outOfLabel: OutsourcingStrings.planned,
          missing: order.missing,
        );
        return order.merged
            ? [
                ColorTickets(
                  hero: hero,
                  order: order,
                  onOpen: (id) => context.openPage(SewingOrderPage.color(id)),
                ),
              ]
            : [hero, ..._sections(order.parts.single)];
      },
    );
  }

  List<Widget> _sections(SewingOrder order) => [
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
  ];
}
