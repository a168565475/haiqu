import 'package:flutter/foundation.dart';

import '../../core/api_client.dart';
import '../../core/api_error.dart';
import 'order_feed.dart';
import 'outsourcing_api.dart';

/// 外发列表：几个工艺标签一起取，换标签不用再等。
class OrderListController extends ChangeNotifier {
  OrderListController(
    this._api, {
    required this._overdue,
    required this._warehouse,
  });

  final ApiClient _api;

  /// 走不走仓库那条路。
  final bool _warehouse;
  bool _overdue;
  bool _failed = false;
  bool _gettingMore = false;
  List<Craft>? _crafts;
  List<OrderFeed?> _feeds = const [];

  /// 第几次取。后来又取了一次的，前面那次回来就不要了。
  int _round = 0;

  bool get overdue => _overdue;
  bool get failed => _failed;
  List<Craft> get crafts => _crafts ?? const [];

  /// 这个标签下的单子；还没取到，或者没取成，是空的。
  OrderFeed? feedOf(int? craft) =>
      craft == null ? null : _feeds.elementAtOrNull(craft);

  /// 第一个有单子的标签；都没有就是第一个，还没取到是空的。
  int? get firstWithOrders {
    if (_feeds.isEmpty || _feeds.contains(null)) return null;
    final index = _feeds.indexWhere((feed) => feed!.total > 0);
    return index < 0 ? 0 : index;
  }

  @override
  void dispose() {
    _round++;
    super.dispose();
  }

  Future<void> load() async {
    final round = ++_round;
    try {
      if (_crafts == null || _crafts!.isEmpty) {
        final crafts = await fetchCrafts(_api, warehouse: _warehouse);
        if (round != _round) return;
        _crafts = crafts;
        _feeds = List.filled(crafts.length, null);
        notifyListeners();
      }
      final feeds = await Future.wait([
        for (final (index, craft) in crafts.indexed)
          _feeds[index]?.again() ?? OrderFeed.load(_pages(craft)),
      ]);
      if (round != _round) return;
      _feeds = feeds;
      _failed = false;
    } on StaleError {
      return;
    } catch (_) {
      if (round != _round) return;
      _feeds = List.filled(crafts.length, null);
      _failed = true;
    }
    notifyListeners();
  }

  Future<void> setOverdue(bool value) {
    _overdue = value;
    _feeds = List.filled(crafts.length, null);
    _failed = false;
    notifyListeners();
    return load();
  }

  /// 滑到底时调。没取成不说，再往下滑会再取。
  Future<void> more(int? craft) async {
    final feed = feedOf(craft);
    if (craft == null || feed == null || !feed.hasMore || _gettingMore) return;
    _gettingMore = true;
    try {
      final longer = await feed.more();
      // 等的时候整个重取过了，这是接在旧的后面的，不要。
      if (!identical(feedOf(craft), feed)) return;
      _feeds = [..._feeds]..[craft] = longer;
      notifyListeners();
    } on ApiError {
      return;
    } finally {
      _gettingMore = false;
    }
  }

  FetchPage _pages(Craft craft) {
    final overdue = _overdue;
    return (page) => fetchOrders(
      _api,
      craftId: craft.id,
      overdue: overdue,
      warehouse: _warehouse,
      page: page,
    );
  }
}
