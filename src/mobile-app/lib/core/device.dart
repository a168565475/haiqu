import 'dart:io';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:package_info_plus/package_info_plus.dart';

const _key = 'device_id';
const _store = FlutterSecureStorage();

Future<String>? _pending;

/// 这台手机的编号：第一次生成一个 UUID 存起来，以后一直用它。
Future<String> deviceId() =>
    _pending ??= _loadOrCreate().whenComplete(() => _pending = null);

Future<String> _loadOrCreate() async {
  final saved = await _store.read(key: _key);
  if (saved != null) return saved;
  final created = _uuid();
  await _store.write(key: _key, value: created);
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

/// 随机的 UUID（第 4 版）。
String _uuid() {
  final random = Random.secure();
  final bytes = List.generate(16, (_) => random.nextInt(256));
  bytes[6] = bytes[6] & 0x0F | 0x40;
  bytes[8] = bytes[8] & 0x3F | 0x80;
  final hex = [for (final byte in bytes) byte.toRadixString(16).padLeft(2, '0')]
      .join();
  return [
    hex.substring(0, 8),
    hex.substring(8, 12),
    hex.substring(12, 16),
    hex.substring(16, 20),
    hex.substring(20),
  ].join('-');
}
