import '../../core/api_client.dart';

class BoardItem {
  BoardItem({required this.title, required this.value, this.target});

  factory BoardItem.fromJson(Map<String, dynamic> json) => BoardItem(
    title: json['title'] as String,
    value: json['value'] as int,
    target: json['target'] as Map<String, dynamic>?,
  );

  final String title;
  final int value;
  final Map<String, dynamic>? target;
}

class TodoRow {
  TodoRow({
    required this.title,
    required this.soft,
    required this.tail,
    required this.number,
    required this.sub,
    required this.side,
    required this.tone,
    this.target,
  });

  factory TodoRow.fromJson(Map<String, dynamic> json) => TodoRow(
    title: json['title'] as String,
    soft: json['soft'] as String? ?? '',
    tail: json['tail'] as String? ?? '',
    number: json['number'] as String,
    sub: json['sub'] as String,
    side: json['side'] as String,
    tone: json['tone'] as String,
    target: json['target'] as Map<String, dynamic>?,
  );

  final String title;

  /// 标题后面细一号的字和再后面的话，没有就是空的。
  final String soft;
  final String tail;
  final String number;
  final String sub;
  final String side;
  final String tone;
  final Map<String, dynamic>? target;
}

class TodoSection {
  TodoSection({
    required this.key,
    required this.title,
    required this.state,
    required this.count,
    required this.rows,
    required this.more,
  });

  factory TodoSection.fromJson(Map<String, dynamic> json) => TodoSection(
    key: json['key'] as String,
    title: json['title'] as String,
    state: json['state'] as String,
    count: json['count'] as int,
    rows: [
      for (final row in json['rows'] as List)
        TodoRow.fromJson(row as Map<String, dynamic>),
    ],
    more: json['more'] as bool,
  );

  final String key;
  final String title;

  /// `ok`，或者 `not_scanned`：还没查过，件数不能当真。
  final String state;
  final int count;
  final List<TodoRow> rows;
  final bool more;

  bool get scanned => state != 'not_scanned';
}

class TodoData {
  TodoData({required this.board, required this.sections, required this.badges});

  factory TodoData.fromJson(Map<String, dynamic> json) => TodoData(
    board: [
      for (final item in json['board'] as List)
        BoardItem.fromJson(item as Map<String, dynamic>),
    ],
    sections: [
      for (final section in json['sections'] as List)
        TodoSection.fromJson(section as Map<String, dynamic>),
    ],
    badges: (json['badges'] as Map<String, dynamic>).cast<String, int>(),
  );

  final List<BoardItem> board;
  final List<TodoSection> sections;

  /// 工作台入口的 key → 件数。
  final Map<String, int> badges;

  bool get isClear =>
      sections.isEmpty && board.every((item) => item.value == 0);
}

Future<TodoData> fetchTodo(ApiClient api) async {
  final answer = await api.get('/api/v1/app/todo/');
  return TodoData.fromJson(answer['data'] as Map<String, dynamic>);
}
