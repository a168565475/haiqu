import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'pickup_controller.dart';
import 'pickup_done_page.dart';
import 'strings.dart';

/// 拉货日期最多往前选几天。
const _daysBack = 30;

/// 在丝印厂把裁片拉走、送去车缝厂时登记。
class PickupPage extends ConsumerStatefulWidget {
  const PickupPage({super.key, required this.printingOrderId});

  final String printingOrderId;

  @override
  ConsumerState<PickupPage> createState() => _PickupPageState();
}

class _PickupPageState extends ConsumerState<PickupPage> {
  late final _form = PickupForm(
    ref.read(apiClientProvider),
    widget.printingOrderId,
  );
  final _remark = TextEditingController();

  @override
  void initState() {
    super.initState();
    unawaited(_start());
  }

  @override
  void dispose() {
    _form.dispose();
    _remark.dispose();
    super.dispose();
  }

  /// 取去向；没有直接选上的，先让人选送到哪。
  Future<void> _start() async {
    await _form.load();
    if (!mounted || _form.failed || _form.target != null) return;
    await _pickTarget();
  }

  /// 收起键盘，弹出来的关掉以后也不再弹回来。
  void _hideKeyboard() => FocusScope.of(context).unfocus();

  Future<void> _pickTarget() async {
    _hideKeyboard();
    final target = await showPickSheet<PickupTarget>(
      context,
      title: OutsourcingStrings.to,
      rows: (choose) => [
        for (final target in _form.targets)
          PickRow(
            title: target.productName,
            soft: target.colorName,
            sub: target.available
                ? target.factoryNames.join(OutsourcingStrings.separator)
                : target.reason,
            number: target.available ? target.orderNumber : '',
            value: target.available ? target.total : null,
            valueLabel: OutsourcingStrings.pickable,
            selected: target == _form.target,
            onTap: target.available ? () => choose(target) : null,
          ),
      ],
    );
    if (!mounted) return;
    if (target != null) {
      _form.choose(target);
    } else if (_form.target == null) {
      Navigator.pop(context);
    }
  }

  Future<void> _pickPrinter() async {
    _hideKeyboard();
    final id = await showPickSheet<String>(
      context,
      title: OutsourcingStrings.from,
      rows: (choose) => [
        for (final printer in _form.printers)
          PickRow(
            title: printer.name,
            value: printer.pickable,
            valueLabel: OutsourcingStrings.pickable,
            selected: printer.id == _form.printer?.id,
            onTap: () => choose(printer.id),
          ),
      ],
    );
    if (mounted && id != null) _form.choosePrinter(id);
  }

  Future<void> _pickDate() async {
    _hideKeyboard();
    final today = _form.today;
    final date = await showDatePicker(
      context: context,
      initialDate: _form.date,
      firstDate: DateTime(today.year, today.month, today.day - _daysBack),
      lastDate: today,
      currentDate: today,
    );
    if (mounted && date != null) _form.date = date;
  }

  Future<void> _submit() async {
    _hideKeyboard();
    final summary = await _form.submit(_remark.text);
    if (!mounted) return;
    context.replacePage(
      PickupDonePage(summary: summary, printingOrderId: widget.printingOrderId),
    );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(listenable: _form, builder: (_, _) => _page());
  }

  Widget _page() {
    final target = _form.target;
    return AppPage(
      header: NavBar(
        title: OutsourcingStrings.pickup,
        onBack: () => Navigator.pop(context),
      ),
      bottom: target == null
          ? null
          : BottomBar(
              sumLabel: OutsourcingStrings.total,
              sum: _form.total,
              child: PrimaryButton(
                label: OutsourcingStrings.pickup,
                onPressed: _form.canSubmit ? _submit : null,
              ),
            ),
      children: [
        if (target != null)
          SectionList(children: _sections(target))
        else if (_form.failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _start,
          ),
      ],
    );
  }

  List<Widget> _sections(PickupTarget target) => [
    SectionBlock(
      lead: TitleBlock(
        name: target.productName,
        soft: target.colorName,
        number: target.taskNumber,
      ),
      children: [
        KvRow.value(
          label: OutsourcingStrings.from,
          value: [KvText(_form.printer?.name ?? '')],
          onTap: _form.printers.length > 1 ? _pickPrinter : null,
        ),
        KvRow.value(
          label: OutsourcingStrings.to,
          value: [
            KvText(target.factoryNames.join(OutsourcingStrings.separator)),
            KvNumber(target.orderNumber),
          ],
          onTap: _form.canChangeTarget ? _pickTarget : null,
        ),
      ],
    ),
    SectionBlock(
      title: OutsourcingStrings.thisTime,
      action: LinkText(OutsourcingStrings.fillAll, onTap: _form.fillAll),
      children: [
        for (final line in _form.lines)
          QtyRow(
            key: ValueKey(line.printLineId),
            label: target.nameOf(line),
            note: OutsourcingStrings.pickable,
            limit: line.pickable,
            unit: line.unit,
            value: _form.quantityOf(line),
            onChanged: (quantity) => _form.setQuantity(line, quantity),
          ),
      ],
    ),
    SectionBlock(
      children: [
        KvRow.value(
          label: OutsourcingStrings.pickupDate,
          value: [
            KvNumber(OutsourcingStrings.day(_form.date)),
            if (_form.date == _form.today)
              const KvText(OutsourcingStrings.today),
          ],
          onTap: _pickDate,
        ),
        InputRow(
          label: OutsourcingStrings.remark,
          controller: _remark,
          hint: OutsourcingStrings.remarkHint,
        ),
      ],
    ),
  ];
}
