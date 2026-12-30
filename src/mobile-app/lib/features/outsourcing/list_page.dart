import 'dart:async';
import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import '../../design/icons.dart';
import 'list_controller.dart';
import 'order_view.dart';
import 'outsourcing_api.dart';
import 'search_page.dart';
import 'strings.dart';
import 'warehouse_view.dart';

class OutsourcingListPage extends ConsumerStatefulWidget {
  const OutsourcingListPage({
    super.key,
    this.initialCode,
    this.overdue = false,
  });

  /// 一进来在哪个工艺；这个人看不到就是第一个。没给时看 [overdue]：
  /// 只看超期的开第一个有超期单的，不然点了看板却说没有超期的；别的开第一个。
  final String? initialCode;

  /// 一进来“只看超期”勾没勾。
  final bool overdue;

  @override
  ConsumerState<OutsourcingListPage> createState() =>
      _OutsourcingListPageState();
}

class _OutsourcingListPageState extends ConsumerState<OutsourcingListPage> {
  late final _list = OrderListController(
    ref.read(apiClientProvider),
    overdue: widget.overdue,
    warehouse: ref.read(warehouseViewProvider),
  );
  final _scroll = ScrollController();
  late String? _code = widget.initialCode;

  /// 还不知道该开哪个时是空的。
  int? get _selected => _code == null && widget.overdue
      ? null
      : max(0, _list.crafts.indexWhere((craft) => craft.code == _code));

  @override
  void initState() {
    super.initState();
    if (_code == null && widget.overdue) _list.addListener(_settleCraft);
    unawaited(_list.load());
  }

  /// 第一次取到以后定下来，后来数变了也不跳走。
  void _settleCraft() {
    final first = _list.firstWithOrders;
    if (_code == null && first == null) return;
    _list.removeListener(_settleCraft);
    if (_code == null) setState(() => _code = _list.crafts[first!].code);
  }

  @override
  void dispose() {
    _list.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _toTop() {
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  void _select(int index) {
    _toTop();
    setState(() => _code = _list.crafts[index].code);
  }

  void _toggle(bool overdue) {
    _toTop();
    unawaited(_list.setOverdue(overdue));
  }

  Future<void> _open(OrderRow row) async {
    await context.openTarget(row.target);
    if (mounted) await _list.load();
  }

  Future<void> _search() async {
    await context.openPage(const OutsourcingSearchPage());
    if (mounted) await _list.load();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(listenable: _list, builder: (_, _) => _page());
  }

  Widget _page() {
    final crafts = _list.crafts;
    final feed = _list.feedOf(_selected);
    return AppPage(
      controller: _scroll,
      onRefresh: _list.load,
      onNearEnd: () => _list.more(_selected),
      header: Column(
        children: [
          NavBar(
            title: OutsourcingStrings.title,
            onBack: () => Navigator.pop(context),
            line: crafts.isEmpty ? NavLine.always : NavLine.none,
            icon: AppIcons.search,
            onIcon: _search,
          ),
          if (crafts.isNotEmpty)
            SubTabs(
              items: [
                for (final (index, craft) in crafts.indexed)
                  SubTab(craft.name, _list.feedOf(index)?.total),
              ],
              selected: _selected,
              onTap: _select,
            ),
        ],
      ),
      children: [
        ChipBar(
          children: [
            ToggleChip(
              label: OutsourcingStrings.onlyOverdue,
              on: _list.overdue,
              onChanged: _toggle,
            ),
          ],
        ),
        if (_list.failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _list.load,
          )
        else if (feed != null && feed.rows.isEmpty)
          EmptyState(
            _list.overdue
                ? OutsourcingStrings.nothingOverdue
                : OutsourcingStrings.nothing,
          )
        else if (feed != null)
          TicketList(
            children: [
              for (final row in feed.rows) row.ticket(onTap: () => _open(row)),
            ],
          ),
      ],
    );
  }
}
