"""获客后台任务调度。

沿用 ERP 现有模式（见 codex_connection）：数据库租约 + 管理命令常驻轮询，不引入 Celery。
各阶段通过 ``register_handler`` 注册任务处理函数（发送、收信、生成草稿等）；
每个处理函数自己领任务（条件更新 / 行锁），同一条任务只会被一个线程处理，返回这次是否处理了任务。

常驻（--watch）时每个处理函数各开 ``threads`` 个线程各自轮询（``start_lanes``）：搜索、生成这类要等几分钟的
任务不会再挡住发信和收信。单轮（不带 --watch）和 --serial 仍按注册顺序一个接一个跑（``process_tick``）。
"""
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from django.db import close_old_connections

logger = logging.getLogger(__name__)

Handler = Callable[[UUID], bool]
BUSY_PAUSE = 0.2  # 刚处理完一件，稍停一下接着领下一件；没活干才等 interval


@dataclass(frozen=True)
class Lane:
    name: str
    handler: Handler
    threads: int = 1


_handlers: list[Lane] = []


def register_handler(name: str, handler: Handler, threads: int = 1) -> None:
    if any(lane.name == name for lane in _handlers):
        raise ValueError(f"任务处理函数 {name} 已注册。")
    if threads < 1:
        raise ValueError("threads 至少为 1。")
    _handlers.append(Lane(name, handler, threads))


def registered_handlers() -> list[str]:
    return [lane.name for lane in _handlers]


def lanes() -> list[Lane]:
    return list(_handlers)


def process_tick(owner_id: UUID) -> bool:
    processed = False
    for lane in list(_handlers):
        processed = lane.handler(owner_id) or processed
    return processed


def run_lane(name: str, handler: Handler, interval: float, stop: threading.Event) -> None:
    """一个线程反复领同一种任务：有活就接着干，没活等 interval 秒。出错记日志，不让线程退出。"""
    owner_id = uuid4()
    try:
        while not stop.is_set():
            close_old_connections()
            try:
                processed = handler(owner_id)
            except Exception:  # noqa: BLE001 - 一次出错不能让这条线停掉
                logger.exception("获客后台任务 %s 出错", name)
                processed = False
            stop.wait(BUSY_PAUSE if processed else interval)
    finally:
        close_old_connections()


def start_lanes(interval: float, stop: threading.Event) -> list[threading.Thread]:
    threads = []
    for lane in list(_handlers):
        for index in range(lane.threads):
            label = lane.name if lane.threads == 1 else f"{lane.name}-{index + 1}"
            thread = threading.Thread(target=run_lane, args=(lane.name, lane.handler, interval, stop),
                                      name=f"outreach-{label}", daemon=True)
            thread.start()
            threads.append(thread)
    return threads
