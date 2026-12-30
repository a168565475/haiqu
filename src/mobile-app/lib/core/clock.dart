import 'package:flutter_riverpod/flutter_riverpod.dart';

/// 手机上的现在。测试里换成定死的。
final clockProvider = Provider<DateTime Function()>((ref) => DateTime.now);
