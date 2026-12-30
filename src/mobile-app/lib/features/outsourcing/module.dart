import '../../app/feature_registry.dart';
import 'list_page.dart';
import 'outsourcing_api.dart';
import 'pending_pickup.dart';
import 'printing_order_page.dart';
import 'sewing_order_page.dart';
import 'warehouse_view.dart';

/// 外发：看丝印和车缝的外发单，在丝印厂登记拉货。
final outsourcingModule = FeatureModule(
  id: 'outsourcing',
  entries: {
    'outsourcing.printing': (_) =>
        const OutsourcingListPage(initialCode: printingCode),
    sewingEntry: (_) => const OutsourcingListPage(initialCode: sewingCode),
  },
  targets: {
    'outsourcing_list': (_, target) =>
        OutsourcingListPage(overdue: target['overdue'] == true),
    'outsourcing_order': (_, target) {
      final id = target['id'] as String;
      return target['access'] == printingAccess
          ? PrintingOrderPage(id)
          : SewingOrderPage(id);
    },
  },
  onShellReady: resolvePendingPickup,
);
