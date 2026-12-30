/// 工价审批各屏上的字，照设计稿。
abstract final class WageStrings {
  static const inbox = '工价审批';
  static const wage = '工价';
  static const change = '改工价';
  static const nothing = '没有待批的工价';
  static const yuan = '元';

  static String by(String who, String day) => '$who　$day';
  static String submitted(String who, String day) => '$who　$day 提交';
  static String times(String unitPrice, int times) => '$unitPrice × $times 次';
  static String before(String price) => '以前 $price';

  static const perPiece = '做一件合计';
  static const wholeOrder = '整单合计';
  static const records = '记录';
  static String record(String who, String action) => '$who　$action';

  static const approve = '批准';
  static const giveBack = '退回';
  static const reason = '退回原因';
  static const approved = '已批准';
  static const approvedNext = '已批准，接下来等总经理批准';
  static const returned = '已退回';
}
