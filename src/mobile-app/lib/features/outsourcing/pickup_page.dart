import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'pickup_controller.dart';
import 'record_form_page.dart';
import 'strings.dart';

/// 在丝印厂把裁片拉走、送去车缝厂时登记。
class PickupPage extends RecordFormPage {
  const PickupPage({super.key, required String printingOrderId})
    : super(orderId: printingOrderId);

  @override
  RecordFormState<PickupPage, PickupForm> createState() => _PickupPageState();
}

class _PickupPageState extends RecordFormState<PickupPage, PickupForm> {
  @override
  PickupForm createForm(ApiClient api) => PickupForm(api, widget.orderId);

  @override
  String get title => OutsourcingStrings.pickup;

  @override
  String get dateLabel => OutsourcingStrings.pickupDate;

  /// 没有直接选上的，先让人选送到哪。
  @override
  Future<void> loaded() async {
    if (form.target == null) await _pickTarget();
  }

  Future<void> _pickTarget() async {
    hideKeyboard();
    final target = await showPickSheet<PickupTarget>(
      context,
      title: OutsourcingStrings.to,
      rows: (choose) => [
        for (final target in form.targets)
          PickRow(
            title: target.productName,
            soft: target.colorName,
            sub: target.available
                ? target.factoryNames.join(OutsourcingStrings.separator)
                : target.reason,
            number: target.available ? target.orderNumber : '',
            value: target.available ? target.total : null,
            valueLabel: OutsourcingStrings.pickable,
            selected: target == form.target,
            onTap: target.available ? () => choose(target) : null,
          ),
      ],
    );
    if (!mounted) return;
    if (target != null) {
      form.choose(target);
    } else if (form.target == null) {
      Navigator.pop(context);
    }
  }

  Future<void> _pickPrinter() async {
    hideKeyboard();
    final id = await showPickSheet<String>(
      context,
      title: OutsourcingStrings.from,
      rows: (choose) => [
        for (final printer in form.printers)
          PickRow(
            title: printer.name,
            value: printer.pickable,
            valueLabel: OutsourcingStrings.pickable,
            selected: printer.id == form.printer?.id,
            onTap: () => choose(printer.id),
          ),
      ],
    );
    if (mounted && id != null) form.choosePrinter(id);
  }

  @override
  List<Widget> sections() {
    final target = form.target!;
    return [
      SectionBlock(
        lead: TitleBlock(
          name: target.productName,
          soft: target.colorName,
          number: target.taskNumber,
        ),
        children: [
          KvRow.value(
            label: OutsourcingStrings.from,
            value: [KvText(form.printer?.name ?? '')],
            arrow: form.printers.length > 1,
            onTap: form.printers.length > 1 ? unlocked(_pickPrinter) : null,
          ),
          KvRow.value(
            label: OutsourcingStrings.to,
            value: [
              KvText(target.factoryNames.join(OutsourcingStrings.separator)),
              KvNumber(target.orderNumber),
            ],
            arrow: form.canChangeTarget,
            onTap: form.canChangeTarget ? unlocked(_pickTarget) : null,
          ),
        ],
      ),
      SectionBlock(
        title: OutsourcingStrings.thisTime,
        action: LinkText(
          OutsourcingStrings.fillAll,
          onTap: unlocked(form.fillAll),
        ),
        children: [
          for (final line in form.lines)
            QtyRow(
              key: ValueKey(line.printLineId),
              label: target.nameOf(line),
              note: OutsourcingStrings.pickable,
              limit: line.pickable,
              unit: line.unit,
              value: form.quantityOf(line),
              locked: form.locked,
              onChanged: (quantity) => form.setQuantity(line, quantity),
            ),
        ],
      ),
    ];
  }
}
