import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// 截图要用真的字：安卓系统自带的两种，加上随 App 打包的数字字体。
Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  TestWidgetsFlutterBinding.ensureInitialized();
  await _load('NotoSansSC', ['test/fonts/NotoSansSC-subset.otf']);
  await _load('Roboto', ['test/fonts/Roboto-subset.ttf']);
  await _load('BarlowSC', [
    'assets/fonts/BarlowSemiCondensed-Medium.ttf',
    'assets/fonts/BarlowSemiCondensed-SemiBold.ttf',
  ]);
  await testMain();
}

Future<void> _load(String family, List<String> files) {
  final loader = FontLoader(family);
  for (final file in files) {
    loader.addFont(
      File(file).readAsBytes().then((bytes) => ByteData.sublistView(bytes)),
    );
  }
  return loader.load();
}
