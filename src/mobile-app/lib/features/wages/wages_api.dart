import '../../core/api_client.dart';
import 'wage_models.dart';

const _schemes = '/api/v1/workshop-reporting/wage-schemes/';

/// 批过厂长这一级，还要总经理再批。
const _pendingFinal = 'PENDING_FINAL';

/// 等我批的，交得早的在前。
Future<List<WageRow>> fetchWageInbox(ApiClient api) async {
  final data = (await api.get('${_schemes}approval-inbox/'))['data'] as Json;
  return [
    for (final row in (data['rows'] as List).cast<Json>())
      WageRow.fromJson(row),
  ];
}

Future<WageCard> fetchWageCard(ApiClient api, String id) async =>
    WageCard.fromJson(
      (await api.get('$_schemes$id/approval-card/'))['data'] as Json,
    );

/// 回来的是还要不要总经理再批。
Future<bool> approveWage(ApiClient api, WageCard card) async {
  final answer = await _decide(api, card, 'approve', {});
  return (answer['data'] as Json)['status'] == _pendingFinal;
}

Future<void> returnWage(ApiClient api, WageCard card, String reason) =>
    _decide(api, card, 'return', {'comment': reason});

Future<Json> _decide(ApiClient api, WageCard card, String action, Json body) =>
    api.post(
      '$_schemes${card.id}/$action/',
      body: body,
      headers: {'If-Match': card.etag},
    );
