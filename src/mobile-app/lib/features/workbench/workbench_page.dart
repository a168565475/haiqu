import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';

class WorkbenchPage extends StatelessWidget {
  const WorkbenchPage({super.key});

  @override
  Widget build(BuildContext context) =>
      const AppPage(header: DarkHeader(title: '工作台', plain: true));
}
