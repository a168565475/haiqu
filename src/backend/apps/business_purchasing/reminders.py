"""每天早上提醒一次：快到交期、过了交期、催发票、样品费该退。每人合成一条，没有要提醒的不发。

只看现在的情况：出完货、收齐票、退了样品费就不再提醒。漏跑几天，补的也是现在的情况，不补旧消息。
"""
from dataclasses import dataclass
from datetime import time, timedelta

from django.db import transaction
from django.utils import timezone

from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import BIZ_PURCHASING, BIZ_PURCHASING_NAME

from .ledger import ledger
from .models import BizOrder, BizReminderRule, BizSample, DeliveryKind, OrderStatus, SampleRefund
from .orders import loaded
from .permissions import VIEW_ORDER, employee_can, employee_sees_supplier, employee_told, enabled

SEND_AT = time(9)
MAX_GAP = 7  # 停了很久再开，最多回头看七天
OVERDUE_EVERY = 3
SHOWN = 6
KINDS = (("SOON", "快到交期"), ("OVERDUE", "过了交期"), ("INVOICE", "催发票"), ("REFUND", "样品费该退"))


@dataclass(frozen=True)
class Reminder:
    kind: str
    name: str
    supplier: str
    tail: str
    people: tuple

    def text(self, known):
        """业务员不能看供应商是哪家。"""
        return " ".join(filter(None, (self.name, self.supplier if known else "", self.tail)))


def rule():
    return BizReminderRule.objects.first() or BizReminderRule()


def _days(last_run_on, today):
    """这次要管哪几天：上次跑完以后的每一天，算上今天。"""
    start = max(last_run_on + timedelta(days=1), today - timedelta(days=MAX_GAP - 1)) if last_run_on else today
    return [start + timedelta(days=offset) for offset in range((today - start).days + 1)]


def _people(*employees):
    return tuple(dict.fromkeys(person for person in employees if person))


def _supplier(row):
    return (row.supplier.short_name or row.supplier.full_name) if row.supplier else ""


def _unshipped(order):
    """还没出完的交期：分批的一批一条。"""
    if order.delivery_kind != DeliveryKind.BATCHES:
        if order.delivery_on and not ledger(order).fully_shipped:
            yield order.delivery_on, ""
        return
    shipped = {}
    for row in order.shipments.all():
        shipped[row.batch_id] = shipped.get(row.batch_id, 0) + row.quantity
    for index, batch in enumerate(order.batches.all(), 1):
        if batch.delivery_on and sum(row.quantity for row in batch.quantities.all()) > shipped.get(batch.pk, 0):
            yield batch.delivery_on, f"第{index}批"


def _delivery(order, days, today, setting):
    owner = _people(order.salesperson, order.order_follower) or _people(order.created_by)
    for due, batch in _unshipped(order):
        name, left = (f"{order.order_no}{batch}", _supplier(order)), (due - today).days
        if left >= 0 and any((due - day).days in setting.delivery_days for day in days):
            yield Reminder("SOON", *name, "今天" if left == 0 else f"还有 {left} 天", owner)
        elif left < 0 and any((day - due).days > 0 and ((day - due).days - 1) % OVERDUE_EVERY == 0 for day in days):
            yield Reminder("OVERDUE", *name, f"过了 {-left} 天", _people(*owner, order.purchaser))


def _invoice(order, days, setting):
    shipments = [row.shipped_on for row in order.shipments.all()]
    if not shipments or ledger(order).invoice not in ("MISSING", "PART"):
        return
    first = min(shipments) + timedelta(days=setting.invoice_days)
    if any(day == first or (day > first and day.weekday() == 0) for day in days):
        people = _people(order.order_follower, order.purchaser) or _people(order.salesperson, order.created_by)
        yield Reminder("INVOICE", order.order_no, _supplier(order), "", people)


def _refund(sample, days):
    since = sample.refund_due_on
    if any(since is None or day == since + timedelta(days=1) or (day > since and day.weekday() == 0) for day in days):
        yield Reminder("REFUND", sample.sample_no, _supplier(sample), f"{sample.fee:,.2f}", _people(sample.purchaser) or _people(sample.salesperson, sample.created_by))


def due_reminders(today, setting, *, last_run_on=None):
    days = _days(last_run_on, today)
    for order in loaded(BizOrder.objects.filter(status=OrderStatus.ACTIVE)).prefetch_related("shipments").order_by("delivery_on", "order_no"):
        yield from _delivery(order, days, today, setting)
        yield from _invoice(order, days, setting)
    for sample in BizSample.objects.filter(refund=SampleRefund.WAITING).select_related("supplier", "purchaser", "salesperson", "created_by").order_by("created_at"):
        yield from _refund(sample, days)


def digests(today, setting, *, last_run_on=None, missed=None):
    """[(员工, 标题, 正文)]；离职的、没有查看权限的不发，名字记进 missed。"""
    found = {}
    for reminder in due_reminders(today, setting, last_run_on=last_run_on):
        for person in reminder.people:
            found.setdefault(person, {}).setdefault(reminder.kind, []).append(reminder)
    result = []
    for person, kinds in found.items():
        if not employee_can(person, VIEW_ORDER):
            if missed is not None:
                missed.append(person.display_name)
            continue
        known = employee_sees_supplier(person)
        rows = [(label, [row.text(known) for row in kinds[kind]]) for kind, label in KINDS if kind in kinds]
        title = "，".join(f"{label} {len(texts)} 张" for label, texts in rows)
        body = "\n".join(f"{label}：{'；'.join(texts[:SHOWN])}{f'；等 {len(texts)} 张' if len(texts) > SHOWN else ''}" for label, texts in rows)
        result.append((person, f"采购提醒：{title}", body))
    return sorted(result, key=lambda row: row[0].display_name)


def _send(person, title, body, today):
    key = f"biz-purchasing:{today}:{person.pk}"
    event, created = NotificationEvent.objects.get_or_create(idempotency_key=key, defaults={
        "event_code": BIZ_PURCHASING, "object_type": "business_purchasing.Digest", "object_id": str(person.pk), "rule_version": 0,
        "template_name": BIZ_PURCHASING_NAME, "context": {}, "rendered_title": title, "rendered_body": body,
        "target": {"target_key": "biz-workbench", "route_name": "biz-workbench", "object_id": str(person.pk), "params": {}}})
    if created:
        recipient = NotificationRecipient.objects.create(event=event, employee=person, employee_name=person.display_name, scope=BIZ_PURCHASING)
        # 只发站内；接了钉钉再从这里换渠道
        NotificationDelivery.objects.create(recipient=recipient, channel="IN_APP", idempotency_key=f"{key}:IN_APP", status="ACCEPTED", finished_at=timezone.now())
    return created


@transaction.atomic
def send_today():
    """发今天的，返回发了几个人。同一天再跑，发过的人不会再收到。"""
    setting = BizReminderRule.objects.select_for_update().first()
    if setting is None or not setting.enabled or not enabled():
        return 0
    today = timezone.localdate()
    # 今天已经跑过的，再跑还按跑之前那次算，免得漏掉中间几天
    last = setting.previous_run_on if setting.last_run_on == today else setting.last_run_on
    sent = sum(_send(*row, today) for row in digests(today, setting, last_run_on=last))
    if setting.last_run_on != today:
        setting.previous_run_on, setting.last_run_on = setting.last_run_on, today
        setting.save()
    return sent


def run_if_due():
    """常驻程序每分钟问一次：过了早上九点、今天还没跑过才跑。"""
    now = timezone.localtime()
    setting = BizReminderRule.objects.first()
    if setting and setting.enabled and enabled() and now.time() >= SEND_AT and setting.last_run_on != now.date():
        return send_today()
    return None


def accessible(recipient, user):
    """只有本人，而且现在还能看采购订单，或者还在审批名单里。"""
    return enabled() and recipient.employee.user_id == user.pk and employee_told(recipient.employee)
