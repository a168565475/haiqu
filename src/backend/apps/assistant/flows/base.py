"""流程的共用部分。每个流程是一段只读程序：按本人权限查，返回发现了什么、建议做什么。"""
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from ..records import Record

MOST_ADVICE = 20  # 一次最多给几条建议，和一张确认卡能放的一样多
# 流程要用到的查询。管理员单独关掉的，流程也不能查出来
NAMES = {"find_tasks": "生产任务", "delivery_risks": "交期风险", "purchase_arrivals": "采购到货", "purchase_needs": "没下单的料", "outsourcing_status": "外发"}


def is_open(actor, query: str) -> bool:
    return query not in actor.disabled


def closed_note(*queries: str) -> str:
    return f"管理员没有开放{'、'.join(NAMES[query] for query in queries)}的查询，这部分没有查，要告诉他。"


@dataclass(frozen=True)
class Advice:
    """一条建议。写了 ``assignee_id`` 的可以派给他，厂长勾了才派；没有的只是一句话。"""

    text: str
    task_number: str = ""
    assignee_id: str = ""  # 开这张单的人
    buy: bool = False  # 要去开采购单


@dataclass
class Check:
    summary: str  # 几张单、几样，由程序数好，模型照抄
    rows: list[dict]
    advice: list[Advice] = field(default_factory=list)
    extra: dict = field(default_factory=dict)  # 另外归好的数，例如每家供应商晚了几笔
    warnings: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)
    records: list[Record] = field(default_factory=list)


@dataclass(frozen=True)
class Flow:
    name: str
    when: str  # 他怎么说算是要跑这个，写进工具说明
    covers: str  # 看的是哪一头、哪些不算；定时报也照这句告诉他
    allowed: Callable[[object, dict], bool]  # 本人有没有权限，参数同 tools.Tool.allowed
    needs: tuple[str, ...]  # 主要靠哪几项查询；全被管理员关掉就跑不了，关了一部分的跳过那部分
    check: Callable[[object, dict], Check]

    def is_open(self, actor) -> bool:
        return any(is_open(actor, query) for query in self.needs)


def left_out(paused: dict[str, str]) -> str:
    """暂停的单不算进条数，也不出建议，但要说有哪几张：直接查的结果里有它们。``paused`` 是单号和有多少。"""
    return f"暂停的单没有算进来：{'、'.join(f'{number}（{much}）' for number, much in paused.items())}。先不用买料，也不用催。" if paused else ""


def amount(quantity, unit) -> str:
    if quantity is None:
        return "数量核对不出来"
    quantity = Decimal(quantity)
    return f"{quantity.normalize():f} {unit or ''}".strip()


def short(day) -> str:
    """12-27；没有就空着。"""
    return str(day)[5:] if day else ""


def named(*parts) -> str:
    return " ".join(str(part) for part in parts if part)


def numbers_of(numbers) -> str:
    """HT1、HT2、HT3 等 5 张单。"""
    numbers = list(dict.fromkeys(numbers))
    return "、".join(numbers[:3]) + (f" 等 {len(numbers)} 张单" if len(numbers) > 3 else "")
