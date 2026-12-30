import '../../app/feature_registry.dart';
import 'wage_card_page.dart';
import 'wage_list_page.dart';

/// 工价审批：等我批的工价，批准或者退回。
final wagesModule = FeatureModule(
  id: 'wages',
  entries: {'workshop.wages': (_) => const WageListPage()},
  targets: {
    'wage_approvals': (_, _) => const WageListPage(),
    'wage': (_, target) => WageCardPage(target['id'] as String),
  },
);
