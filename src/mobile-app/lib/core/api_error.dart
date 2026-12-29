/// 接口出错时抛的都是它，页面按类型决定显示什么。
sealed class ApiError implements Exception {}

/// 401：没登录，或者会话到期、账号停用。
class UnauthorizedError extends ApiError {}

/// 403：没有权限。
class ForbiddenError extends ApiError {
  ForbiddenError(this.detail);

  final String detail;
}

/// 409、412：数据被别人改过。
class ConflictError extends ApiError {
  ConflictError(this.detail);

  final String detail;
}

/// 400：填的不对。[fields] 是每一项的话，[detail] 是总的一句。
class ValidationError extends ApiError {
  ValidationError(this.fields, this.detail);

  final Map<String, List<String>> fields;
  final String? detail;
}

/// 断网、超时、回来的不是我们的接口。
class NetworkError extends ApiError {}

/// 5xx，以及上面没列的状态（如开关没开时的 404）。
class ServerError extends ApiError {
  ServerError(this.status, [this.detail]);

  final int status;
  final String? detail;
}

/// `/api/auth/` 的 403：CSRF 没通过，返回的是网页不是 JSON。
class CsrfRejectedError extends ApiError {}

/// 换过人或退出过登录，之前发的请求作废，回来什么都不算数。
class StaleError extends ApiError {}

/// 原样再发一次有没有用：断网、超时、服务器自己出错时有用，服务器明说不行的没用。
bool canRetry(ApiError error) => switch (error) {
  NetworkError() => true,
  ServerError(:final status) => status >= 500 || status == 408 || status == 429,
  _ => false,
};

/// 服务器说的那句话；没说就是空的。
String? wordsOf(ApiError error) {
  final words = switch (error) {
    ForbiddenError(:final detail) || ConflictError(:final detail) => detail,
    ServerError(:final detail) => detail,
    ValidationError(:final detail, :final fields) =>
      detail ?? fields.values.expand((messages) => messages).firstOrNull,
    _ => null,
  };
  return words == null || words.isEmpty ? null : words;
}
