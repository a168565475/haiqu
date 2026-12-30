import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'printing_order_page.dart';
import 'sewing_order_page.dart';
import 'strings.dart';
import 'warehouse_view.dart';

/// 只知道编号的外发单：先看它是丝印单还是车缝单，再打开那一种。
/// 喷塑这些手机上没有的，写一句。
class OrderByIdPage extends ConsumerStatefulWidget {
  const OrderByIdPage(this.id, {super.key});

  final String id;

  @override
  ConsumerState<OrderByIdPage> createState() => _OrderByIdPageState();
}

class _OrderByIdPageState extends ConsumerState<OrderByIdPage> {
  OrderKind? _kind;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_look());
  }

  Future<void> _look() async {
    OrderKind? kind;
    try {
      kind = await fetchOrderKind(
        ref.read(apiClientProvider),
        widget.id,
        warehouse: ref.read(warehouseViewProvider),
      );
    } catch (_) {
      kind = null;
    }
    if (!mounted) return;
    setState(() {
      _kind = kind;
      _failed = kind == null;
    });
  }

  @override
  Widget build(BuildContext context) => switch (_kind) {
    OrderKind.printing => PrintingOrderPage(widget.id),
    OrderKind.sewing => SewingOrderPage(widget.id),
    _ => AppPage(
      header: NavBar(title: '', onBack: () => Navigator.pop(context)),
      children: [
        if (_kind != null) const EmptyState(OutsourcingStrings.onComputer),
        if (_failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _look,
          ),
      ],
    ),
  };
}
