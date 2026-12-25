"""流程：写好的固定套路，一句话把几样都查齐，给出建议。只查不改；AI 不能自己发明，新增要开发提交。"""
from .base import Advice, Check, Flow
from .delivery import DELIVERY
from .materials import MATERIALS
from .outsourcing import OUTSOURCING

FLOWS: dict[str, Flow] = {flow.name: flow for flow in (MATERIALS, DELIVERY, OUTSOURCING)}


def open_flows(actor, granted) -> dict[str, Flow]:
    """本人看得了、管理员也开着的流程。"""
    return {name: flow for name, flow in FLOWS.items() if flow.allowed(actor, granted) and flow.is_open(actor)}


__all__ = ["FLOWS", "Advice", "Check", "Flow", "open_flows"]
