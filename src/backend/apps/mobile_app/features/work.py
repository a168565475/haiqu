"""交给我的事：厂长派给本人、还等他办的。"""
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from apps.workflow.factory_selectors import personal_list

from ..todo import Row


def _mine(request) -> list[dict]:
    return [item for item in personal_list(request)["items"] if item["can_feedback"]]


def my_work_count(request) -> int | None:
    return len(_mine(request)) if settings.FACTORY_WORK_ENABLED else None


def _row(item: dict, today) -> Row:
    due = datetime.fromisoformat(item["due_at"]).date()
    late = (today - due).days
    side = f"超 {late} 天" if late > 0 else "今天到期" if late == 0 else f"{due:%m-%d} 到期"
    return Row(title=item["title"], sub=f"{item['manager']} 安排", side=side, tone="danger" if late > 0 else "")


def my_work_rows(request, limit: int) -> list[Row]:
    today = timezone.localdate()
    return [_row(item, today) for item in _mine(request)[:limit]]
