import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'order_feed.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'strings.dart';
import 'warehouse_view.dart';

/// 停手这么久才去搜。
const _pause = Duration(milliseconds: 400);

/// 在全部单子里搜，结束了的也搜得到，结果按工艺分段。
class OutsourcingSearchPage extends ConsumerStatefulWidget {
  const OutsourcingSearchPage({super.key});

  @override
  ConsumerState<OutsourcingSearchPage> createState() =>
      _OutsourcingSearchPageState();
}

class _OutsourcingSearchPageState extends ConsumerState<OutsourcingSearchPage> {
  final _input = TextEditingController();
  Timer? _waiting;
  OrderFeed? _found;
  bool _failed = false;
  bool _gettingMore = false;

  /// 第几次搜。后来又搜了一次的，前面那次回来就不要了。
  int _round = 0;

  @override
  void dispose() {
    _waiting?.cancel();
    _input.dispose();
    super.dispose();
  }

  void _typed(String text) {
    _waiting?.cancel();
    if (text.trim().isNotEmpty) {
      _waiting = Timer(_pause, _search);
      return;
    }
    _round++;
    setState(() {
      _found = null;
      _failed = false;
    });
  }

  Future<void> _search() {
    final words = _input.text.trim();
    return _show(() => OrderFeed.load((page) => _fetch(words, page)));
  }

  /// 手机上只有丝印、车缝两种单，别的工艺搜到了也不列。仓库那条路看不了丝印单。
  Future<OrderPage> _fetch(String words, int page) async {
    final warehouse = ref.read(warehouseViewProvider);
    final found = await fetchOrders(
      ref.read(apiClientProvider),
      search: words,
      warehouse: warehouse,
      page: page,
    );
    return OrderPage(
      rows: [
        for (final row in found.rows)
          if (row.craftCode == sewingCode ||
              row.craftCode == printingCode && !warehouse)
            row,
      ],
      total: found.total,
      hasMore: found.hasMore,
    );
  }

  Future<void> _show(Future<OrderFeed> Function() load) async {
    final round = ++_round;
    OrderFeed? found;
    var failed = false;
    try {
      found = await load();
    } on StaleError {
      return;
    } catch (_) {
      failed = true;
    }
    if (!mounted || round != _round) return;
    setState(() {
      _found = found;
      _failed = failed;
    });
  }

  Future<void> _more() async {
    final found = _found;
    if (found == null || !found.hasMore || _gettingMore) return;
    _gettingMore = true;
    try {
      final longer = await found.more();
      // 等的时候又搜过了，这是接在旧的后面的，不要。
      if (mounted && identical(_found, found)) setState(() => _found = longer);
    } on ApiError {
      return;
    } finally {
      _gettingMore = false;
    }
  }

  Future<void> _open(OrderRow row) async {
    // 回来时不再弹键盘挡住结果。
    FocusManager.instance.primaryFocus?.unfocus();
    await context.openTarget(row.target);
    final found = _found;
    if (mounted && found != null) await _show(found.again);
  }

  @override
  Widget build(BuildContext context) {
    final rows = _found?.rows ?? const <OrderRow>[];
    return AppPage(
      onNearEnd: _more,
      header: NavBar.search(
        controller: _input,
        hint: OutsourcingStrings.searchHint,
        onBack: () => Navigator.pop(context),
        onChanged: _typed,
        autofocus: true,
      ),
      children: [
        for (final code in const [printingCode, sewingCode])
          if (rows.where((row) => row.craftCode == code).toList()
              case final group when group.isNotEmpty)
            TicketList(
              title: group.first.craftName,
              children: [
                for (final row in group) row.ticket(onTap: () => _open(row)),
              ],
            ),
        if (_failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _search,
          )
        else if (_found != null && rows.isEmpty)
          const EmptyState(OutsourcingStrings.notFound),
      ],
    );
  }
}
