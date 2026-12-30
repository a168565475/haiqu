"""工价审批：轮得到谁批、等着几份，都是工价方案那一套，这里只拼成手机要的样子。"""
from datetime import date

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.workshop_reporting.approval_cards import approval_inbox, takes_turns, waiting_schemes
from apps.workshop_reporting.models import WageSchemeAction, WageSchemeEvent

from .. import todo
from ..todo import Row


DECIDED = {WageSchemeAction.FORWARDED, WageSchemeAction.APPROVED, WageSchemeAction.RETURNED}


def waiting_count(request) -> int | None:
    return waiting_schemes(request).count() if takes_turns(request) else None


def waiting_rows(request, limit: int) -> list[Row]:
    return [Row(title=row["product_name"], soft=row["workshop_name"], number=row["task_number"],
                sub=f"{row['submitted_by']} {date.fromisoformat(row['submitted_on']):%m-%d}", side="等你批", tone="action",
                target={"kind": "wage", "id": row["id"]}) for row in approval_inbox(request, limit)["rows"]]


@receiver(post_save, sender=WageSchemeEvent, dispatch_uid="mobile_app.wages")
def count_again(sender, instance, created, **kwargs):
    """他批准、退回了一份，在哪里点的都算：手机上的数字当场就减。手机的缓存坏了不碍着批工价。"""
    if created and instance.action in DECIDED:
        user_id = instance.actor_employee.user_id
        transaction.on_commit(lambda: todo.forget(user_id), robust=True)
