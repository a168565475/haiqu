import 'outsourcing_api.dart';

typedef FetchPage = Future<OrderPage> Function(int page);

/// 一页页取下来的单子，列表和搜索共用。
class OrderFeed {
  OrderFeed._(this._fetch, this._page, this.rows, this.total, this.hasMore);

  /// 取头 [pages] 页；取到的都没有能看的单子时接着往下取。
  static Future<OrderFeed> load(FetchPage fetch, {int pages = 1}) async {
    var feed = OrderFeed._(fetch, 0, const [], 0, true);
    do {
      feed = await feed.more();
    } while (feed.hasMore && (feed._page < pages || feed.rows.isEmpty));
    return feed;
  }

  final FetchPage _fetch;
  final int _page;
  final List<OrderRow> rows;
  final int total;
  final bool hasMore;

  /// 接着取下一页，回来的是接上以后的。
  Future<OrderFeed> more() async {
    final next = await _fetch(_page + 1);
    return OrderFeed._(
      _fetch,
      _page + 1,
      [...rows, ...next.rows],
      next.total,
      next.hasMore,
    );
  }

  /// 从头再取一遍，取过几页还取几页，回来时不会短一截。
  Future<OrderFeed> again() => load(_fetch, pages: _page);
}
