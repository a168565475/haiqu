typedef Json = Map<String, dynamic>;

/// 钱都是服务器拼好的字，手机不算、不改位数。

/// 等我批的一份。
class WageRow {
  WageRow.fromJson(Json json)
    : id = json['id'] as String,
      productName = json['product_name'] as String,
      workshopName = json['workshop_name'] as String,
      taskNumber = json['task_number'] as String,
      submittedBy = json['submitted_by'] as String,
      submittedOn = DateTime.parse(json['submitted_on'] as String),
      perPiece = json['per_piece_total'] as String,
      isChange = json['is_change'] as bool;

  final String id;
  final String productName;
  final String workshopName;
  final String taskNumber;
  final String submittedBy;
  final DateTime submittedOn;

  /// 做一件一共多少钱。
  final String perPiece;

  /// 是改以前定过的工价。
  final bool isChange;
}

/// 一道工序。
class WageLine {
  WageLine.fromJson(Json json)
    : name = json['name'] as String,
      note = json['note'] as String,
      price = json['price'] as String,
      unitPrice = json['unit_price'] as String? ?? '',
      times = json['times'] as int,
      previousPrice = json['previous_price'] as String?;

  final String name;

  /// 部位或说明。
  final String note;

  /// 做一件的钱。做几次的，是 [unitPrice] 乘 [times] 以后的。
  final String price;
  final String unitPrice;
  final int times;

  /// 改价以前是多少，没改过是空的。
  final String? previousPrice;
}

/// 提交、批准、退回的一笔。
class WageEvent {
  WageEvent.fromJson(Json json)
    : actor = json['actor'] as String,
      action = json['action'] as String,
      on = DateTime.parse(json['on'] as String),
      comment = json['comment'] as String;

  final String actor;
  final String action;
  final DateTime on;

  /// 退回的原因。
  final String comment;
}

/// 一份工价。
class WageCard {
  WageCard.fromJson(Json json)
    : id = json['id'] as String,
      etag = json['etag'] as String,
      canDecide = json['can_decide'] as bool,
      standing = json['standing'] as String,
      productName = json['product_name'] as String,
      workshopName = json['workshop_name'] as String,
      taskNumber = json['task_number'] as String,
      submittedBy = json['submitted_by'] as String,
      submittedOn = DateTime.parse(json['submitted_on'] as String),
      remark = json['remark'] as String,
      lines = [
        for (final line in (json['lines'] as List).cast<Json>())
          WageLine.fromJson(line),
      ],
      perPiece = json['per_piece_total'] as String,
      wholeOrder = json['order_total'] as String?,
      events = [
        for (final event in (json['events'] as List).cast<Json>())
          WageEvent.fromJson(event),
      ];

  final String id;
  final String etag;

  /// 现在轮到这个人批。
  final bool canDecide;

  /// 不轮到他时，现在到哪一步了。
  final String standing;
  final String productName;
  final String workshopName;
  final String taskNumber;
  final String submittedBy;
  final DateTime submittedOn;
  final String remark;
  final List<WageLine> lines;
  final String perPiece;

  /// 整单一共多少钱，算不出来是空的。
  final String? wholeOrder;

  /// 新的在前。
  final List<WageEvent> events;
}
