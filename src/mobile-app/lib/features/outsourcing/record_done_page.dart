import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';
import 'order_detail.dart';
import 'outsourcing_api.dart';
import 'record_summary.dart';
import 'strings.dart';

/// 登记成功。拉货会挂应付，回货当场进库存，手机上又不能改，所以整页让人看清登记
/// 了什么。下面压着的总是那张单：点“完成”、按返回都回到那里，单子重取。
class RecordDonePage extends ConsumerWidget {
  const RecordDonePage(this.summary, {super.key});

  final RecordSummary summary;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return PopScope(
      onPopInvokedWithResult: (popped, _) {
        if (!popped) return;
        ref
          ..invalidate(printingOrderProvider)
          ..invalidate(sewingOrderProvider);
      },
      child: AppPage(
        header: DoneHeader(
          label: OutsourcingStrings.registered,
          total: summary.total,
          unit: summary.unit,
          name: summary.productName,
          soft: summary.colorName,
          number: summary.taskNumber,
        ),
        bottom: BottomBar(
          child: PrimaryButton(
            label: OutsourcingStrings.finish,
            onPressed: () => Navigator.pop(context),
          ),
        ),
        children: [
          SectionBlock(
            gutter: true,
            children: [
              if (summary.kind == RecordKind.receipt)
                KvRow.value(
                  label: OutsourcingStrings.into,
                  value: [KvText(summary.to)],
                )
              else ...[
                KvRow.value(
                  label: OutsourcingStrings.from,
                  value: [KvText(summary.from)],
                ),
                KvRow.value(
                  label: OutsourcingStrings.to,
                  value: [
                    KvText(summary.to),
                    if (summary.orderNumber.isNotEmpty)
                      KvNumber(summary.orderNumber),
                  ],
                ),
              ],
              KvRow.value(
                label: summary.dateLabel,
                value: [KvNumber(OutsourcingStrings.day(summary.date))],
              ),
            ],
          ),
          SectionBlock(
            gutter: true,
            children: [
              DetailTable(
                rows: [
                  for (final line in summary.lines)
                    TableLine(
                      line.name,
                      sub: line.color,
                      values: [line.quantity],
                    ),
                ],
              ),
            ],
          ),
        ],
      ),
    );
  }
}
