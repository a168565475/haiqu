"""搜索客户、写开发信在后台跑，跑完在 ERP 里报他一声。

借用盯单的那张表和那个后台，但不是他要盯的：不占他的 20 件，不出现在“盯着的事”里；“盯单”关着也照报，跟着办事的那个开关走。
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.outreach import visibility
from apps.outreach.models import CandidateResult, LeadContact, LeadGrade, SearchCandidate, SearchRun, SearchRunStatus, Sequence, VerifyStatus

from .models import Watch, WatchKind, WatchStatus

EVERY, LASTS = timedelta(minutes=2), timedelta(days=2)


@dataclass(frozen=True)
class Report:
    action: str  # 跟着哪个操作开关
    check: Callable[[object, Watch], str]  # 跑完了返回怎么跟他说，没跑完返回空
    page: str  # 点开去哪一页
    button: str
    asked: str  # 通知里说这件事是他什么时候让办的
    late: str  # 等了两天还没跑完


def _found(actor, watch: Watch) -> str:
    runs = list(SearchRun.objects.filter(batch__in=watch.state["batches"]))
    if not runs:
        return f"这次的搜索记录已经删了。{watch.what}"
    if any(run.status in (SearchRunStatus.QUEUED, SearchRunStatus.RUNNING) for run in runs):
        return ""
    failed = sum(run.status == SearchRunStatus.FAILED for run in runs)
    if failed == len(runs):
        return f"客户没有搜成。{watch.what}。原因在“全球猎手”的搜索记录里"
    new, known = (sum((run.counts or {}).get(name, 0) for run in runs) for name in ("CREATED", "DUPLICATE"))
    best = SearchCandidate.objects.filter(run__in=runs, result=CandidateResult.CREATED, company__grade=LeadGrade.A).values("company").distinct().count()
    return "。".join([f"客户搜好了：新找到 {new} 家" + (f"，其中 A 级 {best} 家" if best else ""), watch.what, *([f"另有 {known} 家以前就在名单里"] if known else []), *([f"{failed} 次没有搜成，原因在“全球猎手”的搜索记录里"] if failed else [])])


def _written(actor, watch: Watch) -> str:
    companies = watch.state["companies"]
    contacts = LeadContact.objects.filter(company__in=companies)
    if contacts.filter(generate_status__in=[VerifyStatus.PENDING, VerifyStatus.RUNNING]).exists():
        return ""
    done = visibility.sequences(Sequence.objects.filter(contact__company__in=companies, created_at__gte=watch.created_at), actor).values("contact__company").distinct().count()
    failed = len(companies) - done
    if not done:
        return f"开发信没有写成。{watch.what}。原因在“获客客户列表”里那几家的开发信一栏"
    return f"开发信写好了 {done} 组，等你审核。{watch.what}" + (f"。{failed} 家没有写成，原因在“获客客户列表”里那几家的开发信一栏" if failed else "")


REPORTS: dict[str, Report] = {
    WatchKind.SEARCH: Report("lead-search", _found, "获客客户列表", "看名单", "让我搜的", "等了两天还没有搜完，请到“全球猎手”看看"),
    WatchKind.LETTERS: Report("letters-write", _written, "开发信审核", "去审核", "让我写的", "等了两天还没有写完，请到“获客客户列表”看看"),
}


def kinds(opened) -> list[str]:
    """现在开着的操作里，有哪几种要报。"""
    return [str(kind) for kind, report in REPORTS.items() if report.action in opened]


def conversation(watch: Watch):
    """当时交代这件事的对话；不挂在那一问上，免得回答下面多出一张“盯着”的卡。"""
    from .models import Conversation

    pk = watch.state.get("conversation")
    return pk if pk and Conversation.objects.filter(pk=pk).exists() else None


def _tell_later(actor, proposal, kind: str, what: str, field: str, values: list[str]) -> None:
    now, state = timezone.now(), {field: values, "conversation": str(proposal.turn.conversation_id) if proposal.turn_id else ""}
    with transaction.atomic():
        running = Watch.objects.select_for_update().filter(employee=actor.employee, kind=kind, what=what[:200], status=WatchStatus.ACTIVE).first()
        if running:  # 一样的又办了一次：并在一起报
            running.state = {**state, field: list(dict.fromkeys([*running.state[field], *values]))}
            running.save(update_fields=["state", "updated_at"])
        else:  # 不用提醒“快到期了”
            Watch.objects.create(employee=actor.employee, kind=kind, task_number="", what=what[:200], state=state, next_at=now + EVERY, expires_at=now + LASTS, reminded_at=now)


def tell_when_found(actor, proposal, items) -> None:
    for item in items:
        _tell_later(actor, proposal, WatchKind.SEARCH, item.title, "batches", [item.receipt["result"]["batch"]])


def tell_when_written(actor, proposal, items) -> None:
    names = [item.title for item in items]
    what = f"给 {'、'.join(names[:3])}{f' 等 {len(names)} 家' if len(names) > 3 else ''} 写开发信"
    _tell_later(actor, proposal, WatchKind.LETTERS, what, "companies", [str(item.target_id) for item in items])
