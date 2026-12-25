"""后台长任务：活太长时拆成几步慢慢做，关掉页面也接着跑。只查不改。

这里管转后台、停止、排队和领活；怎么一步步做在 ``task_runner.py``。
"""
from datetime import timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import BackgroundTask
from .models import TaskStatus as S
from .prompts import as_material
from .services import wake_worker
from .task_notices import tell_him
from .tool_queries import Found

THREADS = 2  # 全公司同时几个
LEASE = timedelta(seconds=180)
MOST_STEPS = 12
MOST_ATTEMPTS = 5
ACTIVE = (S.QUEUED, S.RUNNING)


# ── 对话里：转到后台 ──


def start(actor, args) -> Found:
    if actor.tester_id is not None:
        raise ValidationError("现在是管理员在用这位员工的身份测试，不能转后台。")
    if actor.turn_id is None:
        raise ValidationError("这里不能转后台。")
    steps = [" ".join(step.split()) for step in args["steps"]]
    try:
        with transaction.atomic():
            BackgroundTask.objects.create(employee=actor.employee, turn_id=actor.turn_id, goal=" ".join(args["goal"].split()),
                                          steps=[{"title": step, "state": "WAITING", "note": ""} for step in steps if step])
            wake_worker()
    except IntegrityError:
        raise ValidationError("他已经有一个后台任务在做，做完或停掉才能再转一个。") from None
    return Found({"started": True, "steps": len(steps), "how": "告诉他：已经转到后台，分几步做，可以先关掉页面，做完会发通知，结果就在这个对话里。不要说已经查好了"})


def stop(task: BackgroundTask) -> None:
    now = timezone.now()
    rows = BackgroundTask.objects.filter(pk=task.pk)
    if not rows.filter(status=S.QUEUED).update(status=S.STOPPED, stop_requested=True, finished_at=now, updated_at=now):
        rows.filter(status=S.RUNNING).update(stop_requested=True, updated_at=now)


def so_far(task: BackgroundTask) -> str:
    """没做完也把已经查到的给他。"""
    done = [f"**{step['title']}**\n\n{step['note']}" for step in task.steps if step["note"]]
    return "没有全部做完，已经查到的：\n\n" + "\n\n".join(done) if done else ""


def told_later(task: BackgroundTask) -> str:
    """下一问告诉模型后来怎样了。结果是当时查的，写明时间。"""
    done = sum(step["state"] == "DONE" for step in task.steps)
    if task.status in ACTIVE:
        return f"还在后台做，{done}/{len(task.steps)} 步做完了"
    when = f"{timezone.localtime(task.finished_at):%m-%d %H:%M} "
    return f"{when}{task.get_status_display()}{f'：{task.error}' if task.error else ''}。" + (f"当时的结果：{as_material(task.answer[:4000])}" if task.answer else "")


# ── 后台程序里：领、做、收尾 ──


@transaction.atomic
def claim(owner: UUID) -> BackgroundTask | None:
    task = BackgroundTask.objects.select_for_update(skip_locked=True, of=("self",)).filter(status=S.QUEUED).select_related("employee", "turn__conversation").first()
    if task is None:
        return None
    now = timezone.now()
    task.status, task.lease_owner, task.lease_expires_at = S.RUNNING, owner, now + LEASE
    task.started_at, task.attempts = task.started_at or now, task.attempts + 1
    task.save(update_fields=["status", "lease_owner", "lease_expires_at", "started_at", "attempts", "updated_at"])
    return task


def take_back(*, left_by_others_than: UUID | None = None) -> int:
    """做它的后台程序没了：放回去排队，接着做。中断太多次就算了，免得一个坏任务反复把后台带倒。"""
    now = timezone.now()
    rows = BackgroundTask.objects.filter(status=S.RUNNING)
    rows = rows.exclude(lease_owner=left_by_others_than) if left_by_others_than else rows.filter(lease_expires_at__lt=now)
    for task in rows.filter(attempts__gte=MOST_ATTEMPTS).select_related("employee", "turn"):
        with transaction.atomic():
            if BackgroundTask.objects.filter(pk=task.pk, status=S.RUNNING, lease_owner=task.lease_owner).update(
                    status=S.FAILED, error="中断了好几次，没有做完。请拆小一点再试。", answer=so_far(task), finished_at=now, updated_at=now, lease_expires_at=None):
                task.status = S.FAILED
                tell_him(task)
    return rows.filter(attempts__lt=MOST_ATTEMPTS).update(status=S.QUEUED, lease_owner=None, lease_expires_at=None, updated_at=now)
