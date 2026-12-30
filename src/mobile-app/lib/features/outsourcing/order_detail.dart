import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'strings.dart';
import 'warehouse_view.dart';

final printingOrderProvider = FutureProvider.family<PrintingOrder, String>(
  (ref, id) => fetchPrintingOrder(ref.watch(apiClientProvider), id),
  isAutoDispose: true,
  retry: (_, _) => null,
);

final sewingOrderProvider = FutureProvider.family<SewingOrder, String>(
  (ref, id) => fetchSewingOrder(
    ref.watch(apiClientProvider),
    id,
    warehouse: ref.watch(warehouseViewProvider),
  ),
  isAutoDispose: true,
  retry: (_, _) => null,
);

/// 整张单：合单的把每一款都取回来，有一款没取到就算没取到。
final wholePrintingOrderProvider =
    FutureProvider.family<WholeOrder<PrintingOrder>, String>(
      (ref, id) => _whole(ref, id, printingOrderProvider.call),
      isAutoDispose: true,
      retry: (_, _) => null,
    );

final wholeSewingOrderProvider =
    FutureProvider.family<WholeOrder<SewingOrder>, String>(
      (ref, id) => _whole(ref, id, sewingOrderProvider.call),
      isAutoDispose: true,
      retry: (_, _) => null,
    );

Future<WholeOrder<T>> _whole<T extends OrderDetails>(
  Ref ref,
  String id,
  FutureProvider<T> Function(String id) one,
) async {
  final opened = await ref.watch(one(id).future);
  if (opened.colors.length < 2) return WholeOrder([opened]);
  return WholeOrder(
    await Future.wait([
      for (final color in opened.colors) ref.watch(one(color.id).future),
    ]),
  );
}

/// 重取，取完才算完。取不到不抛错，页面自己会显示“没连上”。
///
/// [orders] 是一款一款取的那一组，开着的都重取；[shown] 是页面上看着的。
Future<void> reloadOrders<T>(
  WidgetRef ref, {
  required ProviderOrFamily orders,
  required FutureProvider<T> shown,
}) async {
  ref.invalidate(orders);
  await ref.read(shown.future).then((_) {}, onError: (_) {});
}

/// 丝印单、车缝单共用的架子：下拉重取，取不到时“没连上”。
class OrderDetail<T> extends StatelessWidget {
  const OrderDetail({
    super.key,
    required this.title,
    required this.order,
    required this.reload,
    required this.sections,
    this.bottom,
  });

  final String title;
  final AsyncValue<T> order;
  final Future<void> Function() reload;
  final List<Widget> Function(T order) sections;
  final Widget? Function(T order)? bottom;

  @override
  Widget build(BuildContext context) {
    final order = this.order.hasError ? null : this.order.value;
    return AppPage(
      header: NavBar(
        title: title,
        onBack: () => Navigator.pop(context),
        line: NavLine.whenScrolled,
      ),
      onRefresh: reload,
      bottom: order == null ? null : bottom?.call(order),
      children: [
        if (order != null) SectionList(children: sections(order)),
        if (this.order.hasError)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: reload,
          ),
      ],
    );
  }
}

/// 合单的整单页：头是整单的，下面每个颜色一张，点了进它自己的单子页。
class ColorTickets<T extends OrderDetails> extends StatelessWidget {
  const ColorTickets({
    super.key,
    required this.hero,
    required this.order,
    required this.onOpen,
  });

  final OrderHero hero;
  final WholeOrder<T> order;
  final ValueChanged<String> onOpen;

  @override
  Widget build(BuildContext context) {
    final heads = [for (final part in order.parts) part.head];
    // 每个颜色都一样的，头上写过了，不再写。
    bool differ(String Function(OrderRow head) read) =>
        heads.map(read).toSet().length > 1;
    final factories = differ((head) => head.factories);
    final side = differ((head) => head.side);
    return Column(
      children: [
        hero,
        const SectionBlock(
          title: OutsourcingStrings.colors,
          gutter: true,
          children: [],
        ),
        TicketList(
          children: [
            for (final part in order.parts)
              part.head.colorTicket(
                order.nameOf(part),
                factories: factories,
                side: side,
                onTap: () => onOpen(part.head.id),
              ),
          ],
        ),
      ],
    );
  }
}

/// 拉货、回货、发料记录：一行一笔，标题带条数。
class RecordSection extends StatelessWidget {
  const RecordSection({super.key, required this.title, required this.records});

  final String title;
  final List<RecordRow> records;

  @override
  Widget build(BuildContext context) {
    return SectionBlock(
      title: title,
      count: records.length,
      children: [
        for (final record in records)
          ListRow(
            title: record.title,
            sub: record.sub,
            subNumber: record.number,
            side: OutsourcingStrings.day(record.date),
          ),
      ],
    );
  }
}
