import 'outsourcing_api.dart';

typedef FetchPage = Future<OrderPage> Function(int page);

/// 少于这么多张可能不够一屏，滑不动就不会接着取。和接口一页的张数一样。
const _enough = 20;

/// 一页页取下来的单子，列表和搜索共用。
class OrderFeed {
  OrderFeed._(this._fetch, this._page, this.rows, this.total, this.hasMore);

  /// 取头 [pages] 页；筛掉一些以后不够一屏的，接着往下取。
  static Future<OrderFeed> load(FetchPage fetch, {int pages = 1}) async {
    var feed = OrderFeed._(fetch, 0, const [], 0, true);
    do {
      feed = await feed.more();
    } while (feed.hasMore &&
        (feed._page < pages || feed.rows.length < _enough));
    return feed;
  }

  final FetchPage _fetch;
  final int _page;
  final List<OrderRow> rows;
  final int total;
  final bool hasMore;

  /// 接着取，回来的是接上以后的。整页都筛掉了的再取下一页。
  Future<OrderFeed> more() async {
    var page = _page;
    OrderPage next;
    do {
      next = await _fetch(++page);
    } while (next.rows.isEmpty && next.hasMore);
    return OrderFeed._(
      _fetch,
      page,
      [...rows, ...next.rows],
      next.total,
      next.hasMore,
    );
  }

  /// 从头再取一遍，取过几页还取几页，回来时不会短一截。
  Future<OrderFeed> again() => load(_fetch, pages: _page);
}
