"""智能体循环：问模型 → 按它说的去查 → 把结果给它 → 直到它回答。模型只能调查询工具。"""
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal

from apps.ai_gateway.llm.base import LLMError, LLMFile
from apps.ai_gateway.llm.chat import AssistantMessage, ChatCancelled, ChatClient, ChatMessage, ChatRequest, ToolMessage, UserMessage

from . import files, todos
from .actor import ActorDenied, actor_for
from .grounding import unverified
from .history import CUT_NOTE
from .memory import Recall, Said, recall
from .pages import describe_page
from .prompts import LIMIT_NOTE, PROMPT_VERSION, reminder, system_prompt
from .records import Record
from .redactor import Redactor
from .tools import available_tools, blocked_topics, closed_topics, execute_tool

SLOW = {"search_web": 80.0}  # 一次上网查要一分钟左右，一问最多查成两次：用了它的这一问多给这么多秒，别的不变
FINAL_RESERVE = 25.0  # 留给最后作答的时间：剩下不足这么多秒就不再查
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


class AgentRunner:
    """``client`` 见 ai_gateway 的 ChatClient；``cost`` 按用量算花费。"""

    def __init__(self, client: ChatClient, employee_id, *, redactor: Redactor, limits: RunLimits = RunLimits(),
                 cost: Callable[[int, int, int], Decimal | None] | None = None, task: str = "assistant.chat",
                 tester_id=None, disabled_tools=(), observer: Observer | None = None, turn_id=None, conversation_id=None,
                 attachments=(), role_notes: bool = False, not_here=()):
        self.client, self.employee_id, self.redactor = client, employee_id, redactor
        self.limits, self.cost, self.task = limits, cost, task
        self.tester_id, self.closed, self.observer = tester_id, frozenset(disabled_tools), observer or Observer()
        self.disabled = self.closed | frozenset(not_here)  # not_here：管理员开着，但这种场合不给用的
        self.turn_id, self.conversation_id, self.said = turn_id, conversation_id, None
        self.attachments = tuple(attachments)  # 这个对话里上传过的，按编号
        self.role_notes = role_notes  # 带不带本岗位的约定和叫法

    def ask(self, question: str, history: tuple[ChatMessage, ...] = (), *, page_path: str = "", attached=()) -> RunResult:
        """``attached`` 是跟着这一问一起发来的文件。"""
        started = time.monotonic()
        result, remembered = RunResult(), Recall()
        originals = tuple(LLMFile(file.name, files.RAW_TYPES[file.suffix][0], files.source(file).read_bytes()) for file in attached if file.send_original)
        new: list[ChatMessage] = [UserMessage(self.redactor.mask(question + files.attachment_note(attached, now=True)), originals)]
        self.said = self._said(history, new[0].text)
        try:
            actor = actor_for(self.employee_id, self.tester_id)
            tools = available_tools(actor, self.disabled)
            if "remember" in tools or self.role_notes:
                remembered = recall(actor, [self.redactor.unmask(text) for text in self.said.words[-RECALL_FROM:]],
                                    remembers="remember" in tools, roles=self.role_notes)
            page = describe_page(actor, page_path) if page_path else ""
            self.said = replace(self.said, page=page, meanings=tuple(meaning for _, meaning in remembered.aliases))
            system = self.redactor.mask(system_prompt(
                actor, blocked=blocked_topics(tools, self.disabled), closed=closed_topics(self.closed), page=page, recall=remembered,
                tools=tools))
            specs, note = tuple(tool.spec for tool in tools.values()), self.redactor.mask(reminder(remembered))
            while True:
                self._check_stop()
                elapsed = time.monotonic() - started
                allowed = self.limits.seconds + max((SLOW.get(step.tool, 0) for step in result.steps), default=0)
                stop = (result.rounds >= self.limits.rounds or len(result.steps) >= self.limits.tool_calls
                        or elapsed > allowed - FINAL_RESERVE)
                response = self._ask_model(result, system + (LIMIT_NOTE if stop else ""), (*history, *new[:-1], _with_note(new[-1], note)),
                                           () if stop else specs, max(allowed - elapsed, FINAL_RESERVE), started)
                new.append(response.message)
                if stop or not response.message.tool_calls:
                    result.stop_reason = "limit" if stop else "answered"
                    result.text = self.redactor.unmask(response.message.text).strip()
                    break
                for call in response.message.tool_calls:
                    self._check_stop()
                    new.append(ToolMessage(call.id, self._run_tool(result, call)))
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

    def _said(self, history, question: str) -> Said:
        words = [item.text.split(files.MARK)[0] for item in history if isinstance(item, UserMessage) and item.text != CUT_NOTE]
        shown = next((item.text for item in reversed(history) if isinstance(item, AssistantMessage) and item.text), "")
        return Said(self.redactor.mask, (*words, question.split(files.MARK)[0]), shown, listed=self._listed(history))

    @staticmethod
    def _listed(history) -> tuple[str, ...]:
        """上一次回答的待办卡列了哪几条。隔久了工具结果会过期，这里也就没有了。"""
        listed, todo_calls = (), set()
        for item in history:
            if isinstance(item, UserMessage):
                listed, todo_calls = (), set()  # 只看最近一问的
            elif isinstance(item, AssistantMessage):
                todo_calls |= {call.id for call in item.tool_calls if call.name == "my_todos"}
            elif item.call_id in todo_calls:
                listed = (*listed, *todos.listed_in(item.output))
        return listed

    def _check_stop(self):
        if self.observer.should_stop():
            raise Stopped

    def _ask_model(self, result, system, messages, specs, timeout, started):
        def show(piece: str):
            if result.first_text_ms is None:
                result.first_text_ms = int((time.monotonic() - started) * 1000)
            self.observer.text(piece)
            self._check_stop()

        result.rounds += 1
        self.observer.round_started(result.rounds)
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
                               said=self.said, turn_id=self.turn_id, conversation_id=self.conversation_id, files=self.attachments,
                               earlier=[(step.tool, _arguments(step)) for step in result.steps if "error" not in step.result],
                               refused=[step.tool for step in result.steps if "error" in step.result])
        step = Step(call.name, arguments, outcome.result, int((time.monotonic() - started) * 1000),
                    call_id=call.id, round=result.rounds, links=outcome.links, records=outcome.records, action=outcome.action)
        result.steps.append(step)
        self.observer.step_finished(step)
        return json.dumps(self.redactor.mask(outcome.result), ensure_ascii=False, separators=(",", ":"))
