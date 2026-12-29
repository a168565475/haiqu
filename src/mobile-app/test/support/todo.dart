import 'fake_adapter.dart';

Map<String, Object?> board(String title, int value, {String? kind}) => {
  'title': title,
  'value': value,
  'target': kind == null ? null : {'kind': kind},
};

Map<String, Object?> row(
  String title, {
  String number = '',
  String sub = '',
  String side = '',
  String tone = '',
  Map<String, Object?>? target,
}) => {
  'title': title,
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
}) => FakeReply(
  200,
  json: {
    'data': {'board': board, 'sections': sections, 'badges': <String, int>{}},
  },
);
