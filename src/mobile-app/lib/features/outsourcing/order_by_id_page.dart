import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'printing_order_page.dart';
import 'sewing_order_page.dart';
import 'warehouse_view.dart';

/// 只知道编号的外发单：先看它是丝印单还是车缝单，再打开那一种。
class OrderByIdPage extends ConsumerStatefulWidget {
  const OrderByIdPage(this.id, {super.key});

  final String id;

  @override
  ConsumerState<OrderByIdPage> createState() => _OrderByIdPageState();
}

class _OrderByIdPageState extends ConsumerState<OrderByIdPage> {
  bool? _printing;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_look());
  }

  Future<void> _look() async {
    bool? printing;
    try {
      printing = await isPrintingOrder(
        ref.read(apiClientProvider),
        widget.id,
        warehouse: ref.read(warehouseViewProvider),
      );
    } catch (_) {
      printing = null;
    }
    if (!mounted) return;
    setState(() {
      _printing = printing;
      _failed = printing == null;
    });
  }

  @override
  Widget build(BuildContext context) => switch (_printing) {
    true => PrintingOrderPage(widget.id),
    false => SewingOrderPage(widget.id),
    null => AppPage(
      header: NavBar(title: '', onBack: () => Navigator.pop(context)),
      children: [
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
