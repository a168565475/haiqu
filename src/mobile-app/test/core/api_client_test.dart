import 'dart:io';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:erp/core/api_client.dart';
import 'package:erp/core/api_error.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_adapter.dart';

void main() {
  late FakeAdapter server;
  late ApiClient api;

  setUp(() {
    server = FakeAdapter();
    api = ApiClient(
      baseUrl: 'http://127.0.0.1:8080',
      cookieJar: CookieJar(),
      adapter: server,
    );
  });

  test('write requests carry the csrf cookie value and an Origin', () async {
    server
      ..on(me, signedOutReply)
      ..on('POST /api/v1/x/', const FakeReply(200, json: {'data': {}}));
    await api.get('/api/auth/me/');
    await api.post('/api/v1/x/', body: {'a': 1});

    final sent = server.last('POST /api/v1/x/');
    expect(sent.headers['X-CSRFToken'], 'aaa');
    expect(sent.headers['Origin'], 'http://127.0.0.1:8080');
    expect(sent.headers['Referer'], 'http://127.0.0.1:8080/');
  });

  test('delete is a write too', () async {
    server
      ..on(me, signedOutReply)
      ..on('DELETE /api/v1/x/', const FakeReply(204));
    await api.get('/api/auth/me/');
    await api.delete('/api/v1/x/');

    expect(server.last('DELETE /api/v1/x/').headers['X-CSRFToken'], 'aaa');
  });

  test(
    'after login rotates the token the next write uses the new one',
    () async {
      server
        ..on(me, signedOutReply)
        ..on(login, signedInReply)
        ..on('POST /api/v1/x/', const FakeReply(200, json: {'data': {}}));
      await api.get('/api/auth/me/');
      await api.post('/api/auth/login/');
      await api.post('/api/v1/x/');

      final nextPost = server.last('POST /api/v1/x/');
      expect(nextPost.headers['X-CSRFToken'], 'bbb');
      expect(nextPost.cookie, contains('sessionid=s-1'));
    },
  );

  test('an empty 204 answer is an empty map', () async {
    server.on('POST /api/v1/x/', const FakeReply(204));
    expect(await api.post('/api/v1/x/'), isEmpty);
  });

  group('errors', () {
    Future<Object> failing(Object reply, {String path = '/api/v1/x/'}) async {
      server.on('POST $path', reply);
      try {
        await api.post(path);
      } catch (error) {
        return error;
      }
      fail('应该抛错');
    }

    test('401 is UnauthorizedError and is reported', () async {
      var reported = 0;
      api.onUnauthorized = () => reported++;
      final error = await failing(FakeReply(401, json: errorBody('没登录')));
      expect(error, isA<UnauthorizedError>());
      expect(reported, 1);
    });

    test('403 keeps what the server said', () async {
      final error = await failing(FakeReply(403, json: errorBody('没有权限')));
      expect(error, isA<ForbiddenError>());
      expect((error as ForbiddenError).detail, '没有权限');
    });

    test('409 and 412 are ConflictError', () async {
      for (final status in [409, 412]) {
        final error = await failing(
          FakeReply(status, json: errorBody('别人改过了')),
          path: '/api/v1/$status/',
        );
        expect((error as ConflictError).detail, '别人改过了');
      }
    });

    test('400 gives the message of every field', () async {
      final error = await failing(
        FakeReply(
          400,
          json: errorBody(
            '现在的密码不对',
            fields: {
              'current_password': ['现在的密码不对'],
            },
          ),
        ),
      );
      expect((error as ValidationError).fields, {
        'current_password': ['现在的密码不对'],
      });
      expect(error.detail, '现在的密码不对');
    });

    test('400 from /api/auth/ has a plain detail', () async {
      final error = await failing(
        const FakeReply(400, json: {'detail': '用户名或密码错误'}),
        path: '/api/auth/login/',
      );
      expect((error as ValidationError).detail, '用户名或密码错误');
      expect(error.fields, isEmpty);
    });

    test('an html 403 on /api/auth/login/ becomes CsrfRejectedError', () async {
      final error = await failing(
        const FakeReply(403, html: '<h1>CSRF verification failed</h1>'),
        path: '/api/auth/login/',
      );
      expect(error, isA<CsrfRejectedError>());
    });

    test('5xx is ServerError with its status', () async {
      final error = await failing(const FakeReply(502, html: 'Bad Gateway'));
      expect((error as ServerError).status, 502);
    });

    test('timeouts and socket errors become NetworkError', () async {
      final options = RequestOptions();
      final failures = [
        DioException.connectionTimeout(
          timeout: const Duration(seconds: 15),
          requestOptions: options,
        ),
        DioException.receiveTimeout(
          timeout: const Duration(seconds: 15),
          requestOptions: options,
        ),
        const SocketException('断网'),
        const HttpException('连接断了'),
      ];
      for (final (index, failure) in failures.indexed) {
        final error = await failing(failure, path: '/api/v1/$index/');
        expect(error, isA<NetworkError>(), reason: '$failure');
      }
    });

    test('a web page where data should be counts as not connected', () async {
      final error = await failing(const FakeReply(200, html: '<p>请先登录无线网</p>'));
      expect(error, isA<NetworkError>());
    });
  });

  test('requests give up after 15 seconds', () {
    expect(api.options.connectTimeout, const Duration(seconds: 15));
    expect(api.options.receiveTimeout, const Duration(seconds: 15));
    expect(api.options.sendTimeout, const Duration(seconds: 15));
  });
}
