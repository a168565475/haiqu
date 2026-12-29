import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';
import 'order_detail.dart';
import 'pickup_controller.dart';
import 'strings.dart';

/// 登记成功。这一笔会挂应付，手机上又不能改，所以整页让人看清登记了什么。
/// 下面压着的总是丝印单：点“完成”、按返回都回到那里，丝印单重取。
class PickupDonePage extends ConsumerWidget {
  const PickupDonePage({
    super.key,
    required this.summary,
    required this.printingOrderId,
  });

  final PickupSummary summary;
  final String printingOrderId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return PopScope(
      onPopInvokedWithResult: (popped, _) {
        if (popped) ref.invalidate(printingOrderProvider(printingOrderId));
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
              KvRow.value(
                label: OutsourcingStrings.from,
                value: [KvText(summary.fromFactory)],
              ),
              KvRow.value(
                label: OutsourcingStrings.to,
                value: [
                  KvText(summary.toFactories),
                  KvNumber(summary.orderNumber),
                ],
              ),
              KvRow.value(
                label: OutsourcingStrings.pickupDate,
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
                    TableLine(line.name, values: [line.quantity]),
                ],
              ),
            ],
          ),
        ],
      ),
    );
  }
}
