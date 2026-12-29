import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'strings.dart';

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
