import 'fake_adapter.dart';
import 'outsourcing.dart';

/// 工价审批的假回应。名字、单号、价钱都用设计稿 `17`、`18` 那一套编的。
const _schemes = '/api/v1/workshop-reporting/wage-schemes';
const wageInbox = 'GET $_schemes/approval-inbox/';
String wageCardOf(String id) => 'GET $_schemes/$id/approval-card/';
final wageCard = wageCardOf('w-0147');
const wageApprove = 'POST $_schemes/w-0147/approve/';
const wageReturn = 'POST $_schemes/w-0147/return/';

Map<String, Object?> wageRow({
  String id = 'w-0147',
  String product = '月亮椅',
  String workshop = '车缝',
  String number = 'SC-2612-0147',
  String by = '李娜',
  String on = '2026-12-28',
  String total = '4.65',
  bool change = false,
}) => {
  'id': id,
  'product_name': product,
  'workshop_name': workshop,
  'task_number': number,
  'submitted_by': by,
  'submitted_on': on,
  'per_piece_total': total,
  'is_change': change,
};

final drawnWages = [
  wageRow(),
  wageRow(
    id: 'w-0158',
    product: '露营椅',
    workshop: '裁剪',
    number: 'SC-2612-0158',
    by: '赵敏',
    total: '1.30',
  ),
  wageRow(
    id: 'w-0152',
    product: '折叠椅',
    workshop: '金工',
    number: 'SC-2612-0152',
    by: '周涛',
    on: '2026-12-29',
    total: '6.20',
    change: true,
  ),
  wageRow(
    id: 'w-0155',
    product: '沙滩椅',
    number: 'SC-2612-0155',
    on: '2026-12-29',
    total: '5.10',
  ),
  wageRow(
    id: 'w-0161',
    product: '折叠桌布套',
    number: 'SC-2612-0161',
    on: '2026-12-30',
    total: '2.40',
  ),
];

FakeReply inboxReply([List<Map<String, Object?>>? rows]) {
  final all = rows ?? drawnWages;
  return dataReply({'count': all.length, 'rows': all});
}

Map<String, Object?> wageLine(
  String name,
  String note,
  String price, {
  String? unit,
  int times = 1,
  String? before,
}) => {
  'id': 'l-$name',
  'name': name,
  'note': note,
  'price': price,
  'unit_price': unit ?? price,
  'times': times,
  'previous_price': before,
};

final drawnWageLines = [
  wageLine('车前幅', '前幅', '0.85'),
  wageLine('车后幅', '后幅', '0.85'),
  wageLine('车侧片', '侧片', '1.20', unit: '0.60', times: 2),
  wageLine('合袋', '收纳袋', '0.60', before: '0.50'),
  wageLine('包边', '整件', '0.75'),
  wageLine('打枣', '整件', '0.40', unit: '0.10', times: 4),
];

Map<String, Object?> wageEvent(
  String actor,
  String action,
  String on, {
  String comment = '',
}) => {
  'id': 'e-$actor$action$on',
  'actor': actor,
  'action': action,
  'on': on,
  'comment': comment,
};

final submitted = wageEvent('李娜', '提交', '2026-12-28');

FakeReply cardReply({
  bool canDecide = true,
  String standing = '',
  String remark = '',
  String? orderTotal = '5580',
  String version = 'v1',
  List<Map<String, Object?>>? lines,
  List<Map<String, Object?>>? events,
}) => dataReply({
  'id': 'w-0147',
  'etag': '"w-0147-$version"',
  'can_decide': canDecide,
  'standing': standing,
  'product_name': '月亮椅',
  'workshop_name': '车缝',
  'task_number': 'SC-2612-0147',
  'submitted_by': '李娜',
  'submitted_on': '2026-12-28',
  'remark': remark,
  'is_change': false,
  'lines': lines ?? drawnWageLines,
  'per_piece_total': '4.65',
  'order_total': orderTotal,
  'events': events ?? [submitted],
});

/// 批准、退回以后回来的是整份工价，手机只看它现在的状态。
FakeReply decidedReply(String status) => dataReply({'status': status});
