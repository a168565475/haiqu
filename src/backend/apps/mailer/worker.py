"""获客后台任务的单轮调度。

沿用 ERP 现有模式（见 codex_connection）：数据库租约 + 管理命令常驻轮询，不引入 Celery。
各阶段通过 ``register_handler`` 注册任务处理函数（发送、收信、生成草稿等）；
每个处理函数自行用数据库租约保证同一条任务只被一个 worker 处理，返回本轮是否处理了任务。
"""
from collections.abc import Callable
from uuid import UUID

Handler = Callable[[UUID], bool]

_handlers: list[tuple[str, Handler]] = []


def register_handler(name: str, handler: Handler) -> None:
    if any(existing == name for existing, _ in _handlers):
        raise ValueError(f"任务处理函数 {name} 已注册。")
    _handlers.append((name, handler))


def registered_handlers() -> list[str]:
    return [name for name, _ in _handlers]


def process_tick(owner_id: UUID) -> bool:
    processed = False
    for _, handler in list(_handlers):
        processed = handler(owner_id) or processed
    return processed
