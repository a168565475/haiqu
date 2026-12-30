import 'dart:async';

import '../../core/api_error.dart';
import 'assistant_api.dart';
import 'models.dart';

const _often = Duration(milliseconds: 700);
const _seldom = Duration(milliseconds: 1500);

/// 头半分钟勤一点。
const _oftenFor = Duration(seconds: 30);
const _mostFailures = 5;

/// 盯着一问，直到答完：隔一会儿取一次，上一次回来才发下一次。连着几次取不到就
/// 不取了。App 在后台时不取，回来接着取，回答存在服务器上，不会丢。
class TurnPoller {
  TurnPoller(
    this._api,
    this._turnId, {
    required this.onTurn,
    required this.onLost,
    this.now = DateTime.now,
  });

  final AssistantApi _api;
  final String _turnId;

  /// 每取到一次调一次，最后一次是答完了的。
  final void Function(Turn turn) onTurn;

  /// 连着几次取不到，不再取了。
  final void Function() onLost;
  final DateTime Function() now;

  late final DateTime _started = now();
  Timer? _timer;
  int _failures = 0;
  bool _asking = false;
  bool _paused = false;
  bool _ended = false;

  void start() {
    _started;
    _next();
  }

  /// 不再取，在路上的回来也不算。
  void stop() {
    _ended = true;
    _timer?.cancel();
  }

  void pause() {
    _paused = true;
    _timer?.cancel();
  }

  void resume() {
    if (!_paused) return;
    _paused = false;
    unawaited(_ask());
  }

  void _next() {
    if (_ended || _paused) return;
    final early = now().difference(_started) < _oftenFor;
    _timer = Timer(early ? _often : _seldom, _ask);
  }

  Future<void> _ask() async {
    if (_ended || _asking) return;
    _asking = true;
    Turn? turn;
    try {
      turn = await _api.poll(_turnId);
      _failures = 0;
    } on StaleError {
      _ended = true;
    } on UnauthorizedError {
      _ended = true;
    } catch (_) {
      _failures++;
    }
    _asking = false;
    if (_ended) return;
    if (turn != null) {
      if (!turn.active) stop();
      onTurn(turn);
    } else if (_failures >= _mostFailures) {
      stop();
      onLost();
    }
    _next();
  }
}
