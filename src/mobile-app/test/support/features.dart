import 'package:erp/app/feature_registry.dart';
import 'package:erp/design/components/components.dart';
import 'package:erp/design/icons.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:material_ui/material_ui.dart';

/// 假的功能页，只写着自己是谁。
class FakeFeaturePage extends StatelessWidget {
  const FakeFeaturePage(this.name, {super.key});

  final String name;

  @override
  Widget build(BuildContext context) => AppPage(
    header: NavBar(title: name, onBack: () => Navigator.pop(context)),
  );
}

/// 一个假模块，认得 [entries] 这些入口和 [kinds] 这些去向。
FeatureModule fakeModule({
  List<String> entries = const [],
  List<String> kinds = const [],
}) => FeatureModule(
  id: 'fake',
  entries: {for (final key in entries) key: (_) => FakeFeaturePage('入口 $key')},
  targets: {
    for (final kind in kinds)
      kind: (_, target) => FakeFeaturePage('去向 $kind ${target['id'] ?? ''}'),
  },
);

final fakeAssistant = FeatureModule(
  id: 'assistant',
  tab: TabSpec(
    label: '助手',
    icon: AppIcons.chat,
    builder: (_) => const FakeFeaturePage('助手页'),
  ),
);

Override withModules(List<FeatureModule> modules) =>
    featureRegistryProvider.overrideWithValue(FeatureRegistry(modules));
