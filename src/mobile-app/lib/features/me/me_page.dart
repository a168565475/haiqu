import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/app_config.dart';
import '../../core/device.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'strings.dart';

final _versionProvider = FutureProvider<String>((ref) => appVersion());

class MePage extends ConsumerStatefulWidget {
  const MePage({super.key});

  @override
  ConsumerState<MePage> createState() => _MePageState();
}

class _MePageState extends ConsumerState<MePage> {
  bool _leaving = false;

  Future<void> _signOut() async {
    setState(() => _leaving = true);
    await ref.read(sessionProvider.notifier).logout();
    if (mounted) setState(() => _leaving = false);
  }

  @override
  Widget build(BuildContext context) {
    final config = ref.watch(appConfigProvider);
    final session = ref.watch(sessionProvider);
    final person = config.value;
    final name = switch (session) {
      _ when person != null && person.hasPerson => person.displayName,
      SignedIn(:final user) => user.displayName,
      _ => null,
    };
    if (name == null) {
      return AppPage(
        header: const DarkHeader(title: MeStrings.title, plain: true),
        children: [
          if (config.hasError)
            EmptyState(
              CommonStrings.notConnected,
              actionLabel: CommonStrings.retry,
              onAction: ref.read(appConfigProvider.notifier).reload,
            ),
        ],
      );
    }
    return AppPage(
      header: PersonHeader(
        name: name,
        roles: MeStrings.roles(person?.roleTitles ?? const []),
      ),
      children: [
        SectionList(
          children: [
            SectionBlock(
              children: [
                KvRow(
                  label: MeStrings.changePassword,
                  onTap: context.openPassword,
                ),
                KvRow(
                  label: MeStrings.version,
                  number: ref.watch(_versionProvider).value ?? '',
                ),
              ],
            ),
            SectionBlock(
              children: [
                DangerRow(
                  label: MeStrings.signOut,
                  onTap: _leaving ? null : _signOut,
                ),
              ],
            ),
          ],
        ),
      ],
    );
  }
}
