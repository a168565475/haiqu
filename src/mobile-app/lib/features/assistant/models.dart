typedef Json = Map<String, dynamic>;

/// 能不能用。不能用时 [reason] 是服务器说的那一句。
class AssistantStatus {
  AssistantStatus.fromJson(Json json)
    : usable = json['can_use'] == true && json['enabled'] == true,
      reason = _text(json['reason']);

  final bool usable;
  final String reason;
}

/// 带路：去电脑端的哪一页。
class TurnAction {
  TurnAction.fromJson(Json json)
    : title = _text(json['title']),
      path = _text(json['path']),
      guided = json['guide'] != null;

  final String title;
  final String path;

  /// 带着电脑上的操作引导：是要去办一件事，不只是看。
  final bool guided;
}

/// 一类待办，和有几条。
class TurnTodo {
  TurnTodo.fromJson(Json json)
    : label = _text(json['label']),
      count = json['count'] is int ? json['count'] as int : 0,
      path = _text(json['path']),
      guided = json['guide'] != null;

  final String label;
  final int count;

  /// 别人的待办没有地址。
  final String path;
  final bool guided;
}

/// 接下来可以问的一句。问什么由服务器存着，点了只说是哪一个。
class Followup {
  Followup.fromJson(Json json)
    : key = _text(json['key']),
      title = _text(json['title']),
      used = json['used'] == true;

  final String key;
  final String title;
  final bool used;
}

/// 手机这一版不画的卡，都是一问里的一项。
const _cards = [
  'proposals',
  'picks',
  'tasks',
  'watches',
  'schedules',
  'drafts',
  'uploads',
  'exports',
];

/// 一问一答。只解手机画得出来的，别的（包括以后新加的）放过去，不报错。
class Turn {
  factory Turn.fromJson(Json json) {
    final actions = _maps(json['actions']);
    final paths = <String>{};
    return Turn._(
      id: json['id'] as String,
      conversationId: json['conversation_id'] as String,
      question: _text(json['question']),
      active: json['active'] == true,
      statusLabel: _text(json['status_label']),
      answer: _text(json['answer']),
      error: _text(json['error']),
      links: {
        if (json['links'] case final Json links)
          for (final MapEntry(:key, :value) in links.entries)
            if (value is String) key: value,
      },
      actions: [
        for (final action in actions.map(TurnAction.fromJson))
          // 程序放了入口，模型又开了一次的，同一页只留一个。
          if (action.path.isNotEmpty && paths.add(action.path)) action,
      ],
      todos: [
        for (final action in actions)
          for (final todo in _maps(action['todos'])) TurnTodo.fromJson(todo),
      ],
      followups: [
        for (final one in _maps(json['followups'])) Followup.fromJson(one),
      ],
      warnings: [
        for (final warning in _list(json['warnings']))
          if (warning is String) warning,
      ],
      needsComputer:
          _cards.any((card) => _list(json[card]).isNotEmpty) ||
          actions.any((action) => action['draft'] != null),
    );
  }

  Turn._({
    required this.id,
    required this.conversationId,
    required this.question,
    required this.active,
    required this.statusLabel,
    required this.answer,
    required this.error,
    required this.links,
    required this.actions,
    required this.todos,
    required this.followups,
    required this.warnings,
    required this.needsComputer,
  });

  final String id;
  final String conversationId;
  final String question;

  /// 还在排队或者正在答。
  final bool active;

  /// 服务器的说法，如“已停止”。
  final String statusLabel;

  /// 到现在为止的全文。
  final String answer;

  /// 没答成时服务器说的话。
  final String error;

  /// 正文里的单号 → 电脑端的地址。
  final Map<String, String> links;
  final List<TurnAction> actions;
  final List<TurnTodo> todos;
  final List<Followup> followups;
  final List<String> warnings;

  /// 有手机不画的卡。
  final bool needsComputer;
}

class Conversation {
  Conversation.fromJson(Json json)
    : id = json['id'] as String,
      title = _text(json['title']),
      lastTurnAt = DateTime.parse(json['last_turn_at'] as String).toLocal();

  final String id;
  final String title;
  final DateTime lastTurnAt;
}

String _text(Object? value) => value is String ? value : '';

List<dynamic> _list(Object? value) => value is List ? value : const [];

List<Json> _maps(Object? value) => _list(value).whereType<Json>().toList();
