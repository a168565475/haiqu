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

/// 存在手机上，关掉 App 也还在，一次只存一笔。
class PendingPickupStore {
  static const _store = SecureStore();
  static const _key = 'pending_pickup';

  /// 存坏了就当没有。
  Future<PendingPickup?> read() async {
    try {
      final saved = jsonDecode(await _store.read(_key) ?? 'null');
      return saved == null ? null : PendingPickup.fromJson(saved as Json);
    } on FormatException {
      return null;
    } on TypeError {
      return null;
    }
  }

  Future<void> write(PendingPickup pending) =>
      _store.write(_key, jsonEncode(pending.toJson()));

  Future<void> clear() => _store.delete(_key);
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

/// 登记拉货只从这里发：发之前先存下来，有了准信才删。
class PickupSender {
  PickupSender(this._api, this._store);

  final ApiClient _api;
  final PendingPickupStore _store;

  /// 路上的那一笔有结果了没有，不管成不成。人离开了那一页它也还在走。
  Future<void> get settled => _settled;
  Future<void> _settled = Future.value();

  Future<void> send(PendingPickup pending) {
    final sending = _send(pending);
    _settled = sending.then((_) {}, onError: (_) {});
    return sending;
  }

  Future<void> _send(PendingPickup pending) async {
    await _store.write(pending);
    try {
      await submitPickup(_api, pending.draft);
    } on StaleError {
      // 等的时候退出或换了人，结果没看到，留着。
      rethrow;
    } on ApiError catch (error) {
      if (!canRetry(error)) await _store.clear();
      rethrow;
    }
    await _store.clear();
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
}) async {
  final api = ref.read(apiClientProvider);
  final store = ref.read(pendingPickupStoreProvider);
  final sender = ref.read(pickupSenderProvider);
  final person = signedInPerson(ref);

  await sender.settled;
  final pending = await store.read();
  if (pending == null || pending.person != person) return PendingOutcome.clear;

  final bool registered;
  try {
    registered = await fetchPickupResult(api, pending.draft.requestId);
  } catch (_) {
    return PendingOutcome.unknown;
  }
  if (!context.mounted) return PendingOutcome.unknown;

  final summary = pending.summary;
  final answer = await showAppDialog(
    context,
    title: registered
        ? OutsourcingStrings.lastRegistered
        : OutsourcingStrings.lastNotRegistered,
    strong: OutsourcingStrings.lastWhat(
      '${summary.productName} ${summary.colorName}'.trim(),
      OutsourcingStrings.pickedUp(summary.total, summary.unit),
    ),
    text: OutsourcingStrings.lastWhere(
      summary.fromFactory,
      summary.toFactories,
      summary.date,
    ),
    reject: registered ? null : OutsourcingStrings.giveUp,
    accept: registered ? OutsourcingStrings.ok : OutsourcingStrings.again,
  );
  if (registered || answer == DialogAnswer.reject) {
    await store.clear();
    return PendingOutcome.clear;
  }
  // 弹着的时候退出了登录，没有选。
  if (answer == null || !context.mounted) return PendingOutcome.unknown;

  try {
    await sender.send(pending);
  } on ApiError catch (error) {
    if (error is StaleError || canRetry(error)) return PendingOutcome.unknown;
    if (context.mounted) await showNotRegistered(context, error);
    return PendingOutcome.clear;
  }
  if (!context.mounted) return PendingOutcome.registered;
  final done = PickupDonePage(
    summary: summary,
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

/// 服务器不让登记：弹出它说的那句话。
Future<void> showNotRegistered(BuildContext context, ApiError error) =>
    showAppDialog(
      context,
      title: OutsourcingStrings.notRegistered,
      text: wordsOf(error),
      accept: OutsourcingStrings.ok,
    );
