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

class OutsourcingListPage extends ConsumerStatefulWidget {
  const OutsourcingListPage({
    super.key,
    this.initialCode,
    this.overdue = false,
  });

  /// 一进来在哪个工艺；没给，或者这个人看不到，就是第一个。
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
  );
  final _scroll = ScrollController();
  late String? _code = widget.initialCode;

  int get _selected =>
      max(0, _list.crafts.indexWhere((craft) => craft.code == _code));

  @override
  void initState() {
    super.initState();
    unawaited(_list.load());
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
