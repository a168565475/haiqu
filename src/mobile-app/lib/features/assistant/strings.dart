/// 助手各屏上的字，照设计稿；别的话都是服务器给的。
abstract final class AssistantStrings {
  static const title = '助手';
  static const hint = '发消息';
  static const looking = '正在查';
  static const onComputer = '在电脑上办';
  static const stepOnComputer = '这一步在电脑上办';
  static const lost = '没取到回答';
  static const history = '以前的对话';
  static const noHistory = '没有以前的对话';
  static const yesterday = '昨天';

  static String todo(String label, int count) => '$label $count';
}
