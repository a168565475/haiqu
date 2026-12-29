"""智能体循环：问模型 → 按它说的去查 → 把结果给它 → 直到它回答。模型只能调查询工具。"""
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal

from apps.ai_gateway.llm.base import LLMError, LLMFile
from apps.ai_gateway.llm.chat import AssistantMessage, ChatCancelled, ChatClient, ChatMessage, ChatRequest, ToolMessage, UserMessage

from . import ask_first, asks, card_claims, conventions, files, own_numbers, page_claims, todos
from .actor import ActorDenied, actor_for
from .grounding import unfounded_denial, unverified
from .action_tools import OUTSIDE
from .files import MARK
from .history import ABOUT, CUT_NOTE, own_words
from .memory import Recall, Said, recall
from .messages import about_note
from .pages import describe_page
from .prompts import LIMIT_NOTE, PROMPT_VERSION, reminder, system_prompt
from .records import Record
from .redactor import Redactor
from .tools import available_tools, blocked_topics, closed_topics, execute_tool, still_able

SLOW = {"search_web": 80.0}  # 一次上网查要一分钟左右，一问最多查成两次：用了它的这一问多给这么多秒，别的不变
PAGE = "open_page"
FORM = "prepare_form"
FINAL_RESERVE = 25.0  # 留给最后作答的时间：剩下不足这么多秒就不再查
# 贴给模型看一次，不留在对话里
ALREADY_TOLD = "\n\n（程序核对：你上一步说的那段话已经给他看了，会接在这一步前面，不要再说一遍。只补还没说过的；没有要补的，就用一句话说页面开好了。）"
NOT_SHOWN = "\n\n（程序核对：页面没有开成，你上一步说的那段话没有给他看。这一步把答案从头完整说一遍，也说明页面没有开成；换个写法能开的先开。）"
NOT_REFUSED = ("\n\n（程序核对：你刚才想回答他没有权限，可是这一问一次都没有查过，他看不了、办不了的几类里也没有这一样。先用手上的工具去查、去办或者去开页面；"
               "工具说没有权限，或者手上确实没有能查这件事的工具，再照实说。不要提这次核对。）")
RECALL_FROM = 5  # 最近几句话里出现的叫法才带上


@dataclass(frozen=True)
class RunLimits:
    rounds: int = 12
    tool_calls: int = 20
    seconds: float = 120.0


@dataclass(frozen=True)
class Step:
    tool: str
    arguments: str
    result: dict
    milliseconds: int
    call_id: str = ""
    round: int = 1
    links: dict[str, str] = field(default_factory=dict)
    records: tuple[Record, ...] = ()
    action: dict | None = None


@dataclass
class RunResult:
    text: str = ""
    stop_reason: str = "answered"  # answered、limit、stopped、denied、model_error
    error: str = ""
    steps: list[Step] = field(default_factory=list)
    rounds: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: Decimal | None = None
    latency_ms: int = 0
    first_text_ms: int | None = None
    unverified: list[str] = field(default_factory=list)
    tools: frozenset[str] = frozenset()  # 这一问他手上有哪些工具，下一步按钮据此给
    messages: tuple[ChatMessage, ...] = ()  # 已遮名，供下一问当历史，不含推理内容


class Stopped(ChatCancelled):
    """员工点了停止，或后台程序要退出。"""


class Observer:
    """循环进行中的回调；后台程序用它边答边存。``text`` 收到的是原始片段，客户名还是代号。"""

    def round_started(self, number: int) -> None: ...

    def text(self, piece: str) -> None: ...

    def step_started(self, tool: str) -> None: ...

    def step_finished(self, step: Step) -> None: ...

    def should_stop(self) -> bool:
        return False


def _with_note(message: ChatMessage, note: str) -> ChatMessage:
    """贴在最后一条后面：第一次是他的问题，查过以后是最后一个查询结果。"""
    return replace(message, text=message.text + note) if isinstance(message, UserMessage) else replace(message, output=message.output + note)


def _arguments(step: Step) -> dict:
    try:
        found = json.loads(step.arguments or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def said_from(mask: Callable[[str], str], history, question: str) -> Said:
    """本人说过的话，和上一次给他看过的。``history``、``question`` 都是换成代号以后的。"""
    starts = [index for index, item in enumerate(history) if isinstance(item, UserMessage)]
    turns = [(own_words(history[start].text), [item.output for item in history[start:end] if isinstance(item, ToolMessage)])
             for start, end in zip(starts, [*starts[1:], len(history)])]
    if (pressed := ask_first.answered(turns, own_words(question))) is not None:
        at, action = pressed  # 是哪几件、上一次列了什么，都按他原来那一问认
        return replace(said_from(mask, history[:starts[at]], history[starts[at]].text), settled=action, outside=_from_outside(history, question))
    words = [own_words(item.text) for item in history if isinstance(item, UserMessage) and item.text != CUT_NOTE]
    shown = next((item.text for item in reversed(history) if isinstance(item, AssistantMessage) and item.text), "")
    listed, picked, offered = _last_time(history)
    return Said(mask, (*words, own_words(question)), shown, listed=listed, chosen_before=picked, offered=offered, outside=_from_outside(history, question))


def _from_outside(history, question: str) -> bool:
    """这一问或前文里有没有外面来的字：接着消息问的、带着附件的、读过文件网页邮件资料库的。

    原文过期了也算：那次的回答里可能还留着里面的话。
    """
    asked_with = [question, *(item.text for item in history if isinstance(item, UserMessage))]
    return any(sign in text for text in asked_with for sign in (ABOUT, MARK)) or any(
        call.name in OUTSIDE for item in history if isinstance(item, AssistantMessage) for call in item.tool_calls)


def _last_time(history) -> tuple[tuple[str, ...], tuple, tuple[str, ...]]:
    """上一次回答的待办卡列了哪几条、选项卡上他点了哪几个、放了哪几件事的选项卡。隔久了工具结果会过期，这里也就没有了。"""
    listed, picked, offered, todo_calls, deeds = (), (), (), set(), set()
    for item in history:
        if isinstance(item, UserMessage):
            listed, picked, offered, todo_calls, deeds = (), (), (), set(), set()  # 只看最近一问的
        elif isinstance(item, AssistantMessage):
            todo_calls |= {call.id for call in item.tool_calls if call.name == "my_todos"}
            deeds |= {call.id for call in item.tool_calls if asks.offers(call.name)}
        else:
            listed = (*listed, *todos.listed_in(item.output)) if item.call_id in todo_calls else listed
            if item.call_id in deeds:
                picked, offered = (*picked, *asks.picked_before(item.output)), (*offered, *asks.offered_before(item.output))
    return listed, picked, offered


class AgentRunner:
    """``client`` 见 ai_gateway 的 ChatClient；``cost`` 按用量算花费。"""

    def __init__(self, client: ChatClient, employee_id, *, redactor: Redactor, limits: RunLimits = RunLimits(),
                 cost: Callable[[int, int, int], Decimal | None] | None = None, task: str = "assistant.chat",
                 tester_id=None, disabled_tools=(), observer: Observer | None = None, turn_id=None, conversation_id=None,
                 attachments=(), role_notes: bool = False, not_here=(), next_steps: bool = False, pick_cards: bool = False):
        self.client, self.employee_id, self.redactor = client, employee_id, redactor
        self.limits, self.cost, self.task = limits, cost, task
        self.tester_id, self.closed, self.observer = tester_id, frozenset(disabled_tools), observer or Observer()
        self.disabled = self.closed | frozenset(not_here)  # not_here：管理员开着，但这种场合不给用的
        self.turn_id, self.conversation_id, self.said = turn_id, conversation_id, None
        self.marks: list[conventions.LowMark] = []
        self.attachments = tuple(attachments)  # 这个对话里上传过的，按编号
        self.role_notes = role_notes  # 带不带本岗位的约定和叫法
        self.next_steps = next_steps  # 回答下面会不会放下一步按钮
        self.pick_cards = pick_cards  # 办事缺一项时放不放选项卡

    def ask(self, question: str, history: tuple[ChatMessage, ...] = (), *, page_path: str = "", attached=(), about: dict | None = None) -> RunResult:
        """``attached`` 是跟着这一问一起发来的文件，``about`` 是他接着哪条消息问的。"""
        started = time.monotonic()
        result, remembered = RunResult(), Recall()
        originals = tuple(LLMFile(file.name, files.RAW_TYPES[file.suffix][0], files.source(file).read_bytes()) for file in attached if file.send_original)
        new: list[ChatMessage] = [UserMessage(self.redactor.mask(question + about_note(about) + files.attachment_note(attached, now=True)), originals)]
        self.said = said_from(self.redactor.mask, history, new[0].text)
        try:
            actor = actor_for(self.employee_id, self.tester_id)
            actor.picks = self.pick_cards
            tools = available_tools(actor, self.disabled)
            result.tools = frozenset(tools)
            if "remember" in tools or self.role_notes:
                remembered = recall(actor, [self.redactor.unmask(text) for text in self.said.words[-RECALL_FROM:]],
                                    remembers="remember" in tools, roles=self.role_notes)
            page = describe_page(actor, page_path) if page_path else ""
            self.said = replace(self.said, page=page, meanings=tuple(meaning for _, meaning in remembered.aliases))
            topics, deeds = blocked_topics(tools, self.disabled), blocked_topics(tools, self.disabled, deeds=True)
            self.marks = conventions.read_rules((*remembered.habits, *remembered.rules))  # 他自己的习惯排在岗位约定前面
            system = self.redactor.mask(system_prompt(
                actor, blocked=topics, undoable=deeds, still=still_able(actor, tools, topics, deeds), closed=closed_topics(self.closed), page=page, recall=remembered,
                tools=tools, next_steps=self.next_steps, pick_cards=self.pick_cards))
            specs, note = tuple(tool.spec for tool in tools.values()), self.redactor.mask(reminder(remembered))
            again, sent_back, told, claimed, walked, filled = "", False, [], False, False, False
            while True:
                self._check_stop()
                elapsed = time.monotonic() - started
                allowed = self.limits.seconds + max((SLOW.get(step.tool, 0) for step in result.steps), default=0)
                stop = (result.rounds >= self.limits.rounds or len(result.steps) >= self.limits.tool_calls
                        or elapsed > allowed - FINAL_RESERVE)
                response = self._ask_model(result, system + (LIMIT_NOTE if stop else ""), (*history, *new[:-1], _with_note(new[-1], note + again)),
                                           () if stop else specs, max(allowed - elapsed, FINAL_RESERVE), started, told)
                again = ""
                if not (stop or response.message.tool_calls or result.steps or sent_back) and unfounded_denial(response.message.text, new[-1].text, topics, deeds):
                    again, sent_back = NOT_REFUSED, True
                    continue
                no_card = not response.message.tool_calls and card_claims.says_ready(response.message.text) and card_claims.nothing_placed(
                    result.steps, [item.output for item in history if isinstance(item, ToolMessage)])
                if no_card and not (stop or claimed):
                    again, claimed = card_claims.ASK_AGAIN, True
                    continue
                no_page = "" if response.message.tool_calls or PAGE not in tools or not page_claims.nothing_opened(
                    result.steps, [call.name for item in history if isinstance(item, AssistantMessage) for call in item.tool_calls]) else page_claims.claimed_page(response.message.text)
                if no_page and not (stop or walked):
                    again, walked = page_claims.ASK_AGAIN, True
                    continue
                no_form = not no_page and not response.message.tool_calls and FORM in tools and page_claims.claimed_form(response.message.text) and page_claims.no_form(
                    result.steps, [call.name for item in history if isinstance(item, AssistantMessage) for call in item.tool_calls])
                if no_form and not (stop or filled):
                    again, filled = page_claims.FORM_AGAIN, True
                    continue
                new.append(response.message)
                if stop or not response.message.tool_calls:
                    result.stop_reason = "limit" if stop else "answered"
                    result.text = self.redactor.unmask("\n\n".join(filter(None, [*told, response.message.text.strip()])))
                    result.text += conventions.left_out(result.text, result.steps) + (f"\n\n{card_claims.NOTE}" if no_card else "") + (f"\n\n{page_claims.NOTE.format(no_page)}" if no_page else "") + (f"\n\n{page_claims.FORM_NOTE}" if no_form else "")
                    if not own_numbers.wanted(question):
                        looked_up = (*(item.output for item in history if isinstance(item, ToolMessage)), *(step.result for step in result.steps))
                        result.text = own_numbers.hide(result.text, own_numbers.titles_in(looked_up))
                    new[-1] = replace(response.message, text=self.redactor.mask(result.text))  # 留给下一问的，和给他看的一样
                    break
                before, calls = len(result.steps), response.message.tool_calls
                for call in calls:
                    self._check_stop()
                    new.append(ToolMessage(call.id, self._run_tool(result, call)))
                if response.message.text.strip() and before and all(call.name == PAGE for call in calls):
                    # 查完了，一边答一边开页面：这就是回答，后面那步它多半不会再说一遍。页面没开成的不留，里面常有“已经打开”
                    opened = [step for step in result.steps[before:] if "error" not in step.result]
                    if len(opened) == len(calls):
                        told.append(response.message.text.strip())
                        again = ALREADY_TOLD
                    else:
                        again = NOT_SHOWN
        except Stopped as exc:
            result.stop_reason = "stopped"
            result.input_tokens += exc.input_tokens
            result.output_tokens += exc.output_tokens
            if exc.cost_usd is not None:
                result.cost_usd = (result.cost_usd or Decimal(0)) + exc.cost_usd
        except ActorDenied as exc:
            result.stop_reason, result.error = "denied", str(exc)
        except LLMError as exc:
            result.stop_reason, result.error = "model_error", exc.code
        result.latency_ms = int((time.monotonic() - started) * 1000)
        result.messages = tuple(AssistantMessage(item.text, item.tool_calls) if isinstance(item, AssistantMessage)
                                else UserMessage(item.text) if isinstance(item, UserMessage) else item
                                for item in (*history, *new))
        if result.text:
            seen = [item.text if isinstance(item, UserMessage) else item.output for item in (*history, *new)
                    if isinstance(item, (UserMessage, ToolMessage))]
            seen += [self.redactor.mask(text) for text in (*remembered.rules, *remembered.habits, *(meaning for _, meaning in remembered.aliases))]
            result.unverified = unverified(self.redactor.mask(result.text), seen)
        return result

    def _check_stop(self):
        if self.observer.should_stop():
            raise Stopped

    def _ask_model(self, result, system, messages, specs, timeout, started, told=()):
        def show(piece: str):
            if result.first_text_ms is None:
                result.first_text_ms = int((time.monotonic() - started) * 1000)
            self.observer.text(piece)
            self._check_stop()

        result.rounds += 1
        self.observer.round_started(result.rounds)
        if told:  # 前面已经说给他看的留着，不能一换步就不见了
            self.observer.text("\n\n".join(told) + "\n\n")
        response = self.client.chat(ChatRequest(
            task=self.task, system=system, messages=messages, tools=specs, prompt_version=PROMPT_VERSION, timeout=timeout,
        ), show)
        result.input_tokens += response.input_tokens
        result.output_tokens += response.output_tokens
        result.cached_tokens += response.cached_tokens
        cost = self.cost(response.input_tokens, response.output_tokens, response.cached_tokens) if self.cost else None
        if cost is not None:
            result.cost_usd = (result.cost_usd or Decimal(0)) + cost
        return response

    def _run_tool(self, result, call) -> str:
        if len(result.steps) >= self.limits.tool_calls:
            return json.dumps({"error": "查询次数已经用完。"}, ensure_ascii=False)
        self.observer.step_started(call.name)
        self._check_stop()  # 等模型的时候可能点了停止，查之前再看一次
        started = time.monotonic()
        # 模型只认得代号，查之前换回真名；结果出去之前再换成代号。
        try:
            arguments = json.dumps(self.redactor.unmask(json.loads(call.arguments or "{}")), ensure_ascii=False)
        except ValueError:
            arguments = call.arguments  # 不是合法 JSON，由工具层报给模型
        outcome = execute_tool(self.employee_id, call.name, arguments, tester_id=self.tester_id, disabled=self.disabled,
                               said=self.said, turn_id=self.turn_id, conversation_id=self.conversation_id, files=self.attachments, picks=self.pick_cards,
                               earlier=[(step.tool, _arguments(step)) for step in result.steps if "error" not in step.result],
                               refused=[step.tool for step in result.steps if "error" in step.result])
        conventions.mark(self.marks, call.name, outcome.result)
        step = Step(call.name, arguments, outcome.result, int((time.monotonic() - started) * 1000),
                    call_id=call.id, round=result.rounds, links=outcome.links, records=outcome.records, action=outcome.action)
        result.steps.append(step)
        self.observer.step_finished(step)
        return json.dumps(self.redactor.mask(outcome.result), ensure_ascii=False, separators=(",", ":"))
