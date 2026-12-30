/// 外发各屏上的字，照设计稿。
abstract final class OutsourcingStrings {
  static const title = '外发';
  static const onlyOverdue = '只看超期';
  static const nothing = '没有外发单';
  static const nothingOverdue = '没有超期的';
  static const searchHint = '任务单号、产品、颜色';
  static const notFound = '没有搜到';

  static String overdue(int days) => '超 $days 天';
  static String due(DateTime date) => '${day(date)} 交';
  static const ended = '已结束';
  static const cancelled = '已取消';

  static const returned = '已回';
  static const dispatched = '已发';
  static const planned = '计划';
  static const missing = '还差';
  static const toSend = '应发';

  static const printingOrder = '丝印单';
  static const sewingOrder = '车缝单';
  static const part = '部位';
  static const pieces = '裁片';
  static const colors = '颜色';

  /// 合单：产品一样时写几个颜色，不一样时写一共几款。
  static String colorCount(int count) => '$count 色';
  static String productCount(int count) => '等 $count 款';
  static const sentPieces = '发出的裁片';
  static const pickups = '拉货记录';
  static const receipts = '回货记录';
  static const dispatches = '发料记录';
  static const pickup = '登记拉货';
  static const dispatch = '发料';
  static const receipt = '回货';
  static const registerDispatch = '登记发料';
  static const registerReceipt = '登记回货';

  static const from = '从';
  static const to = '送到';
  static const thisTime = '本次拉走';
  static const sentThisTime = '本次发出';
  static const receivedThisTime = '本次回货';
  static const fillAll = '全部填上';
  static const pickable = '可拉';
  static const sendable = '可发';
  static const cuttingRoom = '裁床';
  static const pickupDate = '拉货日期';
  static const dispatchDate = '发料日期';
  static const receiptDate = '回货日期';
  static const into = '入库';
  static const zone = '库区';
  static const today = '今天';
  static const remark = '备注';
  static const remarkHint = '可以不填';
  static const total = '合计';
  static const registered = '已登记';
  static const finish = '完成';

  static const moreThanMissing = '比还差的多';
  static const goBackAndEdit = '回去改';
  static const registerAnyway = '照这个登记';
  static String extra(String part, int quantity, String unit) =>
      '$part　多 $quantity $unit';
  static String partCount(int count) => '等 $count 个部位';

  static const noAnswer = '没收到结果，再按一次不会登记重复';
  static const notRegistered = '没登记上';
  static const ok = '知道了';
  static const lastRegistered = '上次那一笔已经登记上了';
  static const lastNotRegistered = '上次那一笔没登记上';
  static const giveUp = '不登记了';
  static const again = '再登记一次';

  static String lastWhat(String product, String pickedUp) =>
      '$product　$pickedUp';
  static String lastWhere(String from, String to, DateTime date) =>
      '$from 送到 $to　${day(date)}';
  static String lastInto(String warehouse, DateTime date) =>
      '$into $warehouse　${day(date)}';

  static const separator = '、';

  static String pickedUp(int quantity, String unit) =>
      '拉走 $quantity $unit'.trimRight();
  static String received(int quantity, String unit) =>
      '回货 $quantity $unit'.trimRight();
  static String sent(int quantity, String unit) =>
      '发出 $quantity $unit'.trimRight();

  static String pickedUpBy(String who, String factories) => '$who　送到$factories';
  static String receivedParts(Iterable<(String, int)> parts) =>
      [for (final (name, quantity) in parts) '$name $quantity'].join('　');
  static String sentBy(String who, String source) => '$who　$source';

  static String fromPrinter(String factory) => '从$factory拉来';
  static const fromWorkshop = '车间直发';
  static const fromWarehouse = '仓库发出';

  /// `12-29`
  static String day(DateTime date) =>
      '${date.month.toString().padLeft(2, '0')}-'
      '${date.day.toString().padLeft(2, '0')}';
}
