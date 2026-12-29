import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

/// 一条预设的回应。
class FakeReply {
  const FakeReply(this.status, {this.json, this.html, this.cookies = const []});

  final int status;
  final Object? json;
  final String? html;

  /// `Set-Cookie` 的原文，如 `csrftoken=aaa; Path=/`。
  final List<String> cookies;
}

/// 同一个地址按带的参数给不同回应时用。
typedef ReplyTo = Object Function(SentRequest request);

/// 记下来的一次请求。
class SentRequest {
  SentRequest(this.method, this.path, this.query, this.headers, this.body);

  final String method;
  final String path;
  final Map<String, String> query;
  final Map<String, dynamic> headers;
  final Object? body;

  String get cookie => headers['cookie'] as String? ?? '';

  @override
  String toString() => '$method $path';
}

/// 假的网络层：按“方法 路径”给预设回应，并记下收到的请求。
///
/// 同一个地址可以排几条回应，依次给出，最后一条一直用。
class FakeAdapter implements HttpClientAdapter {
  final _replies = <String, List<Object>>{};
  final sent = <SentRequest>[];

  /// 没有预设回应的请求。接口层会把任何异常当成没连上，所以单独记下来核对。
  final unexpected = <String>[];

  /// [reply] 是 [FakeReply]，或者它的 Future（可以一直不回），或者要抛出的异常，
  /// 或者看请求给回应的 [ReplyTo]。
  void on(String request, Object reply) =>
      _replies.putIfAbsent(request, () => []).add(reply);

  /// 把这个地址的回应全换掉。
  void replace(String request, Object reply) => _replies[request] = [reply];

  /// 这个地址现在的回应。
  Object replies(String request) => _replies[request]!.last;

  List<String> get log => [for (final request in sent) '$request'];

  SentRequest last(String request) =>
      sent.lastWhere((candidate) => '$candidate' == request);

  List<SentRequest> all(String request) => [
    for (final candidate in sent)
      if ('$candidate' == request) candidate,
  ];

  int count(String request) => log.where((entry) => entry == request).length;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final request = SentRequest(
      options.method,
      options.uri.path,
      options.uri.queryParameters,
      {...options.headers},
      options.data,
    );
    sent.add(request);

    final queue = _replies['$request'];
    if (queue == null) {
      unexpected.add('$request');
      throw StateError('没有给 $request 预设回应');
    }
    var reply = queue.length > 1 ? queue.removeAt(0) : queue.single;
    if (reply is ReplyTo) reply = reply(request);
    if (reply is Future<Object>) reply = await reply;
    if (reply is! FakeReply) throw reply;

    final isHtml = reply.html != null;
    return ResponseBody.fromString(
      reply.html ?? (reply.json == null ? '' : jsonEncode(reply.json)),
      reply.status,
      headers: {
        Headers.contentTypeHeader: [
          isHtml ? 'text/html; charset=utf-8' : Headers.jsonContentType,
        ],
        if (reply.cookies.isNotEmpty) 'set-cookie': reply.cookies,
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

/// 几个测试都要用的回应。
const me = 'GET /api/auth/me/';
const login = 'POST /api/auth/login/';
const logout = 'POST /api/auth/logout/';
const devices = 'POST /api/v1/app/devices/';

const signedOutReply = FakeReply(
  200,
  json: {'authenticated': false, 'user': null},
  cookies: ['csrftoken=aaa; Path=/; SameSite=Lax'],
);

const signedInReply = FakeReply(
  200,
  json: {
    'authenticated': true,
    'user': {'id': 7, 'display_name': '测试员工', 'is_superuser': false},
  },
  cookies: [
    'csrftoken=bbb; Path=/; SameSite=Lax',
    'sessionid=s-1; HttpOnly; Path=/; SameSite=Lax',
  ],
);

const deviceReply = FakeReply(
  200,
  json: {
    'data': {'device_id': 'd-1', 'session_expires_at': '2027-03-29T00:00:00Z'},
  },
);

/// `/api/v1/` 出错时统一的外壳。
Map<String, Object?> errorBody(
  String message, {
  String code = 'ERROR',
  Map<String, List<String>>? fields,
}) => {
  'error': {
    'code': code,
    'message': message,
    'field_errors': ?fields,
    'request_id': 'r-1',
  },
};
