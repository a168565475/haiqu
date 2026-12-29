import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'core/config.dart';

void main() {
  checkApiBase(apiBase, release: kReleaseMode);
  runApp(const ErpApp());
}

class ErpApp extends StatelessWidget {
  const ErpApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const MaterialApp(
      title: '嗨趣',
      debugShowCheckedModeBanner: false,
      home: Scaffold(body: Center(child: Text('嗨趣'))),
    );
  }
}
