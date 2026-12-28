"""接着聊：把以前的问答组装给模型。旧数据不当新数据用，太长就丢掉较早的。"""
import json
from datetime import date, timedelta

from django.utils import timezone

from apps.ai_gateway.llm.chat import AssistantMessage, ChatMessage, ToolCall, ToolMessage, UserMessage

from . import asks, proposals, tasks, watches
from .files import MARK, attachment_note
from .forms import told_later
from .models import Conversation, FileKind, Turn, TurnStatus
from .redactor import Redactor

FRESH = timedelta(minutes=30)  # 工具结果超过这么久就不再给模型看原文，要用得重查
MAX_CHARS = 60_000  # 历史一共最多带这么多字，约 4 万 token
MAX_TURNS = 30
EXPIRED = "这是以前查的，已经过期，内容不再列出。要用请重新查。"
ABOUT = "\n\n[接着这条消息]\n"  # 和问题分开，同附件的 MARK
ASKED_ON = "\n\n[这一问不是今天问的]\n"
CUT_NOTE = "（更早的对话没有列在这里。用户提到以前问过的内容时，用 search_history 翻查。）"


def own_words(text: str) -> str:
    """一问里他自己说的那部分：不算附件，不算他接着问的那条消息，也不算程序注的哪天问的。"""
    return text.split(ABOUT)[0].split(MARK)[0].split(ASKED_ON)[0]


def asked_on(day: date, today: date) -> str:
    """不是今天问的注上日期，不然它把昨天那句当成刚才问的，“昨天问的那种”就找不到了。"""
    days = (today - day).days
    return f"{ASKED_ON}{day.month} 月 {day.day} 日（{ {1: '昨天', 2: '前天'}.get(days, f'{days} 天前')}）" if days > 0 else ""


def _turn_messages(turn: Turn, redactor: Redactor, now) -> list[ChatMessage]:
    from .messages import about_note  # 消息里要用到这里的记号，放在里面免得互相导入

    fresh = turn.finished_at is not None and now - turn.finished_at < FRESH
    uploads = [file for file in turn.files.all() if file.kind == FileKind.UPLOAD]
    messages: list[ChatMessage] = [UserMessage(redactor.mask(turn.question + about_note(turn.about) + attachment_note(uploads, now=False)
                                                                 + asked_on(timezone.localdate(turn.created_at), timezone.localdate(now))))]
    steps, drafts, jobs, watched = list(turn.steps.all()), iter(turn.drafts.all()), iter(turn.tasks.all()), iter(turn.watches.all())
    picks = iter([pick for pick in turn.picks.all() if pick.after_id is None])
    by_pick = {pick.proposal_id for pick in turn.picks.all()}
    cards = iter([card for card in turn.proposals.all() if card.reverses_id is None and card.pk not in by_pick])
    for number in dict.fromkeys(step.round for step in steps):
        group = [step for step in steps if step.round == number]
        messages.append(AssistantMessage(tool_calls=tuple(ToolCall(s.call_id, s.tool, redactor.mask(s.arguments)) for s in group)))
        for step in group:
            # “记住了”“导出了”不是会过期的数据；写成过期，它会以为没做成，再做一遍。
            keep = (fresh or step.tool in {"remember", "export_excel", "prepare_form", "start_task"} or _is_action(step.tool)) and step.result is not None
            result = step.result if keep else {"error": EXPIRED}
            picking = step.succeeded and asks.made_pick(step.result)
            made = step.succeeded and not picking  # 放的是选项卡，表、盯单都还没有
            draft = next(drafts, None) if step.tool == "prepare_form" and made else None
            if draft is not None:
                result = {**result, "later": told_later(draft)}
            job = next(jobs, None) if step.tool == "start_task" and step.succeeded else None
            if job is not None:
                result = {**result, "later": tasks.told_later(job)}
            watch = next(watched, None) if step.tool == "watch" and made and '"START"' in step.arguments else None
            if watch is not None:
                result = {**result, "later": watches.told_later(watch)}
            card = next(cards, None) if step.succeeded and _made_card(step) else None
            if card is not None:
                result = {**result, "later": "；".join(proposals.told_later(row) for row in [card, *_reversals(turn, card)])}
            pick = next(picks, None) if picking else None
            if pick is not None:
                result = {**step.result, "later": asks.told_later(pick), **({"picked": found} if (found := asks.picked(pick)) and fresh else {})}
            messages.append(ToolMessage(step.call_id, json.dumps(redactor.mask(result), ensure_ascii=False, separators=(",", ":"))))
    messages.append(AssistantMessage(redactor.mask(turn.answer or "（没有答完）")))
    return messages


def _is_action(name: str) -> bool:
    from .tools import TOOLS

    return name in TOOLS and TOOLS[name].makes_card and bool(TOOLS[name].actions)


def _made_card(step) -> bool:
    """结果原文 30 天后清空，清空以后办事的工具照旧算有卡。"""
    return proposals.made_card(step.result) if step.result is not None else _is_action(step.tool)


def _reversals(turn: Turn, card) -> list:
    """撤回它的卡，再撤回撤回的，按先后。"""
    rows = [row for row in turn.proposals.all() if row.reverses_id == card.pk]
    return [later for row in rows for later in (row, *_reversals(turn, row))]


def _size(messages) -> int:
    return sum(len(getattr(item, "text", "")) + len(getattr(item, "output", ""))
               + sum(len(call.arguments) for call in getattr(item, "tool_calls", ())) for item in messages)


def build_history(conversation: Conversation, before: Turn, redactor: Redactor) -> tuple[ChatMessage, ...]:
    now = timezone.now()
    turns = conversation.turns.filter(number__lt=before.number).exclude(
        status__in=[TurnStatus.QUEUED, TurnStatus.RUNNING]).order_by("-number").prefetch_related("steps", "files", "drafts", "tasks", "watches", "proposals__items", "picks__proposal__items", "picks__later")
    kept: list[list[ChatMessage]] = []
    used, cut = 0, turns.count() > MAX_TURNS
    for turn in turns[:MAX_TURNS]:
        messages = _turn_messages(turn, redactor, now)
        if used + _size(messages) > MAX_CHARS:
            # 先只留问和答，还放不下就到此为止。
            messages = [messages[0], messages[-1]]
            if used + _size(messages) > MAX_CHARS:
                cut = True
                break
        used += _size(messages)
        kept.append(messages)
    history = [message for messages in reversed(kept) for message in messages]
    return tuple([UserMessage(CUT_NOTE), *history] if cut and history else history)
