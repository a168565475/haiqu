import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'strings.dart';
import 'wage_card_page.dart';
import 'wage_models.dart';
import 'wages_api.dart';

final wageInboxProvider = FutureProvider<List<WageRow>>(
  (ref) => fetchWageInbox(ref.watch(apiClientProvider)),
  isAutoDispose: true,
  retry: (_, _) => null,
);

/// 等我批的工价。
class WageListPage extends ConsumerWidget {
  const WageListPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final inbox = ref.watch(wageInboxProvider);
    final rows = inbox.hasError ? null : inbox.value;

    Future<void> reload() async {
      ref.invalidate(wageInboxProvider);
      await ref.read(wageInboxProvider.future).then((_) {}, onError: (_) {});
    }

    Future<void> open(WageRow row) async {
      await context.openPage(WageCardPage(row.id));
      if (context.mounted) await reload();
    }

    return AppPage(
      header: NavBar(
        title: WageStrings.inbox,
        onBack: () => Navigator.pop(context),
      ),
      onRefresh: reload,
      children: [
        if (rows != null && rows.isNotEmpty)
          SectionBlock(
            children: [
              for (final row in rows)
                PriceRow(
                  title: row.productName,
                  soft: row.workshopName,
                  number: row.taskNumber,
                  sub: WageStrings.by(
                    row.submittedBy,
                    monthDay(row.submittedOn),
                  ),
                  mark: row.isChange ? WageStrings.change : '',
                  price: row.perPiece,
                  unit: WageStrings.yuan,
                  onTap: () => open(row),
                ),
            ],
          ),
        if (rows != null && rows.isEmpty) const EmptyState(WageStrings.nothing),
        if (inbox.hasError)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: reload,
          ),
      ],
    );
  }
}
