import '../../app/feature_registry.dart';
import '../../app/web_paths.dart';
import 'wage_card_page.dart';
import 'wage_list_page.dart';

const _entry = 'workshop.wages';

/// 工价审批：等我批的工价，批准或者退回。
final wagesModule = FeatureModule(
  id: 'wages',
  entries: {_entry: (_) => const WageListPage()},
  targets: {
    'wage_approvals': (_, _) => const WageListPage(),
    'wage': (_, target) => WageCardPage(target['id'] as String),
  },
  webPaths: [
    WebPath(
      '/workshop/wage-schemes',
      entries: const {_entry},
      target: (_) => {'kind': 'wage_approvals'},
    ),
    for (final path in const [
      '/workshop/wage-schemes/{id}',
      '/workshop/wage-approval/{id}',
    ])
      WebPath(
        path,
        entries: const {_entry},
        target: (id) => {'kind': 'wage', 'id': id},
      ),
  ],
);
