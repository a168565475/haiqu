import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';
import 'strings.dart';

class PickupPage extends StatelessWidget {
  const PickupPage({super.key, required this.printingOrderId});

  final String printingOrderId;

  @override
  Widget build(BuildContext context) => AppPage(
    header: NavBar(
      title: OutsourcingStrings.pickup,
      onBack: () => Navigator.pop(context),
    ),
  );
}
