import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// 手机的安全存储（安卓密钥库、苹果钥匙串）。
///
/// 有的手机密钥库会坏，读写都报错。这时当作什么都没存：
/// 照样能登录、能用，只是关掉 App 以后要重新登录。
class SecureStore {
  const SecureStore();

  static const _store = FlutterSecureStorage();

  Future<String?> read(String key) async {
    try {
      return await _store.read(key: key);
    } on PlatformException {
      return null;
    }
  }

  Future<void> write(String key, String value) =>
      _ignoringDamage(() => _store.write(key: key, value: value));

  Future<void> delete(String key) =>
      _ignoringDamage(() => _store.delete(key: key));

  Future<void> _ignoringDamage(Future<void> Function() action) async {
    try {
      await action();
    } on PlatformException {
      return;
    }
  }
}
