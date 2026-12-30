import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/clock.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'chat_page.dart';
import 'models.dart';
import 'strings.dart';

final conversationsProvider = FutureProvider<List<Conversation>>(
  (ref) => ref.watch(assistantApiProvider).conversations(),
  isAutoDispose: true,
  retry: (_, _) => null,
);

/// 以前的对话。点一条就回去，带着是哪一段。
class HistoryPage extends ConsumerWidget {
  const HistoryPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final conversations = ref.watch(conversationsProvider);
    final rows = conversations.hasError ? null : conversations.value;
    final now = ref.watch(clockProvider)();
    return AppPage(
      header: NavBar(
        title: AssistantStrings.history,
        onBack: () => Navigator.pop(context),
      ),
      children: [
        if (rows != null && rows.isNotEmpty)
          SectionBlock(
            children: [
              for (final row in rows)
                ListRow(
                  title: row.title,
                  side: _when(row.lastTurnAt, now),
                  plainSide: true,
                  onTap: () => Navigator.pop(context, row.id),
                ),
            ],
          ),
        if (rows != null && rows.isEmpty)
          const EmptyState(AssistantStrings.noHistory),
        if (conversations.hasError)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: () => ref.invalidate(conversationsProvider),
          ),
      ],
    );
  }

  /// 今天的写几点几分，昨天的写“昨天”，再早写月日。
  static String _when(DateTime at, DateTime now) {
    final today = DateTime(now.year, now.month, now.day);
    if (!at.isBefore(today)) {
      return '${at.hour.toString().padLeft(2, '0')}:'
          '${at.minute.toString().padLeft(2, '0')}';
    }
    final yesterday = DateTime(now.year, now.month, now.day - 1);
    return at.isBefore(yesterday) ? monthDay(at) : AssistantStrings.yesterday;
  }
}
