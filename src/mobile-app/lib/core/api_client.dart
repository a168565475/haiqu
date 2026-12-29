import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:dio_cookie_manager/dio_cookie_manager.dart';

import 'api_error.dart';

const _timeout = Duration(seconds: 15);
const _csrfCookie = 'csrftoken';
const _sessionCookie = 'sessionid';

/// 和 ERP 说话的唯一出口：带会话和 CSRF，把错误翻成 [ApiError]。
class ApiClient {
  ApiClient({
    required String baseUrl,
    required CookieJar cookieJar,
    HttpClientAdapter? adapter,
  }) : _base = Uri.parse(baseUrl),
       _cookies = cookieJar,
       _dio = Dio(
         BaseOptions(
           baseUrl: baseUrl,
           connectTimeout: _timeout,
           sendTimeout: _timeout,
           receiveTimeout: _timeout,
         ),
       ) {
    if (adapter != null) _dio.httpClientAdapter = adapter;
    _dio.interceptors
      ..add(InterceptorsWrapper(onRequest: _signWrites))
      ..add(CookieManager(cookieJar));
  }

  final Uri _base;
  final CookieJar _cookies;
  final Dio _dio;

  /// 这一次登录期间发的请求都挂在它上面。
  CancelToken _current = CancelToken();

  /// 任何请求收到 401 时调一次。
  void Function()? onUnauthorized;

  BaseOptions get options => _dio.options;

  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, dynamic>? query,
  }) => _send('GET', path, query: query);

  /// [headers] 是要多带的请求头，如 `If-Match`。
  Future<Map<String, dynamic>> post(
    String path, {
    Object? body,
    Map<String, String>? headers,
  }) => _send('POST', path, body: body, headers: headers);

  Future<void> delete(String path) => _send('DELETE', path);

  /// 登录、退出、会话失效时调：还没回来的请求全部作废，
  /// 它们带的 cookie、数据和 401 都不能落到下一次登录头上。
  void dropPending() {
    _current.cancel();
    _current = CancelToken();
  }

  /// 手机上存没存着登录会话（不保证服务器还认）。
  Future<bool> hasSession() async => await _cookie(_sessionCookie) != null;

  Future<void> clearCookies() => _cookies.deleteAll();

  Future<String?> _cookie(String name) async {
    final cookies = await _cookies.loadForRequest(_base);
    return cookies.where((cookie) => cookie.name == name).firstOrNull?.value;
  }

  /// 令牌登录后会换，所以每次发之前重读；HTTPS 下没有 Origin 会被拒。
  Future<void> _signWrites(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    if (options.method != 'GET') {
      options.headers['X-CSRFToken'] = await _cookie(_csrfCookie);
      options.headers['Origin'] = _base.origin;
      options.headers['Referer'] = '${_base.origin}/';
    }
    handler.next(options);
  }

  Future<Map<String, dynamic>> _send(
    String method,
    String path, {
    Object? body,
    Map<String, dynamic>? query,
    Map<String, String>? headers,
  }) async {
    final login = _current;
    final Response<dynamic> response;
    try {
      response = await _dio.request<dynamic>(
        path,
        data: body,
        queryParameters: query,
        cancelToken: login,
        options: Options(method: method, headers: headers),
      );
    } on DioException catch (failure) {
      if (login.isCancelled) throw StaleError();
      final error = _translate(path, failure.response);
      if (error is UnauthorizedError) onUnauthorized?.call();
      throw error;
    }
    if (login.isCancelled) throw StaleError();
    final data = response.data;
    if (data is Map<String, dynamic>) return data;
    if (response.statusCode == 204) return {};
    throw NetworkError();
  }
}

ApiError _translate(String path, Response<dynamic>? response) {
  final status = response?.statusCode;
  if (response == null || status == null || status < 400) return NetworkError();

  final data = response.data;
  final body = data is Map<String, dynamic> ? data : const <String, dynamic>{};
  // /api/v1/ 出错统一包在 error 里，/api/auth/ 只有一句 detail。
  final error = body['error'];
  final envelope = error is Map<String, dynamic> ? error : null;
  final detail = (envelope?['message'] ?? body['detail'])?.toString();

  return switch (status) {
    400 => ValidationError(_fields(envelope?['field_errors']), detail),
    401 => UnauthorizedError(),
    403 when path.startsWith('/api/auth/') => CsrfRejectedError(),
    403 => ForbiddenError(detail ?? ''),
    409 || 412 => ConflictError(detail ?? ''),
    _ => ServerError(status, detail),
  };
}

Map<String, List<String>> _fields(Object? raw) => {
  if (raw is Map<String, dynamic>)
    for (final MapEntry(:key, :value) in raw.entries)
      key: [
        if (value is List)
          for (final message in value) '$message'
        else
          '$value',
      ],
};
