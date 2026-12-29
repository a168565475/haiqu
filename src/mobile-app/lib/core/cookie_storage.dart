import 'package:cookie_jar/cookie_jar.dart';

import 'secure_store.dart';

/// 把 cookie 存进安全存储，不落在普通文件里。
class SecureCookieStorage implements Storage {
  static const _store = SecureStore();
  static const _prefix = 'cookie:';

  @override
  Future<void> init(bool persistSession, bool ignoreExpires) async {}

  @override
  Future<String?> read(String key) => _store.read('$_prefix$key');

  @override
  Future<void> write(String key, String value) =>
      _store.write('$_prefix$key', value);

  @override
  Future<void> delete(String key) => _store.delete('$_prefix$key');

  @override
  Future<void> deleteAll(List<String> keys) async {
    for (final key in keys) {
      await delete(key);
    }
  }
}
