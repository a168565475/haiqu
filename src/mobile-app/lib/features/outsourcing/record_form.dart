import 'package:flutter/foundation.dart';

import '../../core/api_error.dart';
import 'outsourcing_api.dart';
import 'record_summary.dart';

/// 一张登记表：取来的、填着的，和这一笔发到哪一步了。三种登记共用。
abstract class RecordForm extends ChangeNotifier {
  DateTime? _date;
  bool _failed = false;
  bool _loading = false;
  bool _sending = false;
  bool _unanswered = false;
  bool _disposed = false;

  bool get failed => _failed;

  /// 发出去了没收到结果，只能原样再发一次。
  bool get unanswered => _unanswered;

  /// 在路上，或者没收到结果：填的都不能改，改了再发就成了另一笔。
  bool get locked => _sending || _unanswered;

  /// 取到了、该选的选好了，可以填数。
  bool get ready;

  /// 填的数对不对，不看合计。
  @protected
  bool get fits;

  int get total;

  /// 正在重取时不能发：看着的还是旧的数，发出去却会带上新的版本号。
  bool get canSubmit => total > 0 && fits && !_sending && !_loading;

  /// 服务器的今天。
  DateTime get today;

  DateTime get date => _date!;

  set date(DateTime value) {
    _date = value;
    changed();
  }

  /// 填好的这一笔，每次都是新的编号。
  RecordDraft draft(String remark);

  RecordSummary summary();

  void fillAll();

  /// 去服务器取，取到了记下来。已经取过的再取一次，填的数留着。
  @protected
  Future<void> fetch();

  Future<void> load() async {
    _loading = true;
    changed();
    try {
      await fetch();
      _failed = false;
      _date ??= today;
    } on StaleError {
      return;
    } catch (_) {
      _failed = true;
    }
    _loading = false;
    changed();
  }

  /// 上一笔还没弄清，先不取。
  void fail() {
    _failed = true;
    changed();
  }

  /// 开始发、发完有了结果时调。[answered] 是服务器回话了没有。
  void sendingStarted() {
    _sending = true;
    changed();
  }

  void sendingEnded({required bool answered}) {
    _sending = false;
    _unanswered = !answered;
    changed();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  @protected
  void changed() {
    if (!_disposed) notifyListeners();
  }
}

/// 都一样就是它，不一样是空的。
String commonUnit(Iterable<String> units) {
  final different = units.toSet();
  return different.length == 1 ? different.single : '';
}
