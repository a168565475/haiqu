import 'fake_adapter.dart';

Map<String, Object?> board(
  String title,
  int value, {
  String? kind,
  Map<String, Object?>? target,
}) => {
  'title': title,
  'value': value,
  'target': target ?? (kind == null ? null : {'kind': kind}),
};

Map<String, Object?> row(
  String title, {
  String? soft,
  String? tail,
  String number = '',
  String sub = '',
  String side = '',
  String tone = '',
  Map<String, Object?>? target,
}) => {
  'title': title,
  // 旧的服务器不给这两项。
  'soft': ?soft,
  'tail': ?tail,
  'number': number,
  'sub': sub,
  'side': side,
  'tone': tone,
  'target': target,
};

Map<String, Object?> section(
  String title,
  List<Map<String, Object?>> rows, {
  int? count,
  String state = 'ok',
}) => {
  'key': title,
  'title': title,
  'count': count ?? rows.length,
  'state': state,
  'rows': rows,
  'more': (count ?? rows.length) > rows.length,
};

FakeReply todoReply({
  List<Map<String, Object?>> board = const [],
  List<Map<String, Object?>> sections = const [],
  Map<String, int> badges = const {},
}) => FakeReply(
  200,
  json: {
    'data': {'board': board, 'sections': sections, 'badges': badges},
  },
);

Map<String, Object?> orderRow(
  String title,
  String soft,
  String tail, {
  required String id,
  required String number,
  required String sub,
  required String side,
  String tone = '',
  String access = 'CUT_PIECE_PRINTING',
}) => row(
  title,
  soft: soft,
  tail: tail,
  number: number,
  sub: sub,
  side: side,
  tone: tone,
  target: {'kind': 'outsourcing_order', 'id': id, 'access': access},
);

/// 外协的待办，照设计稿 `02` 左。
final drawnTodo = todoReply(
  board: [
    board('超期没回', 2, target: {'kind': 'outsourcing_list', 'overdue': true}),
    board('本周到期', 3, target: {'kind': 'outsourcing_list'}),
    board('交给我的事', 1),
  ],
  sections: [
    section('超期没回', drawnOverdue),
    section('交给我的事', [row('催永兴丝印回货', sub: '厂长安排', side: '今天到期')]),
    section('本周到期', [
      orderRow(
        '折叠椅',
        '黑',
        '丝印已回齐',
        id: 'p-0152',
        number: 'SC-2612-0152',
        sub: '台州市路桥区永兴丝网印刷加工厂（二车间）',
        side: '12-30 交',
      ),
      orderRow(
        '月亮椅',
        '黑',
        '丝印已回齐',
        id: 'p-0163',
        number: 'SC-2612-0163',
        sub: '永兴丝印',
        side: '12-31 交',
      ),
      orderRow(
        '露营椅',
        '卡其',
        '车缝还差 600',
        id: 's-0158',
        number: 'SC-2612-0158',
        sub: '顺发车缝',
        side: '01-02 交',
        access: 'TUBE',
      ),
    ]),
  ],
  badges: {'outsourcing.printing': 2, 'outsourcing.sewing': 1},
);

final drawnOverdue = [
  orderRow(
    '月亮椅',
    '墨绿',
    '丝印还差 320',
    id: 'p-0147',
    number: 'SC-2612-0147',
    sub: '永兴丝印',
    side: '超 3 天',
    tone: 'danger',
  ),
  orderRow(
    '露营椅',
    '卡其',
    '丝印还差 1550',
    id: 'p-0158',
    number: 'SC-2612-0158',
    sub: '永兴丝印、宏达印花',
    side: '超 1 天',
    tone: 'danger',
  ),
];
