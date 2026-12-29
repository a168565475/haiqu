"""打开智能体时给的快捷指令，还有停在某一页时搭的话。都由程序写好，不问模型；办不了、看不了的不出现。"""
from rest_framework.exceptions import APIException

from apps.access_control.selectors import current_assignments

from .page_guides import GUIDES
from .tool_queries import open_page
from .tools import available_tools

# 点了就当他自己问了这一句；右边是要用到的查询，查不了的不给
ASKS = {
    "今天情况怎么样": "production_overview", "哪些单会晚交": "delivery_risks", "哪些料还没下单": "purchase_needs", "哪些采购超期没到": "purchase_arrivals",
    "哪些外发超期没回": "outsourcing_status", "今天报了多少工": "workforce_today", "我有什么事要办": "my_todos",
}
MOST_ASKS = 4
LABELS = {"报工": "登记报工", "定工价": "新建工价", "车间交半成品": "交半成品", "车间交成品": "交成品", "新建喷塑外发单": "开喷塑外发单", "新建车缝外发单": "开车缝外发单", "新建丝印外发单": "开丝印外发单"}
_OUTSIDE = ("新建喷塑外发单", "新建车缝外发单", "新建丝印外发单")  # 开不了的那项不出现
_WORKSHOP = ("今天报了多少工", "我有什么事要办")
# 岗位 → 带着办的、直接问的，按常用的先后。没列的岗位只给直接问的
JOBS = {
    "WAREHOUSE_KEEPER": (("收货", "给车间发料", "确认半成品入库", "成品出库"), ("我有什么事要办",)),
    "QUALITY": (("检验供应商的货", "检验加工厂的货"), ("我有什么事要办",)),
    "METAL_DIRECTOR": (("报工", "定工价", "领料", "车间交半成品"), _WORKSHOP), "SEWING_DIRECTOR": (("报工", "定工价", "领料", "车间交半成品"), _WORKSHOP),
    "ASSEMBLY_DIRECTOR": (("报工", "定工价", "领料", "车间交成品"), _WORKSHOP),
    "PURCHASING": ((), ("哪些料还没下单", "哪些采购超期没到", "我有什么事要办")),
    "OUTSOURCING": (_OUTSIDE, ("哪些外发超期没回", "我有什么事要办")),
    "PMC": (_OUTSIDE, ("哪些单会晚交", "哪些料还没下单", "哪些采购超期没到")),
    "FACTORY_MANAGER": (_OUTSIDE, ("今天情况怎么样", "哪些单会晚交", "哪些外发超期没回", "今天报了多少工")),
    "MERCHANDISER": (_OUTSIDE, ("哪些单会晚交", "哪些外发超期没回", "我有什么事要办")),
}
PAGE_ASKS = {"生产总览": "哪些单会晚交", "采购提醒": "哪些采购超期没到", "委外加工": "哪些外发超期没回"}


def _entries(actor, name: str) -> list[dict]:
    """这件事他在哪几页能办，能带着办的才算。"""
    found = []
    for page in GUIDES[name].pages:
        try:
            action = open_page(actor, {"page": page, "guide": name, "now": True}).action
        except APIException:
            continue
        if "guide" in action:
            found.append({"title": LABELS.get(name, name), "path": action["path"], "guide": action["guide"]})
    return found


def _talk(entries: list[dict]) -> str:
    names = [entry["title"] for entry in entries][:3]
    if len(names) == 1:
        return f"要{names[0]}吗？我带你做。"
    return f"要{'、'.join(names[:-1])}还是{names[-1]}？我带你做。"


def for_person(actor, disabled=()) -> dict:
    jobs = [JOBS[code] for code in current_assignments(actor.employee).values_list("role_profile__role_code", flat=True) if code in JOBS]
    places = {name: found for name in dict.fromkeys(name for guides, _ in jobs for name in guides) if (found := _entries(actor, name))}
    tools = available_tools(actor, disabled)
    can_ask = [say for say, tool in ASKS.items() if tool in tools]
    asks = [say for say in dict.fromkeys(say for _, says in jobs for say in says) if say in can_ask] or can_ask
    pages: dict[str, list[dict]] = {}
    for found in places.values():
        for entry in found:
            pages.setdefault(entry["path"], []).append(entry)
    hints = [{"path": path, "text": _talk(entries), "do": entries, "ask": ""} for path, entries in pages.items()]
    for page, say in PAGE_ASKS.items():
        try:
            path = open_page(actor, {"page": page}).action["path"]
        except APIException:
            continue
        if say in can_ask and path not in pages:
            hints.append({"path": path, "text": f"{say}？我帮你查。", "do": [], "ask": f"{say}？"})
    return {"do": [found[0] for found in places.values()], "ask": [f"{say}？" for say in asks[:MOST_ASKS]], "hints": hints}
