import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../design/components/components.dart';
import 'field_form_controller.dart';
import 'field_form_page.dart';
import 'last_warehouse.dart';
import 'outsourcing_api.dart';
import 'pending_record.dart';
import 'record_form_page.dart';
import 'strings.dart';

/// 问“比还差的多”时最多写几个部位。
const _mostNamed = 3;

/// 车缝厂做好的部位送回来、入库时登记。
class ReceiptPage extends FieldFormPage {
  ReceiptPage(super.order, {super.key, super.only});

  @override
  RecordFormState<ReceiptPage, ReceiptForm> createState() =>
      _ReceiptPageState();
}

class _ReceiptPageState extends FieldFormState<ReceiptPage, ReceiptForm> {
  @override
  ReceiptForm createForm(ApiClient api) => ReceiptForm(
    api,
    widget.order,
    only: widget.only,
    last: LastWarehouse(() => signedInPerson(ref)),
  );

  @override
  String get title => OutsourcingStrings.registerReceipt;

  @override
  String get dateLabel => OutsourcingStrings.receiptDate;

  /// 系统允许多收，先让人看清多了多少。
  @override
  Future<bool> confirmed() async {
    final over = form.over;
    if (over.isEmpty) return true;
    final answer = await showAppDialog(
      context,
      title: OutsourcingStrings.moreThanMissing,
      strong: [
        for (final (:product, :line, :extra) in over.take(_mostNamed))
          OutsourcingStrings.extra(
            '${form.headOf(product)} ${line.name}'.trim(),
            extra,
            line.unit,
          ),
        if (over.length > _mostNamed) OutsourcingStrings.partCount(over.length),
      ].join('\n'),
      reject: OutsourcingStrings.goBackAndEdit,
      accept: OutsourcingStrings.registerAnyway,
    );
    return answer == DialogAnswer.accept;
  }

  Future<void> _pickWarehouse() async {
    hideKeyboard();
    final warehouse = await showPickSheet<Warehouse>(
      context,
      title: OutsourcingStrings.into,
      rows: (choose) => [
        for (final one in form.warehouses)
          PickRow(
            title: one.name,
            selected: one.id == form.warehouse?.id,
            onTap: () => choose(one),
          ),
      ],
    );
    if (mounted && warehouse != null) form.chooseWarehouse(warehouse);
  }

  Future<void> _pickZone() async {
    hideKeyboard();
    final zone = await showPickSheet<Zone>(
      context,
      title: OutsourcingStrings.zone,
      rows: (choose) => [
        for (final one in form.warehouse!.zones)
          PickRow(
            title: one.name,
            selected: one.id == form.zone?.id,
            onTap: () => choose(one),
          ),
      ],
    );
    if (mounted && zone != null) form.chooseZone(zone);
  }

  @override
  List<Widget> sections() {
    final warehouse = form.warehouse;
    // 选着的就是唯一的那个，没什么可选的。
    final choosable = form.warehouses.any((one) => one.id != warehouse?.id);
    return [
      head([
        KvRow.value(
          label: OutsourcingStrings.into,
          value: [if (warehouse != null) KvText(warehouse.name)],
          arrow: choosable,
          onTap: choosable ? unlocked(_pickWarehouse) : null,
        ),
        if (warehouse != null && warehouse.zones.length > 1)
          KvRow.value(
            label: OutsourcingStrings.zone,
            value: [if (form.zone case final zone?) KvText(zone.name)],
            arrow: true,
            onTap: unlocked(_pickZone),
          ),
      ]),
      quantities(
        title: OutsourcingStrings.receivedThisTime,
        note: (_) => OutsourcingStrings.missing,
      ),
    ];
  }
}
