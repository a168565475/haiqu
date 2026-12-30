import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/api_client.dart';
import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'pending_record.dart';
import 'record_done_page.dart';
import 'record_form.dart';
import 'strings.dart';

/// 日期最多往前选几天。
const _daysBack = 30;

/// 登记一笔的那一页，三种登记共用。
abstract class RecordFormPage extends ConsumerStatefulWidget {
  const RecordFormPage({super.key, required this.orderId});

  /// 从哪张单进来的。
  final String orderId;
}

abstract class RecordFormState<P extends RecordFormPage, F extends RecordForm>
    extends ConsumerState<P> {
  late final F form = createForm(ref.read(apiClientProvider));
  final _remark = TextEditingController();

  /// 发出去没收到结果的那一笔，再按还是发它。
  PendingRecord? _unanswered;

  /// 正在问上一笔、取数，这时再按“再试一次”不算。
  bool _starting = false;

  F createForm(ApiClient api);

  /// 顶上和按钮上写的，如“登记拉货”。
  String get title;

  String get dateLabel;

  /// 日期和备注上面的几段。
  List<Widget> sections();

  /// 每次取到以后调。
  Future<void> loaded() async {}

  /// 发之前要不要先问一句，不发了是 false。
  Future<bool> confirmed() async => true;

  @override
  void initState() {
    super.initState();
    unawaited(_start());
  }

  @override
  void dispose() {
    form.dispose();
    _remark.dispose();
    super.dispose();
  }

  /// 先弄清上一笔，不然返回再进来就能登记第二遍；再取数。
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
    final last = await resolvePending(
      context,
      ref,
      show: (page) => context.replacePage(page),
    );
    if (!mounted) return;
    switch (last) {
      case PendingOutcome.clear:
        await _load();
      case PendingOutcome.unknown:
        form.fail();
      case PendingOutcome.registered:
        return;
    }
  }

  Future<void> _load() async {
    await form.load();
    if (mounted && !form.failed) await loaded();
  }

  /// 收起键盘，弹出来的关掉以后也不再弹回来。
  void hideKeyboard() => FocusManager.instance.primaryFocus?.unfocus();

  Future<void> _pickDate() async {
    hideKeyboard();
    final today = form.today;
    final date = await showDatePicker(
      context: context,
      initialDate: form.date,
      firstDate: DateTime(today.year, today.month, today.day - _daysBack),
      lastDate: today,
      currentDate: today,
    );
    if (mounted && date != null) form.date = date;
  }

  Future<void> _submit() async {
    hideKeyboard();
    final again = _unanswered != null;
    if (!again && !await confirmed()) return;
    if (!mounted) return;
    final person = signedInPerson(ref);
    if (person == null) return;
    final pending = _unanswered ??= PendingRecord(
      person: person,
      orderId: widget.orderId,
      draft: form.draft(_remark.text),
      summary: form.summary(),
    );
    final store = ref.read(pendingRecordStoreProvider);
    form.sendingStarted();
    final answer = await ref
        .read(recordSenderProvider)
        .send(pending, again: again);
    // 人已经走开了：存着的留着，回到那张单会告诉他。
    if (!mounted) return;
    if (answer is RecordUnknown) {
      form.sendingEnded(answered: false);
      return;
    }
    await store.clear(pending);
    if (!mounted) return;
    if (answer is RecordRefused) {
      _unanswered = null;
      form.sendingEnded(answered: true);
      await _refused(answer.error);
      return;
    }
    context.replacePage(RecordDonePage(pending.summary));
  }

  /// 不让登记：说为什么，再重新取数，填的数留着。
  Future<void> _refused(ApiError error) async {
    await showNotRegistered(context, error);
    if (mounted) await _load();
  }

  /// 锁住时点不动，样子照旧。
  VoidCallback? unlocked(VoidCallback action) => form.locked ? null : action;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(listenable: form, builder: (_, _) => _page());
  }

  Widget _page() {
    // 没取到的时候，原来的数不能当真，填的先收着。
    final open = !form.failed && form.ready;
    return AppPage(
      header: NavBar(title: title, onBack: () => Navigator.pop(context)),
      bottom: open
          ? BottomBar(
              sumLabel: OutsourcingStrings.total,
              sum: form.total,
              note: form.unanswered ? OutsourcingStrings.noAnswer : null,
              child: PrimaryButton(
                label: title,
                onPressed: form.canSubmit ? _submit : null,
              ),
            )
          : null,
      children: [
        if (open)
          SectionList(children: [...sections(), _dateAndRemark()])
        else if (form.failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _start,
          ),
      ],
    );
  }

  Widget _dateAndRemark() => SectionBlock(
    children: [
      KvRow.value(
        label: dateLabel,
        value: [
          KvNumber(OutsourcingStrings.day(form.date)),
          if (form.date == form.today) const KvText(OutsourcingStrings.today),
        ],
        arrow: true,
        onTap: unlocked(_pickDate),
      ),
      InputRow(
        label: OutsourcingStrings.remark,
        controller: _remark,
        hint: OutsourcingStrings.remarkHint,
        locked: form.locked,
      ),
    ],
  );
}
