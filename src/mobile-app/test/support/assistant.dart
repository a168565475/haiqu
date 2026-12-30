import 'fake_adapter.dart';
import 'outsourcing.dart';

/// 助手的假回应。名字、单号都用设计稿 `19`、`20` 那一套编的。
const _base = '/api/v1/assistant';
const assistantStatus = 'GET $_base/status/';
const askTurn = 'POST $_base/turns/';
const pollTurn = 'GET $_base/poll/';
const conversations = 'GET $_base/conversations/';
String conversationOf(String id) => 'GET $_base/conversations/$id/';
String stopOf(String id) => 'POST $_base/turns/$id/stop/';
String followupOf(String id) => 'POST $_base/turns/$id/followup/';

/// 电脑端的地址里都是这样的编号。
const wageId = '0b5f0c5e-6f0a-4a55-9a10-000000000147';
const orderId = '0b5f0c5e-6f0a-4a55-9a10-000000000158';

FakeReply statusReply({
  bool canUse = true,
  bool enabled = true,
  String reason = '',
}) => dataReply({
  'can_use': canUse,
  'can_manage': false,
  'enabled': enabled,
  'testing': false,
  'remembers': true,
  'reads_files': true,
  'reads_originals': false,
  'runs_tasks': true,
  'reason': reason,
});

/// 一问，字段和电脑端 `types/assistant.ts` 里的一样多。
Map<String, Object?> turnJson({
  String id = 't-1',
  String conversation = 'c-1',
  String question = '0147 现在到哪了',
  String status = 'DONE',
  String statusLabel = '已完成',
  bool? active,
  String answer = '',
  String error = '',
  Map<String, String> links = const {},
  List<Map<String, Object?>> actions = const [],
  List<Map<String, Object?>> followups = const [],
  List<String> warnings = const [],
  Map<String, Object?> more = const {},
}) => {
  'id': id,
  'conversation_id': conversation,
  'number': 1,
  'question': question,
  'about': null,
  'status': status,
  'status_label': statusLabel,
  'active': active ?? (status == 'QUEUED' || status == 'RUNNING'),
  'queue_ahead': 0,
  'answer': answer,
  'error': error,
  'links': links,
  'actions': actions,
  'followups': followups,
  'warnings': warnings,
  'steps': <Object>[],
  'memories': <Object>[],
  'uploads': <Object>[],
  'exports': <Object>[],
  'drafts': <Object>[],
  'picks': <Object>[],
  'proposals': <Object>[],
  'tasks': <Object>[],
  'watches': <Object>[],
  'schedules': <Object>[],
  'unfinished': false,
  'reported': false,
  'useful': null,
  'report_note': '',
  'created_at': '2026-12-30T02:12:00Z',
  'finished_at': '2026-12-30T02:12:07Z',
  ...more,
};

Map<String, Object?> goTo(String title, String path, {bool now = false}) => {
  'title': title,
  'path': path,
  'now': now,
};

Map<String, Object?> followup(String key, String title, {bool used = false}) =>
    {'key': key, 'title': title, 'used': used};

/// 一段对话；[at] 是这台手机上的时间。
Map<String, Object?> conversationJson(
  String id,
  String title,
  DateTime at, {
  bool active = false,
  List<Map<String, Object?>>? turns,
}) => {
  'id': id,
  'title': title,
  'last_turn_at': at.toUtc().toIso8601String(),
  'active': active,
  'turns': ?turns,
};
