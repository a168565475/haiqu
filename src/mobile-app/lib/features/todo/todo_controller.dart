import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_error.dart';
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
    if (ref.mounted && next.error is! StaleError) state = next;
  }

  Future<TodoData> _load() async {
    final session = ref.read(sessionProvider.notifier);
    await session.ensureKnown();
    try {
      return await fetchTodo(ref.read(apiClientProvider));
    } on ForbiddenError {
      // 没分岗位的人后端一律不让进：先核实还是不是这个人，再当作什么都没有。
      await session.restore();
      return TodoData(board: [], sections: [], badges: {});
    }
  }
}
