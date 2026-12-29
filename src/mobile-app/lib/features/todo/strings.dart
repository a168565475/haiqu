abstract final class TodoStrings {
  static const title = '待办';
  static const nothing = '没有要办的事';

  static const _weekdays = ['一', '二', '三', '四', '五', '六', '日'];

  static String date(DateTime day) =>
      '${day.month}月${day.day}日 周${_weekdays[day.weekday - 1]}';
}
