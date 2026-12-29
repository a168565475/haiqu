import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/session.dart';
import '../core/startup.dart';
import '../core/strings.dart';
import '../design/components/components.dart';
import '../design/theme.dart';
import '../features/auth/login_page.dart';
import '../features/update/update_page.dart';

final themeProvider = Provider<ThemeData>((ref) => buildTheme());

class ErpApp extends ConsumerWidget {
  const ErpApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return MaterialApp(
      title: CommonStrings.brand,
      debugShowCheckedModeBanner: false,
      theme: ref.watch(themeProvider),
      locale: const Locale('zh', 'CN'),
      supportedLocales: const [Locale('zh', 'CN')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      // 系统字再大也只放到 1.3 倍，再大一行放不下。
      builder: (context, child) =>
          MediaQuery.withClampedTextScaling(maxScaleFactor: 1.3, child: child!),
      home: switch ((ref.watch(startupProvider), ref.watch(sessionProvider))) {
        (Starting(), _) => const BrandScaffold(brand: CommonStrings.brand),
        (final UpdateRequired update, _) => UpdatePage(update),
        (Started(), SignedOut()) => const LoginPage(),
        (Started(), _) => const SizedBox(),
      },
    );
  }
}
