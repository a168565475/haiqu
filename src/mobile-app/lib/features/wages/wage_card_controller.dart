import 'package:flutter/foundation.dart';

import '../../core/api_client.dart';
import '../../core/api_error.dart';
import 'strings.dart';
import 'wage_models.dart';
import 'wages_api.dart';

/// 一份工价，和批准、退回办到哪了。
class WageCardController extends ChangeNotifier {
  WageCardController(this._api, this._id, {required this._onDecided});

  final ApiClient _api;
  final String _id;

  /// 原来轮到他、现在不轮到他了，调一次：他办成了，或者别人先办了。
  final VoidCallback _onDecided;

  WageCard? _card;
  bool _failed = false;
  bool _busy = false;
  bool _unanswered = false;
  bool _disposed = false;

  /// 刚批完、刚退回时说的话。
  String? _said;

  /// 没取到时是空的，原来的不能当真。
  WageCard? get card => _failed ? null : _card;
  bool get failed => _failed;
  bool get busy => _busy;

  /// 刚才没拿到结果，看过了还轮到他。
  bool get unanswered => _unanswered;

  /// 底下那句话；轮到他批时是空的。
  String? get said =>
      _said ?? (card?.canDecide ?? true ? null : card!.standing);

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  /// 第几次取。后来又取过、又办成过的，前面那次晚到了不算。
  int _round = 0;

  Future<void> load() async {
    final round = ++_round;
    final waited = _card?.canDecide ?? false;
    try {
      final card = await fetchWageCard(_api, _id);
      if (round != _round) return;
      _card = card;
      if (waited && !card.canDecide) _onDecided();
      _failed = false;
      _said = null;
      _unanswered = false;
    } on StaleError {
      return;
    } catch (_) {
      if (round != _round) return;
      _failed = true;
    }
    _changed();
  }

  /// 回来的是服务器不让办的那个错。办成了、没拿到结果的都是空的。
  Future<ApiError?> approve() => _decide(
    (card) async => await approveWage(_api, card)
        ? WageStrings.approvedNext
        : WageStrings.approved,
  );

  Future<ApiError?> giveBack(String reason) => _decide((card) async {
    await returnWage(_api, card, reason);
    return WageStrings.returned;
  });

  /// 这两个请求没有编号，发两遍就是办两次：没拿到结果的不重发，重取这一份看它
  /// 现在到哪一步了。
  Future<ApiError?> _decide(Future<String> Function(WageCard card) send) async {
    if (_busy) return null;
    _busy = true;
    _unanswered = false;
    _changed();
    try {
      if (_failed) await load();
      final card = this.card;
      if (card == null || !card.canDecide) return null;
      _said = await send(card);
      _onDecided();
      await _refresh();
    } on StaleError {
      return null;
    } on UnauthorizedError {
      return null;
    } on ApiError catch (error) {
      if (!canRetry(error)) return error;
      final before = _card;
      await load();
      final card = this.card;
      if (card != null && card.canDecide) {
        // 两级都能批的人：第一级其实批上了，不能让他以为没批上又点一次。
        final landed =
            card.etag != before?.etag &&
            card.events.firstOrNull?.action == WageStrings.approve;
        if (landed) _said = WageStrings.approvedNext;
        _unanswered = !landed;
      }
    } finally {
      _busy = false;
      _changed();
    }
    return null;
  }

  /// 办成以后把记录也换成新的；取不到就算了，办成了是真的。
  Future<void> _refresh() async {
    final round = ++_round;
    try {
      final card = await fetchWageCard(_api, _id);
      if (round == _round) _card = card;
    } catch (_) {
      return;
    }
  }
}
