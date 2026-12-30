import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import '../todo/todo_controller.dart';
import 'strings.dart';
import 'wage_card_controller.dart';
import 'wage_models.dart';

/// 退回原因最少、最多几个字。
const _leastReason = 2, _mostReason = 200;

/// 一份工价：轮到他批的能批准、退回，别人只看。
class WageCardPage extends ConsumerStatefulWidget {
  const WageCardPage(this.id, {super.key});

  final String id;

  @override
  ConsumerState<WageCardPage> createState() => _WageCardPageState();
}

class _WageCardPageState extends ConsumerState<WageCardPage> {
  late final _wage = WageCardController(
    ref.read(apiClientProvider),
    widget.id,
    onDecided: _reloadTodo,
  );
  final _reason = TextEditingController();

  @override
  void initState() {
    super.initState();
    unawaited(_wage.load());
  }

  @override
  void dispose() {
    _wage.dispose();
    _reason.dispose();
    super.dispose();
  }

  /// 待办页和入口上的数字马上少一个。
  void _reloadTodo() {
    if (mounted) unawaited(ref.read(todoProvider.notifier).reload());
  }

  Future<void> _approve() async {
    final refused = await _wage.approve();
    if (refused != null) await _explain(refused);
  }

  /// 弹服务器说的那句话，关掉以后重取：多半是别人先办了。
  Future<void> _explain(ApiError refused) async {
    if (!mounted) return;
    await showAppDialog(
      context,
      title: wordsOf(refused) ?? CommonStrings.notConnected,
      accept: CommonStrings.ok,
    );
    if (mounted) await _wage.load();
  }

  static bool _enough(String reason) =>
      reason.replaceAll(RegExp(r'\s'), '').length >= _leastReason;

  Future<void> _giveBack() => showTextSheet(
    context,
    title: WageStrings.reason,
    action: WageStrings.giveBack,
    controller: _reason,
    maxLength: _mostReason,
    canSubmit: _enough,
    onSubmit: (reason) async {
      final refused = await _wage.giveBack(reason.trim());
      if (refused != null) await _explain(refused);
      // 已经不轮到他了，这张纸就收起来。
      if (_wage.said != null) return null;
      return _wage.failed || _wage.unanswered ? CommonStrings.notConnected : '';
    },
  );

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(listenable: _wage, builder: (_, _) => _page());
  }

  Widget _page() {
    final card = _wage.card;
    return AppPage(
      header: NavBar(
        title: WageStrings.wage,
        onBack: () => Navigator.pop(context),
      ),
      onRefresh: _wage.load,
      bottom: card == null ? null : _bottom(),
      children: [
        if (card != null) SectionList(children: _sections(card)),
        if (_wage.failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _wage.load,
          ),
      ],
    );
  }

  Widget _bottom() {
    final said = _wage.said;
    if (said != null) return BottomBar(child: SaidText(said));
    return BottomBar(
      note: _wage.unanswered ? CommonStrings.notConnected : null,
      child: ButtonRow(
        children: [
          PrimaryButton(
            label: WageStrings.giveBack,
            light: true,
            onPressed: _wage.busy ? null : _giveBack,
          ),
          PrimaryButton(
            label: WageStrings.approve,
            onPressed: _wage.busy ? null : _approve,
          ),
        ],
      ),
    );
  }

  List<Widget> _sections(WageCard card) => [
    SectionBlock(
      lead: TitleBlock(
        name: card.productName,
        soft: card.workshopName,
        number: card.taskNumber,
        notes: [
          WageStrings.submitted(card.submittedBy, monthDay(card.submittedOn)),
          if (card.remark.isNotEmpty) card.remark,
        ],
      ),
      children: [
        for (final line in card.lines)
          PriceRow(
            title: line.name,
            sub: [
              if (line.note.isNotEmpty) line.note,
              if (line.times > 1) WageStrings.times(line.unitPrice, line.times),
              if (line.previousPrice case final before?)
                WageStrings.before(before),
            ].join('　'),
            // “以前”在最后，省略了就看不出改过价。
            wrap: true,
            price: line.price,
            unit: WageStrings.yuan,
          ),
      ],
    ),
    SectionBlock(
      children: [
        _sum(WageStrings.perPiece, card.perPiece),
        if (card.wholeOrder case final whole?)
          _sum(WageStrings.wholeOrder, whole),
      ],
    ),
    if (card.events.isNotEmpty)
      SectionBlock(
        title: WageStrings.records,
        children: [
          for (final event in card.events)
            ListRow(
              title: WageStrings.record(event.actor, event.action),
              sub: event.comment,
              wrap: true,
              side: monthDay(event.on),
            ),
        ],
      ),
  ];

  Widget _sum(String label, String money) => KvRow.value(
    label: label,
    value: [KvNumber(money), const KvText(WageStrings.yuan)],
  );
}
