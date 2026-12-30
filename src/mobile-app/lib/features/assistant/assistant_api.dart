import '../../core/api_client.dart';
import 'models.dart';

const _base = '/api/v1/assistant/';

/// 和电脑上是同一个助手、同一份对话记录。
class AssistantApi {
  AssistantApi(this._api);

  final ApiClient _api;

  Future<AssistantStatus> status() async =>
      AssistantStatus.fromJson(await _get('status/'));

  Future<List<Conversation>> conversations() async => [
    for (final row
        in ((await _api.get('${_base}conversations/'))['data'] as List)
            .cast<Json>())
      Conversation.fromJson(row),
  ];

  /// 一段对话里的每一问，旧的在前。
  Future<List<Turn>> conversation(String id) async => [
    for (final turn
        in ((await _get('conversations/$id/'))['turns'] as List).cast<Json>())
      Turn.fromJson(turn),
  ];

  /// 不给 [conversationId] 就是新的一段。
  Future<Turn> ask(String question, {String? conversationId}) async =>
      Turn.fromJson(
        await _post('turns/', {
          'question': question,
          'conversation_id': ?conversationId,
        }),
      );

  Future<Turn> poll(String turnId) async =>
      Turn.fromJson(await _get('poll/', query: {'turn': turnId}));

  Future<Turn> stop(String turnId) async =>
      Turn.fromJson(await _post('turns/$turnId/stop/'));

  /// 回来的是新的一问，或者要去的一页。
  Future<({Turn? turn, TurnAction? action})> pressFollowup(
    String turnId,
    String key,
  ) async {
    final went = await _post('turns/$turnId/followup/', {'key': key});
    return (
      turn: went['turn'] is Json ? Turn.fromJson(went['turn'] as Json) : null,
      action: went['action'] is Json
          ? TurnAction.fromJson(went['action'] as Json)
          : null,
    );
  }

  Future<Json> _get(String path, {Json? query}) async =>
      (await _api.get('$_base$path', query: query))['data'] as Json;

  Future<Json> _post(String path, [Json? body]) async =>
      (await _api.post('$_base$path', body: body))['data'] as Json;
}
