import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../design/components/components.dart';
import 'field_form_controller.dart';
import 'field_form_page.dart';
import 'record_form_page.dart';
import 'strings.dart';

/// 裁床把裁片直接发给车缝厂时登记。
class CutDispatchPage extends FieldFormPage {
  CutDispatchPage(super.order, {super.key, super.only});

  @override
  RecordFormState<CutDispatchPage, CutDispatchForm> createState() =>
      _CutDispatchPageState();
}

class _CutDispatchPageState
    extends FieldFormState<CutDispatchPage, CutDispatchForm> {
  @override
  CutDispatchForm createForm(ApiClient api) =>
      CutDispatchForm(api, widget.order, only: widget.only);

  @override
  String get title => OutsourcingStrings.registerDispatch;

  @override
  String get dateLabel => OutsourcingStrings.dispatchDate;

  @override
  List<Widget> sections() => [
    head([
      const KvRow.value(
        label: OutsourcingStrings.from,
        value: [KvText(OutsourcingStrings.cuttingRoom)],
      ),
      KvRow.value(
        label: OutsourcingStrings.to,
        value: [KvText(form.factories)],
      ),
    ]),
    quantities(
      title: OutsourcingStrings.sentThisTime,
      note: (line) => line.parentName.isEmpty
          ? OutsourcingStrings.sendable
          : '${line.parentName}　${OutsourcingStrings.sendable}',
    ),
  ];
}
