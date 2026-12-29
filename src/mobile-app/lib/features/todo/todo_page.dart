import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/feature_registry.dart';
import '../../app/routes.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'strings.dart';
import 'todo_api.dart';
import 'todo_controller.dart';

final clockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

class TodoPage extends ConsumerWidget {
  const TodoPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final registry = ref.watch(featureRegistryProvider);
    final todo = ref.watch(todoProvider);
    final reload = ref.read(todoProvider.notifier).reload;

    // 手机不认识的去向，整条不显示；没有去向的照样显示，只是点不动。
    bool known(Map<String, dynamic>? target) =>
        target == null || registry.hasTarget('${target['kind']}');
    VoidCallback? open(Map<String, dynamic>? target) =>
        target == null ? null : () => context.openTarget(target);

    final data = todo.hasError ? null : todo.value;
    final board = [
      for (final item in data?.board ?? const <BoardItem>[])
        if (known(item.target))
          BoardRow(
            title: item.title,
            value: item.value,
            onTap: open(item.target),
          ),
    ];
    final sections = [
      for (final section in data?.sections ?? const <TodoSection>[])
        if (!section.scanned || section.rows.any((row) => known(row.target)))
          SectionBlock(
            title: section.title,
            count: section.scanned ? section.count : null,
            children: [
              for (final row in section.rows)
                if (known(row.target))
                  ListRow(
                    title: row.title,
                    soft: row.soft,
                    tail: row.tail,
                    number: row.number,
                    sub: row.sub,
                    side: row.side,
                    tone: row.tone,
                    onTap: open(row.target),
                  ),
            ],
          ),
    ];

    return AppPage(
      header: DarkHeader(
        title: TodoStrings.title,
        sub: TodoStrings.date(ref.watch(clockProvider)()),
        plain: board.isEmpty,
      ),
      onRefresh: reload,
      children: [
        if (board.isNotEmpty) Board(children: board),
        if (sections.isNotEmpty) SectionList(children: sections),
        if (data?.isClear ?? false) const EmptyState(TodoStrings.nothing),
        if (todo.hasError)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: reload,
          ),
      ],
    );
  }
}
