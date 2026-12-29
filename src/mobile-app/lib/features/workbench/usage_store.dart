import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/secure_store.dart';
import '../../core/session.dart';

final usageProvider = NotifierProvider<UsageStore, Map<String, int>>(
  UsageStore.new,
);

/// 这个人每个工作台入口点过几次，只存在这台手机上。
class UsageStore extends Notifier<Map<String, int>> {
  static const _store = SecureStore();

  late String _key;
  late Future<void> _loaded;

  @override
  Map<String, int> build() {
    final person = ref.watch(
      sessionProvider.select(
        (session) => session is SignedIn ? session.user.id : null,
      ),
    );
    _key = 'entry_usage:$person';
    _loaded = _load(_key);
    return const {};
  }

  Future<void> _load(String key) async {
    final saved = parse(await _store.read(key));
    // 读的工夫里换了人，读到的就不要了。
    if (ref.mounted && key == _key) state = saved;
  }

  Future<void> record(String entry) async {
    await _loaded;
    if (!ref.mounted) return;
    state = {...state, entry: (state[entry] ?? 0) + 1};
    await _store.write(_key, jsonEncode(state));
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
