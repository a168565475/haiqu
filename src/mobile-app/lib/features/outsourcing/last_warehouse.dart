import '../../core/secure_store.dart';

/// 每个人登记回货上次选的仓，只存在这台手机上。
class LastWarehouse {
  const LastWarehouse(this._person);

  static const _store = SecureStore();

  /// 现在登录的人；还不知道是谁就不记。
  final String? Function() _person;

  static String _key(String person) => 'receipt_warehouse:$person';

  Future<String?> read() async {
    final person = _person();
    return person == null ? null : _store.read(_key(person));
  }

  Future<void> write(String warehouseId) async {
    final person = _person();
    if (person != null) await _store.write(_key(person), warehouseId);
  }
}
