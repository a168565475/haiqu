import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/routes.dart';
import '../../core/api_client.dart';
import '../../core/api_error.dart';
import '../../core/secure_store.dart';
import '../../core/session.dart';
import '../../design/components/components.dart';
import 'outsourcing_api.dart';
import 'pickup_controller.dart';
import 'pickup_done_page.dart';
import 'printing_order_page.dart';
import 'strings.dart';

/// 发出去了、还不知道登记上没有的一笔。
class PendingPickup {
  PendingPickup({
    required this.person,
    required this.printingOrderId,
    required this.draft,
    required this.summary,
  });

  factory PendingPickup.fromJson(Json json) => PendingPickup(
    person: json['person'] as String,
    printingOrderId: json['printing_order_id'] as String,
    draft: PickupDraft.fromJson(json['draft'] as Json),
    summary: PickupSummary.fromJson(json['summary'] as Json),
  );

  /// 谁登记的，只问他本人。
  final String person;
  final String printingOrderId;
  final PickupDraft draft;
  final PickupSummary summary;

  Json toJson() => {
    'person': person,
    'printing_order_id': printingOrderId,
    'draft': draft.toJson(),
    'summary': summary.toJson(),
  };
}

/// 存在手机上，关掉 App 也还在。各人存各人的，一个人只存一笔。
class PendingPickupStore {
  static const _store = SecureStore();

  /// 有的手机密钥库是坏的，存不进去也不报错：至少在关掉 App 之前记得。
  final _remembered = <String, PendingPickup>{};

  static String _key(String person) => 'pending_pickup:$person';

  /// 存坏了就当没有。
  Future<PendingPickup?> read(String person) async {
    if (_remembered[person] case final pending?) return pending;
    try {
      final saved = jsonDecode(await _store.read(_key(person)) ?? 'null');
      return saved == null ? null : PendingPickup.fromJson(saved as Json);
    } on FormatException {
      return null;
    } on TypeError {
      return null;
    }
  }

  Future<void> write(PendingPickup pending) {
    _remembered[pending.person] = pending;
    return _store.write(_key(pending.person), jsonEncode(pending.toJson()));
  }

  /// 弄清楚了，删掉。这个人后来又存了别的一笔时，那一笔不动。
  Future<void> clear(PendingPickup pending) async {
    final person = pending.person;
    final stored = await read(person);
    if (stored?.draft.requestId != pending.draft.requestId) return;
    _remembered.remove(person);
    await _store.delete(_key(person));
  }
}

final pendingPickupStoreProvider = Provider<PendingPickupStore>(
  (ref) => PendingPickupStore(),
);

final pickupSenderProvider = Provider<PickupSender>(
  (ref) => PickupSender(
    ref.watch(apiClientProvider),
    ref.watch(pendingPickupStoreProvider),
  ),
);

/// 发出去以后知道了什么。
sealed class PickupAnswer {}

class PickupRegistered extends PickupAnswer {}

/// 肯定没登记上，[error] 里有服务器说的话。
class PickupRefused extends PickupAnswer {
  PickupRefused(this.error);

  final ApiError error;
}

/// 不知道登记上没有。
class PickupUnknown extends PickupAnswer {}

/// 登记拉货只从这里发，发之前先存下来。
///
/// 存着的由看到结果的那一页删：人已经走开了的就留着，下次问他。
class PickupSender {
  PickupSender(this._api, this._store);

  final ApiClient _api;
  final PendingPickupStore _store;

  /// 路上的那一笔有结果了没有，不管成不成。人离开了那一页它也还在走。
  Future<void> get settled => _settled;
  Future<void> _settled = Future.value();

  /// [again]：这一笔以前发过、没收到结果。
  Future<PickupAnswer> send(PendingPickup pending, {required bool again}) {
    final sending = _send(pending, again: again);
    _settled = sending.then((_) {}, onError: (_) {});
    return sending;
  }

  Future<PickupAnswer> _send(
    PendingPickup pending, {
    required bool again,
  }) async {
    await _store.write(pending);
    try {
      await submitRecord(_api, pending.draft);
      return PickupRegistered();
    } on ApiError catch (error) {
      // 登录过期、退出、换了人的，也不算有结果：重新登录以后再问。
      if (canRetry(error) ||
          error is StaleError ||
          error is UnauthorizedError) {
        return PickupUnknown();
      }
      if (!again) return PickupRefused(error);
      // 这一次不让登记，不等于上一次没登记上。
      try {
        return await fetchRequestResult(
              _api,
              RecordKind.pickup,
              pending.draft.requestId,
            )
            ? PickupRegistered()
            : PickupRefused(error);
      } catch (_) {
        return PickupUnknown();
      }
    }
  }

  Future<void> _turn = Future.value();

  /// 问“上次那一笔”的，一个问完了再问下一个，不会叠着弹两次。
  Future<T> inTurn<T>(Future<T> Function() ask) {
    final asking = _turn.then((_) => ask());
    _turn = asking.then((_) {}, onError: (_) {});
    return asking;
  }
}

/// 现在登录的人，[PendingPickup.person] 记的就是它。
String? signedInPerson(WidgetRef ref) => switch (ref.read(sessionProvider)) {
  SignedIn(:final user) => '${user.id}',
  _ => null,
};

enum PendingOutcome {
  /// 没有没弄清的了，可以登记新的。
  clear,

  /// 还不知道登记上没有。
  unknown,

  /// 重新登记上了，成功页已经打开。
  registered,
}

/// 手机上存着一笔没结果的，问清楚登记上没有，没登记上的让人决定还登不登记。
///
/// 重新登记上以后用 [show] 打开成功页；不给的话，先打开那张丝印单垫在下面。
Future<PendingOutcome> resolvePendingPickup(
  BuildContext context,
  WidgetRef ref, {
  void Function(Widget page)? show,
}) => ref
    .read(pickupSenderProvider)
    .inTurn(() => _resolve(context, ref, show: show));

Future<PendingOutcome> _resolve(
  BuildContext context,
  WidgetRef ref, {
  void Function(Widget page)? show,
}) async {
  if (!context.mounted) return PendingOutcome.unknown;
  final api = ref.read(apiClientProvider);
  final store = ref.read(pendingPickupStoreProvider);
  final sender = ref.read(pickupSenderProvider);
  final session = ref.read(sessionProvider.notifier);

  await sender.settled;
  final PendingPickup? pending;
  final bool registered;
  try {
    // 打开时没连上的，这时还不知道是谁。
    await session.ensureKnown();
    if (!context.mounted) return PendingOutcome.unknown;
    final person = signedInPerson(ref);
    if (person == null) return PendingOutcome.unknown;
    pending = await store.read(person);
    if (pending == null) return PendingOutcome.clear;
    registered = await fetchRequestResult(
      api,
      RecordKind.pickup,
      pending.draft.requestId,
    );
  } catch (_) {
    return PendingOutcome.unknown;
  }
  if (!context.mounted) return PendingOutcome.unknown;
  if (registered) {
    await _showRegistered(context, pending.summary);
    await store.clear(pending);
    return PendingOutcome.clear;
  }

  PickupAnswer? result;
  final asked = pending;
  final answer = await _showLast(
    context,
    pending.summary,
    title: OutsourcingStrings.lastNotRegistered,
    reject: OutsourcingStrings.giveUp,
    accept: OutsourcingStrings.again,
    onAccept: () async {
      final answer = result = await sender.send(asked, again: true);
      return answer is PickupUnknown ? OutsourcingStrings.noAnswer : null;
    },
  );
  // 弹着的时候退出了登录，没有选。
  if (answer == null || !context.mounted) return PendingOutcome.unknown;

  if (answer == DialogAnswer.reject && result != null) {
    // 刚才那一下也许登上了，弄清楚才能不要。
    final bool landed;
    try {
      landed = await fetchRequestResult(
        api,
        RecordKind.pickup,
        pending.draft.requestId,
      );
    } catch (_) {
      return PendingOutcome.unknown;
    }
    if (landed) {
      if (!context.mounted) return PendingOutcome.unknown;
      await _showRegistered(context, pending.summary);
    }
  }
  await store.clear(pending);
  if (answer == DialogAnswer.reject) return PendingOutcome.clear;
  if (!context.mounted) return PendingOutcome.registered;
  if (result case PickupRefused(:final error)) {
    await showNotRegistered(context, error);
    return PendingOutcome.clear;
  }
  final done = PickupDonePage(
    summary: pending.summary,
    printingOrderId: pending.printingOrderId,
  );
  if (show != null) {
    show(done);
  } else {
    context
      ..openPage(PrintingOrderPage(pending.printingOrderId))
      ..openPage(done);
  }
  return PendingOutcome.registered;
}

Future<void> _showRegistered(BuildContext context, PickupSummary summary) =>
    _showLast(
      context,
      summary,
      title: OutsourcingStrings.lastRegistered,
      accept: OutsourcingStrings.ok,
    );

/// “上次那一笔”的弹窗，下面写着是哪一笔。
Future<DialogAnswer?> _showLast(
  BuildContext context,
  PickupSummary summary, {
  required String title,
  String? reject,
  required String accept,
  Future<String?> Function()? onAccept,
}) => showAppDialog(
  context,
  title: title,
  strong: OutsourcingStrings.lastWhat(
    '${summary.productName} ${summary.colorName}'.trim(),
    OutsourcingStrings.pickedUp(summary.total, summary.unit),
  ),
  text: OutsourcingStrings.lastWhere(
    summary.fromFactory,
    summary.toFactories,
    summary.date,
  ),
  reject: reject,
  accept: accept,
  onAccept: onAccept,
);

/// 服务器不让登记：弹出它说的那句话。
Future<void> showNotRegistered(BuildContext context, ApiError error) =>
    showAppDialog(
      context,
      title: OutsourcingStrings.notRegistered,
      text: wordsOf(error),
      accept: OutsourcingStrings.ok,
    );
