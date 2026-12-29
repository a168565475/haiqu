import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/session.dart';
import 'todo_api.dart';

/// 主界面在的时候才留着，退出登录就丢掉，下一个人登录重新取。
final todoProvider = AsyncNotifierProvider<TodoController, TodoData>(
  TodoController.new,
  isAutoDispose: true,
  retry: (_, _) => null,
);

class TodoController extends AsyncNotifier<TodoData> {
  @override
  Future<TodoData> build() => _load();

  Future<void> reload() async {
    final next = await AsyncValue.guard(_load);
    if (ref.mounted) state = next;
  }

  Future<TodoData> _load() async {
    await ref.read(sessionProvider.notifier).ensureKnown();
    return fetchTodo(ref.read(apiClientProvider));
  }
}
