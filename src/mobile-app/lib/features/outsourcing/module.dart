import '../../app/feature_registry.dart';
import '../../app/web_paths.dart';
import 'list_page.dart';
import 'order_by_id_page.dart';
import 'outsourcing_api.dart';
import 'pending_record.dart';
import 'printing_order_page.dart';
import 'sewing_order_page.dart';
import 'warehouse_view.dart';

const _printingEntry = 'outsourcing.printing';

/// 外发：看丝印和车缝的外发单；登记拉货、发料、回货。
final outsourcingModule = FeatureModule(
  id: 'outsourcing',
  entries: {
    _printingEntry: (_) => const OutsourcingListPage(initialCode: printingCode),
    sewingEntry: (_) => const OutsourcingListPage(initialCode: sewingCode),
  },
  targets: {
    'outsourcing_list': (_, target) =>
        OutsourcingListPage(overdue: target['overdue'] == true),
    'outsourcing_order': (_, target) {
      final id = target['id'] as String;
      return switch (target['access']) {
        printingAccess => PrintingOrderPage(id),
        null => OrderByIdPage(id),
        _ => SewingOrderPage(id),
      };
    },
  },
  webPaths: [
    WebPath(
      '/workshop/outsourcing',
      entries: const {_printingEntry, sewingEntry},
      target: (_) => {'kind': 'outsourcing_list'},
    ),
    WebPath(
      '/workshop/outsourcing/tube/{id}',
      entries: const {_printingEntry, sewingEntry},
      target: (id) => {'kind': 'outsourcing_order', 'id': id},
    ),
  ],
  onShellReady: resolvePending,
);
