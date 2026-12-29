import 'package:cookie_jar/cookie_jar.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// 把 cookie 存进手机的安全存储（安卓密钥库、苹果钥匙串），不落在普通文件里。
class SecureCookieStorage implements Storage {
  static const _store = FlutterSecureStorage();
  static const _prefix = 'cookie:';

  @override
  Future<void> init(bool persistSession, bool ignoreExpires) async {}

  @override
  Future<String?> read(String key) => _store.read(key: '$_prefix$key');

  @override
  Future<void> write(String key, String value) =>
      _store.write(key: '$_prefix$key', value: value);

  @override
  Future<void> delete(String key) => _store.delete(key: '$_prefix$key');

  @override
  Future<void> deleteAll(List<String> keys) async {
    for (final key in keys) {
      await delete(key);
    }
  }
}
