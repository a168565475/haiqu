import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/startup.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'strings.dart';

/// 用手机自带的浏览器打开网址。
final openUrlProvider = Provider<Future<void> Function(Uri)>(
  (ref) =>
      (uri) => launchUrl(uri, mode: LaunchMode.externalApplication),
);

/// 版本太旧：整屏挡住，只能去下载新版。
class UpdatePage extends ConsumerWidget {
  const UpdatePage(this.update, {super.key});

  final UpdateRequired update;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final url = Uri.tryParse(update.downloadUrl);
    final canOpen = url != null && url.hasScheme;
    return BrandScaffold(
      brand: CommonStrings.brand,
      children: [
        const SheetTitle(UpdateStrings.title),
        LinedRows(
          children: [
            KvRow.sheet(label: UpdateStrings.current, number: update.current),
            KvRow.sheet(label: UpdateStrings.latest, number: update.latest),
          ],
        ),
        SheetButton(
          label: UpdateStrings.download,
          onPressed: canOpen ? () => ref.read(openUrlProvider)(url) : null,
        ),
      ],
    );
  }
}
