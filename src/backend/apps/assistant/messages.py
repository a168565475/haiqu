"""智能体里的消息：就是 ERP 的站内通知，和铃铛看的是同一份，已读也是同一份。盯的、定时报的、后台做的，标明是谁交代的。"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound

from apps.wecom import notification_selectors as inbox
from apps.wecom.models import NotificationRecipient

from . import lead_notices
from .history import ABOUT
from .library_tools import without_prices
from .models import BackgroundTask, Schedule, Watch, WatchKind, WatchStatus
from .pages import resolve_page
from .prompts import as_material
from .task_notices import NO_CONVERSATION, PREFIX

PAGE = 20
ERP = "ERP"
SOURCES = {Watch._meta.label: ("WATCH", "我帮你盯的"), Schedule._meta.label: ("SCHEDULE", "定时报的"), BackgroundTask._meta.label: ("TASK", "你交代的")}
PAGES = {WatchKind.ARRIVAL: "采购单", WatchKind.RETURN: "外发单"}  # 盯的是什么，就打开哪张单；别的打开生产任务单
BODY_CHARS = 1500
GONE = {"通知内容不可访问", "通知已过期", "通知已停用"}  # 单子删了、改了，或本人现在看不到：列表里留着，不为它跳


def _mine(employee):
    return inbox.inbox_queryset(employee.pk)


def unread(employee):
    return _mine(employee).filter(read_at__isnull=True).exclude(event__status="STALE")


def payload(row: NotificationRecipient, user, snapshots=None) -> dict:
    shown = inbox.recipient_payload(row, user, permission_snapshots={} if snapshots is None else snapshots)
    source, label = SOURCES.get(row.event.object_type, (ERP, "ERP 通知"))
    target = shown["target"] or {}
    opens = source in ("SCHEDULE", "TASK") and target.get("object_id") not in (None, str(NO_CONVERSATION))
    return {**{key: shown[key] for key in ("id", "event_code", "event_name", "body", "created_at", "read_at", "target", "target_accessible")},
            "title": shown["title"].removeprefix(PREFIX), "source": source, "source_label": label, "conversation_id": target["object_id"] if opens else None}


def page(employee, user, number: int) -> dict:
    rows, snapshots = _mine(employee), {}
    start = (number - 1) * PAGE
    return {"data": [payload(row, user, snapshots) for row in rows[start:start + PAGE]], "count": rows.count(), "page": number, "unread": unread(employee).count()}


def since(employee, user, moment) -> dict:
    """这个时刻以后来的、还没看过的。每分钟问一次，所以只查这一小段，不数全部。"""
    snapshots = {}
    rows = [payload(row, user, snapshots) for row in unread(employee).filter(created_at__gt=moment)[:PAGE]]
    return {"data": [row for row in rows if row["title"] not in GONE]}


def find(employee, pk) -> NotificationRecipient:
    row = _mine(employee).filter(pk=pk).first()
    if row is None:
        raise NotFound("这条消息不在了。")
    return row


def _watch(row: NotificationRecipient) -> Watch | None:
    return Watch.objects.select_related("turn").filter(pk=row.event.object_id, employee_id=row.employee_id).first() if row.event.object_type == Watch._meta.label else None


def still_watching(row: NotificationRecipient) -> str | None:
    """快到期的提醒：还在盯，“再盯 30 天”在他当时交代的那段对话里。"""
    watch = _watch(row)
    return str(watch.turn.conversation_id) if watch and watch.status == WatchStatus.ACTIVE and watch.turn else None


def link(row: NotificationRecipient, actor) -> dict | None:
    """盯的那张单在哪一页；本人打不开就没有。ERP 通知有自己的去处，不在这里算。"""
    watch = _watch(row)
    if watch is None:
        return None
    if report := lead_notices.REPORTS.get(watch.kind):
        try:
            title, path = resolve_page(actor, report.page)
            return {"title": title.removeprefix("打开 "), "path": path, "label": report.button}
        except APIException:
            return None
    for name in dict.fromkeys((PAGES.get(watch.kind, "生产任务单"), "生产任务单")):
        try:
            title, path = resolve_page(actor, name, number=watch.task_number)
        except APIException:
            continue
        return {"title": title.removeprefix("打开 "), "path": path, "label": "打开这张单"}
    return None


@transaction.atomic
def mark_read(employee, pk=None) -> None:
    """不给编号就是全部。"""
    rows = NotificationRecipient.objects.filter(employee_id=employee.pk, read_at__isnull=True)
    now = timezone.now()
    (rows if pk is None else rows.filter(pk=pk)).update(read_at=now, updated_at=now)


def quoted(row: NotificationRecipient, user) -> dict:
    """接着这条消息问时，存进那一问里的样子。看不了的消息，正文已经换成“不可访问”。"""
    shown = payload(row, user)
    return {"id": str(row.pk), "title": shown["title"][:200], "body": shown["body"][:BODY_CHARS], "source_label": shown["source_label"], "at": row.created_at.isoformat()}


def about_note(about: dict | None) -> str:
    """贴在他的问题后面给模型看。消息不是他说的话，判断“是不是他说的”时会去掉这一段。"""
    if not about:
        return ""
    at = timezone.localtime(timezone.datetime.fromisoformat(about["at"]))
    text = without_prices(f"{about['title']}\n{about['body']}")
    return f"{ABOUT}他是接着 ERP 发给他的这条消息问的。消息写于 {at:%Y-%m-%d %H:%M}，里面的数可能已经变了，要用先重新查：{as_material(text)}"
