import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';

class MePage extends StatelessWidget {
  const MePage({super.key});

  @override
  Widget build(BuildContext context) =>
      const AppPage(header: DarkHeader(title: '我的', plain: true));
}
