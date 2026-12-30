/// 几个页面都用到的字。
abstract final class CommonStrings {
  static const brand = '嗨趣';
  static const inputHint = '请输入';
  static const notConnected = '没连上';
  static const retry = '再试一次';
  static const ok = '知道了';
}

/// `12-29`
String monthDay(DateTime date) =>
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';
