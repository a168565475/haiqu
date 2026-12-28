"""对话的写操作：发问、停止、评价、审核叫法、改设置、清理。网页服务只做这些短事务，真正回答在后台程序里。"""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.db.models import F, Max, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.ai_gateway.models import AIKey, AIModule, LLMCallLog, LLMProvider
from apps.ai_gateway.services import DEEPSEEK_EFFORTS, DEEPSEEK_MODELS, MODELS, REASONING_EFFORTS, LLMConfig, chat_config
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from . import asks, files, ways
from .models import (
    ACTIVE_STATUSES, Alias, AliasStatus, AssistantFile, AssistantSettings, Conversation, DailyUsage, Draft, FileKind, IssueKind, Pick, Step, Turn, TurnStatus,
)

CHANNEL = "assistant_turn"  # PostgreSQL 通知频道：有新问题时叫醒后台程序
QUESTION_CHARS = 2000
CONVERSATION_DAYS = 180
REPORT_DAYS = 14  # 定时报出来的对话
SCHEDULED = "scheduled"  # 这一问不是他问的，是到点报的
RESULT_DAYS = 30
CLOSED = "企业智能体现在关着，请联系管理员。"
INTERRUPTED = "回答到一半中断了，请重新问一次。"
WORKER_DOWN = "智能体的后台程序没有在运行，请过一会儿再问；还不行就联系管理员。"
QUEUE_PATIENCE = timedelta(seconds=60)
WORKER_LOCK = (7421, 1)  # 保证同时只有一个后台程序在跑，也用来判断它还在不在


class LimitReached(PermissionDenied):
    api_error_code = "ASSISTANT_LIMIT_REACHED"


def spending(employee=None) -> Decimal:
    """本人今天，或全公司本月花了多少。公司的数从调用记录算，删了对话也不会变少。"""
    if employee is not None:
        return DailyUsage.objects.filter(employee=employee, day=timezone.localdate()).aggregate(total=Sum("cost_usd"))["total"] or Decimal(0)
    month = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return LLMCallLog.objects.filter(task__startswith="assistant.", created_at__gte=month).aggregate(
        total=Sum("cost_usd"))["total"] or Decimal(0)


def record_usage(employee_id, cost, *, questions: int = 1) -> None:
    day, _ = DailyUsage.objects.get_or_create(employee_id=employee_id, day=timezone.localdate())
    DailyUsage.objects.filter(pk=day.pk).update(questions=F("questions") + questions, cost_usd=F("cost_usd") + (cost or 0), updated_at=timezone.now())


def worker_alive() -> bool:
    """后台程序跑着的时候一直拿着这把锁。"""
    with connection.cursor() as cursor:
        cursor.execute("""SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted AND classid = %s AND objid = %s
            AND objsubid = 2 AND database = (SELECT oid FROM pg_database WHERE datname = current_database()))""", WORKER_LOCK)
        return cursor.fetchone()[0]


def settle(turn: Turn) -> bool:
    """后台程序没了的时候由网页这边收尾，不能让页面一直转圈。返回有没有改动。"""
    now = timezone.now()
    rows = Turn.objects.filter(pk=turn.pk)
    if turn.status == TurnStatus.RUNNING and turn.lease_expires_at and turn.lease_expires_at < now:
        return bool(rows.filter(status=TurnStatus.RUNNING, lease_expires_at__lt=now).update(
            status=TurnStatus.INTERRUPTED, error=INTERRUPTED, finished_at=now, updated_at=now))
    if turn.status == TurnStatus.QUEUED and turn.created_at < now - QUEUE_PATIENCE and not worker_alive():
        return bool(rows.filter(status=TurnStatus.QUEUED).update(
            status=TurnStatus.FAILED, error=WORKER_DOWN, finished_at=now, updated_at=now))
    return False


def limit_problem(config: AssistantSettings, employee) -> str:
    if spending() >= config.monthly_limit_usd:
        return "本月全公司的 AI 额度用完了，请联系管理员。"
    if spending(employee) >= config.daily_limit_usd:
        return "你今天的 AI 额度用完了，明天再问，或请管理员调高。"
    return ""


def own_conversations(employee, tester=None):
    """本人的对话；管理员切换成某员工时，只有自己以这个身份问过的测试对话。"""
    return Conversation.objects.filter(employee=employee, tested_by=tester)


def wake_worker() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_notify(%s, '')", [CHANNEL])  # 事务提交后才送出


@transaction.atomic
def ask(*, employee, question: str, conversation_id=None, page_path: str = "", tester=None, file_ids=(), about: dict | None = None) -> Turn:
    question = question.strip()
    if not question:
        raise ValidationError({"question": "请输入问题。"})
    if len(question) > QUESTION_CHARS:
        raise ValidationError({"question": f"问题太长，请控制在 {QUESTION_CHARS} 字以内。"})
    config = AssistantSettings.load()
    if not config.enabled:
        raise PermissionDenied(CLOSED)
    problem = limit_problem(config, employee)
    if problem:
        raise LimitReached(problem)
    if not worker_alive():
        raise Conflict(WORKER_DOWN)
    now = timezone.now()
    if conversation_id is None:
        conversation = Conversation.objects.create(employee=employee, tested_by=tester, title=" ".join((about["title"] if about else question).split())[:30], last_turn_at=now)
    else:
        conversation = own_conversations(employee, tester).select_for_update().filter(pk=conversation_id).first()
        if conversation is None:
            raise ValidationError({"conversation_id": "这个对话不存在或已删除，请新建对话。"})
        for turn in conversation.turns.filter(status__in=ACTIVE_STATUSES):
            settle(turn)
        conversation.last_turn_at = now
        conversation.save(update_fields=["last_turn_at", "updated_at"])
    number = (conversation.turns.aggregate(last=Max("number"))["last"] or 0) + 1
    try:
        with transaction.atomic():
            turn = Turn.objects.create(conversation=conversation, number=number, question=question, page_path=page_path[:300], about=about)
    except IntegrityError:
        raise Conflict("上一问还没答完，请等它答完，或先停止。") from None
    asks.void(conversation.pk)  # 打字的算数，还等着他选的那张作废
    if file_ids:
        _attach(turn, file_ids, employee=employee, tester=tester, config=config)
    wake_worker()
    return turn


def _attach(turn: Turn, file_ids, *, employee, tester, config) -> None:
    ids = list(dict.fromkeys(file_ids))
    if len(ids) > files.MAX_PER_QUESTION:
        raise ValidationError({"file_ids": f"一次最多带 {files.MAX_PER_QUESTION} 个文件。"})
    rows = {row.pk: row for row in AssistantFile.objects.select_for_update().filter(
        pk__in=ids, employee=employee, tested_by=tester, kind=FileKind.UPLOAD, turn=None, expires_at__gt=timezone.now())}
    if len(rows) < len(ids):
        raise ValidationError({"file_ids": "有附件不存在，或已经发过，请重新上传。"})
    if "read_file" in config.disabled_tools or (not files.reads_originals(config) and any(row.send_original for row in rows.values())):
        raise ValidationError({"file_ids": "管理员没有开放这类文件。"})
    last = turn.conversation.files.aggregate(last=Max("number"))["last"] or 0
    for number, pk in enumerate(ids, last + 1):
        AssistantFile.objects.filter(pk=pk).update(conversation=turn.conversation, turn=turn, number=number, updated_at=timezone.now())


@transaction.atomic
def pressed(turn: Turn, key: str) -> None:
    """记下点了哪个下一步按钮。"""
    row = Turn.objects.select_for_update().get(pk=turn.pk)
    for button in row.followups or []:
        if button["key"] == key and not button["used_at"]:
            button["used_at"] = timezone.now().isoformat()
    row.save(update_fields=["followups", "updated_at"])


@transaction.atomic
def stop(turn: Turn) -> Turn:
    turn = Turn.objects.select_for_update().get(pk=turn.pk)
    if turn.status == TurnStatus.QUEUED:
        turn.status, turn.finished_at, turn.stop_reason = TurnStatus.STOPPED, timezone.now(), "stopped"
    elif turn.status == TurnStatus.RUNNING:
        turn.stop_requested = True
    turn.save(update_fields=["status", "finished_at", "stop_reason", "stop_requested", "updated_at"])
    return turn


@transaction.atomic
def report(turn: Turn, *, wrong: bool, note: str = "") -> Turn:
    """点“答得不对”：这一问从此能被管理员看到。再点一次取消，管理员就看不到了。"""
    turn = Turn.objects.select_for_update().get(pk=turn.pk)
    if turn.status in ACTIVE_STATUSES:
        raise Conflict("这一问还没答完。")
    turn.reported_at = (turn.reported_at or timezone.now()) if wrong else None
    turn.report_note = note.strip()[:500] if wrong else ""
    if wrong:
        turn.useful_at = None
    else:
        turn.issue_kind, turn.issue_note, turn.issue_closed_at, turn.issue_closed_by = "", "", None, None
    turn.save()
    return turn


@transaction.atomic
def mark_useful(turn: Turn, *, useful: bool) -> None:
    """点“有用”：这一问的问法去掉名字和单号以后，可以给管理员当例子。再点一次取消。标过“答得不对”的跟着取消。"""
    if not ways.is_on():
        raise PermissionDenied("管理员没有开放这个功能。")
    if turn.status in ACTIVE_STATUSES:
        raise Conflict("这一问还没答完。")
    if useful and turn.reported_at:
        report(turn, wrong=False)
    Turn.objects.filter(pk=turn.pk).update(useful_at=timezone.now() if useful else None, updated_at=timezone.now())


@transaction.atomic
def classify_issue(turn: Turn, *, kind: str, note: str, closed: bool, employee) -> Turn:
    turn = Turn.objects.select_for_update().get(pk=turn.pk, reported_at__isnull=False)
    if kind and kind not in IssueKind.values:
        raise ValidationError({"issue_kind": "类别不对。"})
    if closed and not kind:
        raise ValidationError({"issue_kind": "处理完要先选类别。"})
    turn.issue_kind, turn.issue_note = kind, note.strip()[:500]
    turn.issue_closed_at = (turn.issue_closed_at or timezone.now()) if closed else None
    turn.issue_closed_by = (turn.issue_closed_by or employee) if closed else None
    turn.save()
    return turn


@transaction.atomic
def delete_conversation(conversation: Conversation) -> None:
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    for turn in conversation.turns.filter(status=TurnStatus.RUNNING):
        settle(turn)
    if conversation.turns.filter(status=TurnStatus.RUNNING).exists():
        raise Conflict("正在回答，请先停止再删除。")
    files.remove(list(conversation.files.all()))
    conversation.delete()


@transaction.atomic
def propose_alias(alias: Alias, *, on: bool) -> Alias:
    """本人提议全厂用；只有这时管理员才看得到。审核前可以撤回。"""
    alias = Alias.objects.select_for_update().get(pk=alias.pk)
    if alias.status == AliasStatus.APPROVED:
        raise Conflict("这条已经全厂可用了。")
    alias.status = AliasStatus.PROPOSED if on else AliasStatus.PRIVATE
    alias.reviewed_by = alias.reviewed_at = None
    alias.save()
    return alias


def check_alias(phrase: str, meaning: str) -> tuple[str, str]:
    """给别人也用的叫法：内容要过关，还不能带客户名。"""
    from .memory import MIN_PHRASE, check_content, plain
    from .redactor import Redactor

    phrase, meaning = " ".join(phrase.split()), " ".join(meaning.split())
    if len(plain(phrase)) < MIN_PHRASE or not meaning or plain(phrase) == plain(meaning):
        raise ValidationError("要有叫法（至少两个字）和它在 ERP 里的名称，两个不能一样。")
    mask = Redactor.from_database().mask
    check_content(f"{phrase} {meaning}", mask)
    if "客户#" in mask(f"{phrase} {meaning}"):
        raise ValidationError("里面有客户名，不能给别人用：看不到这个客户的人会因此看到名字。")
    return phrase, meaning


def _company_text(phrase: str, meaning: str, *, but=None) -> tuple[str, str]:
    phrase, meaning = check_alias(phrase, meaning)
    same = Alias.objects.filter(status=AliasStatus.APPROVED, phrase__iexact=phrase).exclude(pk=but).first()
    if same:
        raise Conflict(f"已经有全厂叫法“{same}”，请直接改那一条。")
    return phrase, meaning


def _audit_alias(alias: Alias, action: str, before, *, employee, request) -> None:
    after = None if action == "DELETED" else {"alias": str(alias), "status": alias.status}
    write_audit_log(object_type="ASSISTANT_ALIAS", object_id=alias.pk, action=action, actor_employee=employee, request=request,
                    before_data=before, after_data=after)


@transaction.atomic
def save_company_alias(*, phrase: str, meaning: str, employee, alias: Alias | None = None, request=None) -> Alias:
    """新增、修改全厂叫法，或通过员工提议的那一条（通过时可以顺手改文字）。"""
    before = None
    if alias is not None:
        alias = Alias.objects.select_for_update().get(pk=alias.pk)
        before = {"alias": str(alias), "status": alias.status}
    phrase, meaning = _company_text(phrase, meaning, but=alias and alias.pk)
    action = "CREATED" if alias is None else "UPDATED" if alias.status == AliasStatus.APPROVED else "APPROVED"
    alias = alias or Alias(employee=employee)
    alias.phrase, alias.meaning, alias.status = phrase, meaning, AliasStatus.APPROVED
    alias.reviewed_by, alias.reviewed_at = employee, timezone.now()
    alias.save()
    _audit_alias(alias, action, before, employee=employee, request=request)
    return alias


@transaction.atomic
def reject_alias(alias: Alias, *, employee, request=None) -> Alias:
    alias = Alias.objects.select_for_update().get(pk=alias.pk)
    if alias.status != AliasStatus.PROPOSED:
        raise Conflict("这条已经处理过了，请刷新。")
    before = {"alias": str(alias), "status": alias.status}
    alias.status, alias.reviewed_by, alias.reviewed_at = AliasStatus.REJECTED, employee, timezone.now()
    alias.save()
    _audit_alias(alias, "REJECTED", before, employee=employee, request=request)
    return alias


@transaction.atomic
def delete_company_alias(alias: Alias, *, employee, request=None) -> None:
    _audit_alias(alias, "DELETED", {"alias": str(alias), "status": alias.status}, employee=employee, request=request)
    alias.delete()


SETTING_FIELDS = ("enabled", "provider", "model_name", "reasoning_effort", "own_connection", "llm_base_url", "deepseek_model", "deepseek_effort", "disabled_tools", "raw_files_enabled", "role_notes_enabled", "enabled_actions", "daily_limit_usd", "monthly_limit_usd")


def model_config(config: AssistantSettings, only_key: AIKey | None = None) -> LLMConfig:
    """智能体这一问用哪个型号、哪个 Key。单独设置后只用自己的，不够用也不去用获客的；单独测一个 Key 时，用它那一家的设置。"""
    if (only_key.provider if only_key is not None else config.provider) == LLMProvider.DEEPSEEK:
        return chat_config(model=config.deepseek_model, reasoning_effort=config.deepseek_effort, only_key=only_key)
    own = config.own_connection or only_key is not None  # 单独测自己的 Key 时，用自己的地址
    return chat_config(model=config.model_name, reasoning_effort=config.reasoning_effort, only_key=only_key,
                       own_base_url=config.llm_base_url if own else None)


def own_keys(config: AssistantSettings):
    """现在靠哪些 Key 干活；沿用获客的时是空的。"""
    keys = AIKey.objects.filter(module=AIModule.ASSISTANT, is_active=True, provider=config.provider)
    return keys if config.provider == LLMProvider.DEEPSEEK or config.own_connection else keys.none()


def log_key(key: AIKey, action: str, *, employee, request=None, before: dict | None = None) -> None:
    """Key 的操作日志：只记名字、尾号和启用没启用，不记 Key。"""
    write_audit_log(object_type="ASSISTANT_AI_KEY", object_id=key.pk, action=action, actor_employee=employee, request=request,
                    before_data=before, after_data=None if action == "DELETED" else key_summary(key))


def keep_one_key(key: AIKey) -> None:
    """正靠它干活的最后一个 Key 不能删、不能停：一停全公司每一问都答不了。"""
    config = AssistantSettings.objects.select_for_update().get(pk=AssistantSettings.load().pk)  # 和“改成单独设置”排队，不会两边同时过
    if set(own_keys(config).values_list("pk", flat=True)) == {key.pk}:
        way_out = "换回 OpenAI" if config.provider == LLMProvider.DEEPSEEK else "改回“沿用获客的”"
        raise ValidationError({"detail": f"这是企业智能体最后一个在用的 Key，删掉或停用后谁都用不了。请先添加一个，或者{way_out}并保存。"})


def key_summary(key: AIKey) -> dict:
    return {"name": key.name, "provider": key.provider, "hint": key.api_key_hint, "is_active": key.is_active, "priority": key.priority}


@transaction.atomic
def update_settings(*, data: dict, employee, request=None) -> AssistantSettings:
    from .actions import ACTIONS
    from .features import FEATURES
    from .tools import TOOLS

    config = AssistantSettings.objects.select_for_update().get(pk=AssistantSettings.load().pk)
    if "model_name" in data and data["model_name"] not in MODELS:
        raise ValidationError({"model_name": "请从列表里选型号。"})
    if data.get("deepseek_model", config.deepseek_model) not in DEEPSEEK_MODELS:
        raise ValidationError({"deepseek_model": "请从列表里选型号。"})
    if data.get("deepseek_effort", config.deepseek_effort) not in DEEPSEEK_EFFORTS:
        raise ValidationError({"deepseek_effort": "思考强度不对。"})
    if data.get("reasoning_effort") and data["reasoning_effort"] not in REASONING_EFFORTS:
        raise ValidationError({"reasoning_effort": "推理强度不对。"})
    switchable = {name for name, tool in TOOLS.items() if tool.topic and not tool.actions} | FEATURES.keys()
    if set(data.get("disabled_tools", ())) - switchable:
        raise ValidationError({"disabled_tools": "有不认识的查询。"})
    if set(data.get("enabled_actions", ())) - ACTIONS.keys():
        raise ValidationError({"enabled_actions": "有不认识的操作。"})
    before = {name: getattr(config, name) for name in SETTING_FIELDS}
    for name in SETTING_FIELDS:
        if name in data:
            setattr(config, name, data[name])
    moved = (config.provider, config.own_connection) != (before["provider"], before["own_connection"])
    if moved and config.provider == LLMProvider.DEEPSEEK and not own_keys(config).exists():
        raise ValidationError({"provider": "还没有 DeepSeek 的 Key。请先添加一个，再换成 DeepSeek。"})
    if moved and config.provider == LLMProvider.OPENAI and config.own_connection and not own_keys(config).exists():
        raise ValidationError({"own_connection": "企业智能体还没有自己的 OpenAI Key。请先添加一个，再改成单独设置。"})
    config.updated_by_employee = employee
    config.save()
    after = {name: getattr(config, name) for name in SETTING_FIELDS}
    if before != after:
        write_audit_log(object_type="ASSISTANT_SETTINGS", object_id=config.pk, action="UPDATED", actor_employee=employee, request=request,
                        before_data={k: str(v) for k, v in before.items()}, after_data={k: str(v) for k, v in after.items()})
        wake_worker()
    return config


def clean_up(now=None) -> None:
    """结果原文保留 30 天，对话保留 180 天；定时报的，他没有接着问过的，14 天。"""
    now = now or timezone.now()
    Step.objects.filter(created_at__lt=now - timedelta(days=RESULT_DAYS), result__isnull=False).update(result=None)
    Pick.objects.filter(created_at__lt=now - timedelta(days=RESULT_DAYS)).exclude(fields=[]).update(fields=[], given={}, chosen=[])
    Conversation.objects.filter(last_turn_at__lt=now - timedelta(days=CONVERSATION_DAYS)).exclude(turns__status__in=ACTIVE_STATUSES).exclude(
        turns__tasks__status__in=["QUEUED", "RUNNING"]).delete()
    Conversation.objects.filter(last_turn_at__lt=now - timedelta(days=REPORT_DAYS), turns__stop_reason=SCHEDULED).exclude(turns__number__gt=1).delete()
    Draft.objects.filter(expires_at__lt=now).exclude(content={}).update(content={})
    ways.clean_up(now)
    files.clean_up(now)  # 放最后：上面删掉的对话，它们的文件也在这里从磁盘上清掉
