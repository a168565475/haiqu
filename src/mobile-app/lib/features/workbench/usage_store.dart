import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

final usageProvider = NotifierProvider<UsageStore, Map<String, int>>(
  UsageStore.new,
);

/// 每个工作台入口点过几次，只存在这台手机上。
class UsageStore extends Notifier<Map<String, int>> {
  static const _key = 'entry_usage';
  static const _store = FlutterSecureStorage();

  late Future<void> _loaded;

  @override
  Map<String, int> build() {
    _loaded = _load();
    return const {};
  }

  Future<void> _load() async {
    final saved = parse(await _store.read(key: _key));
    if (ref.mounted) state = saved;
  }

  Future<void> record(String entry) async {
    await _loaded;
    if (!ref.mounted) return;
    state = {...state, entry: (state[entry] ?? 0) + 1};
    await _store.write(key: _key, value: jsonEncode(state));
  }

  /// 存坏了就从头记，不值得报错。
  static Map<String, int> parse(String? saved) {
    try {
      final json = jsonDecode(saved ?? '{}') as Map<String, dynamic>;
      return {
        for (final MapEntry(:key, :value) in json.entries)
          if (value is int) key: value,
      };
    } on FormatException {
      return const {};
    }
  }
}
