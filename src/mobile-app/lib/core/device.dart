import 'dart:io';

import 'package:package_info_plus/package_info_plus.dart';

import 'secure_store.dart';
import 'uuid.dart';

const _key = 'device_id';
const _store = SecureStore();

Future<String>? _pending;

/// 这台手机的编号：第一次生成一个 UUID 存起来，以后一直用它。
Future<String> deviceId() =>
    _pending ??= _loadOrCreate().whenComplete(() => _pending = null);

Future<String> _loadOrCreate() async {
  final saved = await _store.read(_key);
  if (saved != null) return saved;
  final created = newUuid();
  await _store.write(_key, created);
  return created;
}

Future<String> appVersion() async => (await PackageInfo.fromPlatform()).version;

/// 登记设备时报给服务器的几项。
Future<Map<String, dynamic>> deviceRegistration() async => {
  'device_id': await deviceId(),
  'platform': Platform.isIOS ? 'IOS' : 'ANDROID',
  'model': '',
  'app_version': await appVersion(),
  'push_token': '',
};
