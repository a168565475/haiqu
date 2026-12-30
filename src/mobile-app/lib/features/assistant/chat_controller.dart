import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../core/api_error.dart';
import '../../core/strings.dart';
import 'assistant_api.dart';
import 'models.dart';
import 'turn_poller.dart';

/// 问出去没收到回话的，这么久以内开始的那段才可能是它。
const _justNow = Duration(minutes: 10);

/// 聊天页：说到哪一段、正在答哪一问。
class ChatController extends ChangeNotifier {
  ChatController(this._api, {required this._now});

  final AssistantApi _api;
  final DateTime Function() _now;

  AssistantStatus? _status;
  bool _failed = false;
  String? _conversationId;
  List<Turn> _turns = const [];
  ({String question, String? refused})? _outgoing;
  bool _pressing = false;
  ({String turnId, String words})? _pressRefused;
  TurnPoller? _poller;
  String? _lost;
  final _pressed = <(String, String)>{};
  final _ledTo = <String, List<TurnAction>>{};
  bool _disposed = false;

  /// 换过几次对话。换走以后，前一段的回话都不算。
  int _round = 0;

  /// 能不能用，还没问到是空的。
  AssistantStatus? get status => _status;

  /// 没取到。
  bool get failed => _failed;
  List<Turn> get turns => _turns;

  /// 刚发出去、服务器还没收下的一句；[refused] 是没收下时说的话。
  ({String question, String? refused})? get outgoing => _outgoing;

  /// 这一问连着几次没取到，不再取了。
  bool isLost(Turn turn) => turn.id == _lost;

  /// 正在答，或者正在发：不能再发下一问。
  bool get busy =>
      _pressing ||
      (_outgoing != null && _outgoing!.refused == null) ||
      _answering != null;

  Turn? get _answering {
    final last = _turns.lastOrNull;
    return last != null && last.active && !isLost(last) ? last : null;
  }

  /// 点了下一步以后要去、手机上又没有的那几页。
  List<TurnAction> ledTo(Turn turn) => _ledTo[turn.id] ?? const [];

  /// 只在最后一问的回答下面，点过的不再给。
  List<Followup> followupsOf(Turn turn) =>
      turn.active || turn.id != _turns.last.id || _outgoing != null
      ? const []
      : [
          for (final one in turn.followups)
            if (!one.used && !_pressed.contains((turn.id, one.key))) one,
        ];

  /// 点下一步没成时服务器说的话。
  String? pressRefusedOf(Turn turn) =>
      _pressRefused?.turnId == turn.id ? _pressRefused!.words : null;

  @override
  void dispose() {
    _disposed = true;
    _poller?.stop();
    super.dispose();
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  /// 能用的话，接着今天最近的那一段。
  Future<void> start() async {
    final round = _switchTo(null);
    try {
      final status = await _api.status();
      Conversation? latest;
      if (status.usable) latest = (await _api.conversations()).firstOrNull;
      if (round != _round) return;
      _status = status;
      if (latest != null && _isToday(latest.lastTurnAt)) {
        await open(latest.id);
        return;
      }
    } on StaleError {
      return;
    } catch (_) {
      if (round != _round) return;
      _failed = true;
    }
    _changed();
  }

  bool _isToday(DateTime at) {
    final now = _now();
    return DateTime(at.year, at.month, at.day) ==
        DateTime(now.year, now.month, now.day);
  }

  /// 没取到以后再试一次：原来要看哪一段还看哪一段。
  Future<void> retry() =>
      _conversationId == null ? start() : open(_conversationId!);

  void startNew() {
    _switchTo(null);
    _changed();
  }

  Future<void> open(String conversationId) async {
    final round = _switchTo(conversationId);
    _changed();
    try {
      final turns = await _api.conversation(conversationId);
      if (round != _round) return;
      _turns = turns;
      _watch();
    } on StaleError {
      return;
    } catch (_) {
      if (round != _round) return;
      _failed = true;
    }
    _changed();
  }

  int _switchTo(String? conversationId) {
    _poller?.stop();
    _poller = null;
    _conversationId = conversationId;
    _turns = const [];
    _outgoing = null;
    _pressRefused = null;
    _pressing = false;
    _lost = null;
    _failed = false;
    return ++_round;
  }

  /// App 退到后台。
  void pause() => _poller?.pause();

  /// 回来了：接着取；刚才没取到的、还不能用的，重新来。
  void resume() {
    _poller?.resume();
    final id = _conversationId;
    if (_status?.usable != true) {
      unawaited(start());
    } else if (_lost != null && id != null) {
      unawaited(open(id));
    }
  }

  /// 问一句。回来的是服务器收下了没有。
  Future<bool> send(String question) async {
    if (busy) return true;
    final round = _round;
    _outgoing = (question: question, refused: null);
    _changed();
    Turn? turn;
    String? refused;
    try {
      turn = await _api.ask(question, conversationId: _conversationId);
    } on StaleError {
      return false;
    } on ApiError catch (error) {
      if (canRetry(error)) turn = await _landed(question);
      refused = wordsOf(error) ?? CommonStrings.notConnected;
    }
    if (round != _round) return true;
    if (turn == null) {
      _outgoing = (question: question, refused: refused);
      _changed();
      return false;
    }
    _add(turn);
    return true;
  }

  void _add(Turn turn) {
    _outgoing = null;
    _pressRefused = null;
    _conversationId = turn.conversationId;
    _turns = [..._turns, turn];
    _watch();
    _changed();
  }

  /// 问出去没收到回话：到服务器上看看收下了没有，收下了就接着，免得再问一遍。
  Future<Turn?> _landed(String question) async {
    try {
      var id = _conversationId;
      if (id == null) {
        final latest = (await _api.conversations()).firstOrNull;
        if (latest == null) return null;
        if (_now().difference(latest.lastTurnAt).abs() > _justNow) return null;
        id = latest.id;
      }
      final turns = await _api.conversation(id);
      if (_conversationId == null && turns.length != 1) return null;
      final last = turns.lastOrNull;
      final known = _turns.any((turn) => turn.id == last?.id);
      return last?.question == question && !known ? last : null;
    } on ApiError {
      return null;
    }
  }

  /// 最后一问还没答完就盯着它。
  void _watch() {
    _poller?.stop();
    _poller = null;
    final turn = _turns.lastOrNull;
    if (_disposed || turn == null || !turn.active) return;
    _poller = TurnPoller(
      _api,
      turn.id,
      onTurn: _replace,
      onLost: () {
        _lost = turn.id;
        _changed();
      },
    )..start();
  }

  void _replace(Turn turn) {
    _turns = [
      for (final old in _turns)
        if (old.id == turn.id) turn else old,
    ];
    _changed();
  }

  /// 停下来，已经出来的字留着。没停成的话它还在答，接着取。
  Future<void> stop() async {
    final turn = _answering;
    if (turn == null) return;
    final round = _round;
    try {
      final stopped = await _api.stop(turn.id);
      if (round != _round) return;
      if (!stopped.active) _poller?.stop();
      _replace(stopped);
    } on ApiError {
      return;
    }
  }

  /// 点了下一步。回来的是要去的一页；替他问的已经接着答了，是空的。
  Future<TurnAction?> press(Turn turn, Followup followup) async {
    if (busy) return null;
    final round = _round;
    _pressing = true;
    _pressRefused = null;
    _changed();
    try {
      final went = await _api.pressFollowup(turn.id, followup.key);
      if (round != _round) return null;
      _pressing = false;
      _pressed.add((turn.id, followup.key));
      if (went.turn case final asked?) _add(asked);
      _changed();
      return went.action;
    } on StaleError {
      return null;
    } on ApiError catch (error) {
      if (round != _round) return null;
      _pressing = false;
      _pressRefused = (
        turnId: turn.id,
        words: wordsOf(error) ?? CommonStrings.notConnected,
      );
      _changed();
      return null;
    }
  }

  /// 要去的那一页手机上没有，在回答下面留一个按钮。
  void leaveButton(Turn turn, TurnAction action) {
    _ledTo[turn.id] = [...ledTo(turn), action];
    _changed();
  }
}
