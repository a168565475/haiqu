import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../app/web_paths.dart';
import '../../core/clock.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import '../../design/icons.dart';
import 'assistant_api.dart';
import 'chat_controller.dart';
import 'history_page.dart';
import 'models.dart';
import 'strings.dart';

/// 一问最多几个字，和服务器一样。
const _mostQuestion = 2000;

/// 离底下不到这么多，就算是在看最新的。
const _nearBottom = 60.0;

/// “助手”标签：和电脑上是同一个助手、同一份对话。
class ChatPage extends ConsumerStatefulWidget {
  const ChatPage({super.key});

  @override
  ConsumerState<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends ConsumerState<ChatPage>
    with WidgetsBindingObserver {
  late final _chat = ChatController(
    ref.read(assistantApiProvider),
    now: ref.read(clockProvider),
  )..addListener(_changed);
  final _input = TextEditingController();
  final _scroll = ScrollController();

  /// 在看最新的：有新的字就跟着往下。往上翻着看时不动它。
  bool _follows = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _scroll.addListener(
      () => _follows = _scroll.position.extentAfter < _nearBottom,
    );
    unawaited(_chat.start());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _chat.dispose();
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.paused:
        _chat.pause();
      case AppLifecycleState.resumed:
        _chat.resume();
      case _:
    }
  }

  /// 键盘出来、收回去，高度变了。
  @override
  void didChangeMetrics() => _keepUp();

  void _changed() {
    setState(() {});
    _keepUp();
  }

  void _keepUp() {
    if (!_follows) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      final end = _scroll.position.maxScrollExtent;
      if (_scroll.offset < end) _scroll.jumpTo(end);
    });
  }

  Future<void> _send() async {
    final question = _input.text.trim();
    if (question.isEmpty || _chat.busy || _chat.opening) return;
    _input.clear();
    _follows = true;
    final accepted = await _chat.send(question);
    // 没收下的放回框里；这会儿又打了别的，就留着新打的。
    if (mounted && !accepted && _input.text.isEmpty) _input.text = question;
  }

  Future<void> _openHistory() async {
    FocusManager.instance.primaryFocus?.unfocus();
    final id = await context.openPage<String>(const HistoryPage());
    if (!mounted || id == null) return;
    _follows = true;
    await _chat.open(id);
  }

  void _startNew() {
    _follows = true;
    _chat.startNew();
  }

  Future<void> _press(Turn turn, Followup followup) async {
    _follows = true;
    final action = await _chat.press(turn, followup);
    if (!mounted || action == null) return;
    final target = action.guided ? null : _targetOf(action.path);
    if (target != null) {
      await context.openTarget(target);
    } else {
      _chat.leaveButton(turn, action);
    }
  }

  /// 电脑端的这个地址，这个人在手机上能去哪一页；没有是空的。
  Map<String, dynamic>? _targetOf(String path) =>
      ref.read(webPathsProvider).resolve(path);

  @override
  Widget build(BuildContext context) {
    ref.watch(webPathsProvider);
    final status = _chat.status;
    final usable = status?.usable ?? false;
    return AppPage(
      header: DarkHeader(
        title: AssistantStrings.title,
        actions: [
          if (usable) ...[
            (AppIcons.history, _openHistory),
            (AppIcons.plus, _startNew),
          ],
        ],
      ),
      controller: _scroll,
      bottom: usable && !_chat.failed
          ? ChatInput(
              controller: _input,
              hint: AssistantStrings.hint,
              maxLength: _mostQuestion,
              onSend: _chat.opening ? null : _send,
              onStop: _chat.busy ? _chat.stop : null,
            )
          : null,
      children: [
        if (_chat.failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: _chat.retry,
          )
        else if (status != null && !usable)
          EmptyState(status.reason)
        else
          ChatList(children: _said()),
      ],
    );
  }

  List<Widget> _said() => [
    for (final turn in _chat.turns) ...[
      ChatBubble(turn.question),
      ..._answer(turn),
    ],
    if (_chat.outgoing case (:final question, :final refused)) ...[
      ChatBubble(question),
      AnswerNote(refused ?? AssistantStrings.looking),
    ],
  ];

  List<Widget> _answer(Turn turn) {
    final followups = _chat.followupsOf(turn);
    final lost = _chat.isLost(turn);
    final actions = [...turn.actions, ..._chat.ledTo(turn)];
    final pressRefused = _chat.pressRefusedOf(turn);
    return [
      if (turn.answer.isNotEmpty)
        RichAnswer(
          turn.answer,
          links: [
            for (final MapEntry(key: number, value: path) in turn.links.entries)
              if (_targetOf(path) != null) number,
          ],
          onLink: (number) =>
              context.openTarget(_targetOf(turn.links[number]!)!),
        ),
      if (lost)
        const AnswerNote(AssistantStrings.lost)
      else if (turn.active) ...[
        if (turn.answer.isEmpty) const AnswerNote(AssistantStrings.looking),
      ] else if (turn.error.isNotEmpty)
        AnswerNote(turn.error)
      else if (turn.answer.isEmpty && turn.statusLabel.isNotEmpty)
        AnswerNote(turn.statusLabel),
      for (final action in actions)
        _go(action.title, action.path, guided: action.guided),
      for (final todo in turn.todos)
        _go(
          AssistantStrings.todo(todo.label, todo.count),
          todo.path,
          guided: todo.guided,
        ),
      if (turn.needsComputer) const AnswerNote(AssistantStrings.stepOnComputer),
      for (final warning in turn.warnings) AnswerNote.small(warning),
      if (followups.isNotEmpty)
        SuggestionChips(
          [for (final one in followups) one.title],
          onTap: _chat.busy ? null : (index) => _press(turn, followups[index]),
        ),
      if (pressRefused != null) AnswerNote(pressRefused),
    ];
  }

  /// [guided] 的是要在电脑上一步步办的事，手机上开得了那一页也办不了。
  Widget _go(String label, String path, {required bool guided}) {
    final target = guided ? null : _targetOf(path);
    return GoButton(
      label,
      onTap: target == null ? null : () => context.openTarget(target),
      aside: target == null && path.isNotEmpty
          ? AssistantStrings.onComputer
          : '',
    );
  }
}

final assistantApiProvider = Provider<AssistantApi>(
  (ref) => AssistantApi(ref.watch(apiClientProvider)),
);
