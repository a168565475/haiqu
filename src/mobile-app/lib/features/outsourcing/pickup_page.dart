import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'pending_pickup.dart';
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

  /// 发出去没收到结果的那一笔，再按还是发它。
  PendingPickup? _unanswered;

  /// 正在问上一笔、取去向，这时再按“再试一次”不算。
  bool _starting = false;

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

  /// 先弄清上一笔，不然返回再进来就能登记第二遍；再取去向。
  Future<void> _start() async {
    if (_starting) return;
    _starting = true;
    try {
      await _begin();
    } finally {
      _starting = false;
    }
  }

  Future<void> _begin() async {
    final last = await resolvePendingPickup(
      context,
      ref,
      show: (page) => context.replacePage(page),
    );
    if (!mounted) return;
    switch (last) {
      case PendingOutcome.clear:
        await _load();
      case PendingOutcome.unknown:
        _form.fail();
      case PendingOutcome.registered:
        return;
    }
  }

  /// 取去向；没有直接选上的，先让人选送到哪。
  Future<void> _load() async {
    await _form.load();
    if (!mounted || _form.failed || _form.target != null) return;
    await _pickTarget();
  }

  /// 收起键盘，弹出来的关掉以后也不再弹回来。
  void _hideKeyboard() => FocusManager.instance.primaryFocus?.unfocus();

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
    final person = signedInPerson(ref);
    if (person == null) return;
    _hideKeyboard();
    final again = _unanswered != null;
    final pending = _unanswered ??= PendingPickup(
      person: person,
      printingOrderId: widget.printingOrderId,
      draft: _form.draft(_remark.text),
      summary: _form.summary(),
    );
    final store = ref.read(pendingPickupStoreProvider);
    _form.sendingStarted();
    final answer = await ref
        .read(pickupSenderProvider)
        .send(pending, again: again);
    // 人已经走开了：存着的留着，回到丝印单会告诉他。
    if (!mounted) return;
    if (answer is PickupUnknown) {
      _form.sendingEnded(answered: false);
      return;
    }
    await store.clear(pending.draft.requestId);
    if (!mounted) return;
    if (answer is PickupRefused) {
      _unanswered = null;
      _form.sendingEnded(answered: true);
      await _refused(answer.error);
      return;
    }
    context.replacePage(
      PickupDonePage(
        summary: pending.summary,
        printingOrderId: pending.printingOrderId,
      ),
    );
  }

  /// 不让登记：说为什么，再看看现在还能拉多少，填的数留着。
  Future<void> _refused(ApiError error) async {
    await showNotRegistered(context, error);
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(listenable: _form, builder: (_, _) => _page());
  }

  Widget _page() {
    // 没取到的时候，原来的可拉数不能当真，填的数先收着。
    final target = _form.failed ? null : _form.target;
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
              note: _form.unanswered ? OutsourcingStrings.noAnswer : null,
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

  /// 锁住时点不动，样子照旧。
  VoidCallback? _unlocked(VoidCallback action) => _form.locked ? null : action;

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
          arrow: _form.printers.length > 1,
          onTap: _form.printers.length > 1 ? _unlocked(_pickPrinter) : null,
        ),
        KvRow.value(
          label: OutsourcingStrings.to,
          value: [
            KvText(target.factoryNames.join(OutsourcingStrings.separator)),
            KvNumber(target.orderNumber),
          ],
          arrow: _form.canChangeTarget,
          onTap: _form.canChangeTarget ? _unlocked(_pickTarget) : null,
        ),
      ],
    ),
    SectionBlock(
      title: OutsourcingStrings.thisTime,
      action: LinkText(
        OutsourcingStrings.fillAll,
        onTap: _unlocked(_form.fillAll),
      ),
      children: [
        for (final line in _form.lines)
          QtyRow(
            key: ValueKey(line.printLineId),
            label: target.nameOf(line),
            note: OutsourcingStrings.pickable,
            limit: line.pickable,
            unit: line.unit,
            value: _form.quantityOf(line),
            locked: _form.locked,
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
          arrow: true,
          onTap: _unlocked(_pickDate),
        ),
        InputRow(
          label: OutsourcingStrings.remark,
          controller: _remark,
          hint: OutsourcingStrings.remarkHint,
          locked: _form.locked,
        ),
      ],
    ),
  ];
}
