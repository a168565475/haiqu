"""129 项方法、全球猎手资料、外贸成交八大模型：加载、校验、按场景挑选。资料原样收录（见 assets/README.md），只读。"""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
METHODS = ASSETS / "methods"
HUNTER = ASSETS / "hunter"
DEALS = ASSETS / "deal_models"

GROUPS = {
    "CUST": "外贸新客户开发", "MARK": "海外市场与行业机会", "SRCH": "买家搜索与商业情报", "LINK": "LinkedIn 决策链开发",
    "MAIL": "邮件触达与回复推进", "CHAT": "WhatsApp 对话", "SOCI": "Facebook 社交获客", "QUOT": "报价与利润保护",
    "NEGO": "谈判与异议化解", "COLL": "回款与信用风控", "SERV": "订单交付与客户成功", "FAIR": "展会获客", "CONT": "内容与增长",
    "DEAL": "成交八大模型",
}
# 场景 → (候选类别, 默认优先的方法)；与旧 CRM 的路由一致。
ROUTES = {
    "scoring": (["CUST", "MARK"], ["CUST-03", "CUST-06", "CUST-04"]),
    "customer_development": (["CUST", "SRCH", "MARK"], ["SRCH-01", "CUST-03", "MARK-09"]),
    "search": (["SRCH", "CUST", "MARK"], ["SRCH-01", "SRCH-02", "CUST-04"]),
    "market": (["MARK", "CUST"], ["MARK-01", "MARK-07"]),
    "inquiry_reply": (["MAIL", "NEGO", "QUOT", "CUST"], ["CUST-02", "MAIL-02"]),
    "cold_email": (["MAIL", "CUST", "CONT"], ["MAIL-01", "CUST-01"]),
    "followup": (["MAIL", "NEGO"], ["MAIL-02", "MAIL-03"]),
    "quote": (["QUOT", "NEGO", "MAIL"], ["QUOT-01", "QUOT-02", "MAIL-04"]),
    "negotiation": (["NEGO", "QUOT"], ["NEGO-01", "QUOT-05"]),
    "sample": (["NEGO", "SERV"], ["NEGO-08", "NEGO-10"]),
    "deals": (["NEGO", "QUOT", "CUST"], ["NEGO-10", "CUST-09"]),
    "orders": (["SERV", "COLL", "NEGO"], ["SERV-04", "SERV-01"]),
    "collection": (["COLL", "MAIL", "QUOT"], ["COLL-01", "MAIL-05"]),
    "linkedin": (["LINK", "CUST"], ["LINK-02", "LINK-03"]),
    "whatsapp": (["CHAT", "NEGO"], ["CHAT-01", "CHAT-05"]),
    "facebook": (["SOCI", "CONT"], ["SOCI-01", "SOCI-02"]),
    "exhibition": (["FAIR", "MAIL"], ["FAIR-01", "FAIR-08"]),
    "content": (["CONT", "SOCI"], ["CONT-03", "CONT-04"]),
}
# 每项方法约 6,500 字；给模型看时去掉培训练习、版本记录、管理者抽检这几节。
SKIP_SECTIONS = ("训练练习", "版本记录", "管理者抽检")
METHOD_CHARS = 6000


class LibraryError(Exception):
    pass


def _verified(path: Path, sha256: str) -> str:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise LibraryError(f"资料文件被改动过：{path.name}")
    return raw.decode("utf-8-sig")


BRAND_LINE = re.compile(r"大宗师|外贸社媒训练营|企业AI智能体培训版|旧品牌、旧作者|^Yours Tangco\s*$")


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    rows = json.loads((METHODS / "catalog.json").read_text(encoding="utf-8"))
    if len(rows) != 129 or len({row["id"] for row in rows}) != 129:
        raise LibraryError("129 项方法目录不完整。")
    return rows


def all_methods() -> list[dict]:
    """方法库页面列出的全部方法：129 项 + 八大模型的八个阶段（DEAL-01 … DEAL-08）。"""
    return catalog() + deal_rows()


def method(method_id: str) -> dict:
    if method_id.startswith("DEAL-"):
        row = next((item for item in deal_rows() if item["id"] == method_id), None)
        if row is None:
            raise KeyError(method_id)
        return {**row, "group_name": GROUPS["DEAL"], "content": _verified(DEALS / row["file"], row["sha256"])}
    row = next((item for item in catalog() if item["id"] == method_id), None)
    if row is None:
        raise KeyError(method_id)
    return {**row, "group_name": GROUPS.get(row["group"], row["group"]), "content": _verified(METHODS / row["path"], row["sha256"])}


@lru_cache(maxsize=1)
def hunter_sources() -> dict[str, dict]:
    rows = json.loads((HUNTER / "sources.json").read_text(encoding="utf-8"))
    return {row["id"]: row for row in rows}


def hunter_text(source_id: str) -> str:
    row = hunter_sources()[source_id]
    return _verified(HUNTER / row["file"], row["sha256"])


def inquiry_guide() -> str:
    return (ASSETS / "inquiry_reply_guide.md").read_text(encoding="utf-8").replace("&#x20;", "").strip()


def terms(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{2,}", str(text).lower()))
    for run in re.findall(r"[一-鿿]+", str(text)):
        tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def select(task: str, text: str = "", limit: int = 3) -> list[dict]:
    """按场景挑方法：默认优先的几项在前，其余按标题和问题的词重合度排。"""
    groups, defaults = ROUTES.get(task, ROUTES["inquiry_reply"])
    query = terms(text)

    def rank(row):
        score = 3 * len(query & terms(row["title"]))
        if row["id"] in defaults:
            score += 4 - defaults.index(row["id"]) * 0.25
        return (-score, row["id"])

    return sorted((row for row in catalog() if row["group"] in groups), key=rank)[:limit]


def clean(content: str) -> str:
    """给业务员和 AI 看的正文：去掉页头和培训机构署名行（原文件不改，校验码照旧）。"""
    content = re.sub(r"^---\n.*?\n---\n", "", content, flags=re.S)
    lines = [line for line in content.splitlines() if not BRAND_LINE.search(line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def method_sections(method_id: str, heads: tuple[str, ...], limit: int = 2000) -> str:
    """方法里指定的几章（按章名关键字），用于写信等固定任务。"""
    parts = re.split(r"(?m)^(?=## )", clean(method(method_id)["content"]))
    keep = [part.strip() for part in parts if part.startswith("## ") and any(key in part.splitlines()[0] for key in heads)]
    return "\n\n".join(keep)[:limit]


def method_digest(method_id: str, limit: int = METHOD_CHARS) -> str:
    """方法正文（去掉页头和培训类章节），超过 limit 截断。"""
    content = clean(method(method_id)["content"])
    sections = re.split(r"(?m)^(?=## )", content)
    keep = [sections[0].strip()] + [part.strip() for part in sections[1:]
                                    if not any(key in part.splitlines()[0] for key in SKIP_SECTIONS)]
    return "\n\n".join(keep)[:limit]


def hunter_rules(limit: int = 6000) -> str:
    """全球猎手总指令里和嗨趣相关的章节：核心产品与优势、目标客户硬门槛、证据标准、默认执行原则。"""
    text = hunter_text("global-hunter")
    parts = re.split(r"(?m)^(?=## )", text)
    keep = [part.strip() for part in parts if part.startswith("## ") and
            any(key in part.splitlines()[0] for key in ("核心产品", "硬门槛", "证据标准", "默认执行原则"))]
    return "\n\n".join(keep)[:limit]


# ── 外贸成交助手 · 八大模型 ──

STAGE_NUMBERS = "一二三四五六七八"
LABELED = re.compile(r"^\s*\d+[.、．]\s*(\S{1,20}?)：")
NUMBERED = re.compile(r"^\s*\d+[.、．]")


@lru_cache(maxsize=1)
def deal_sources() -> list[dict]:
    rows = json.loads((DEALS / "sources.json").read_text(encoding="utf-8"))
    if [row["stage"] for row in rows if row.get("stage")] != list(range(1, 9)) or not any(row["id"] == "agent" for row in rows):
        raise LibraryError("八大模型资料不完整。")
    return rows


def deal_rows() -> list[dict]:
    """八个阶段，按方法库的样子列：DEAL-01「第一阶段 确认产品」…"""
    return [{"id": row["id"], "title": f"第{STAGE_NUMBERS[row['stage'] - 1]}阶段 {row['title']}", "group": "DEAL",
             "characters": row["characters"], "stage": row["stage"], "file": row["file"], "sha256": row["sha256"]}
            for row in deal_sources() if row.get("stage")]


def deal_ref(stage: int) -> dict:
    row = deal_rows()[stage - 1]
    return {"id": row["id"], "title": row["title"]}


def deal_stage(stage: int) -> str:
    row = deal_rows()[stage - 1]
    return clean(_verified(DEALS / row["file"], row["sha256"]))


@lru_cache(maxsize=1)
def deal_lines() -> tuple[str, ...]:
    """第八阶段（182 页情感话术）里标了用法的句子，连同下面的英文，约 90 句：「当客户说要考虑一下：……  Do only one thing…」。"""
    lines, picked, index = deal_stage(8).splitlines(), [], 0
    while index < len(lines):
        if not LABELED.match(lines[index]):
            index += 1
            continue
        block, index = [lines[index].strip()], index + 1
        while index < len(lines) and lines[index].strip() and not NUMBERED.match(lines[index]) \
                and not lines[index].startswith("最美丽外贸经典语句"):
            block.append(lines[index].strip())
            index += 1
        picked.append(NUMBERED.sub("-", " ".join(block), count=1))
    return tuple(picked)


def deal_text(stages) -> str:
    """给模型看的八大模型正文：各阶段原文；第八阶段只放标了用法的句子。"""
    parts = []
    for stage in stages:
        ref = deal_ref(stage)
        if stage == 8:
            parts.append(f"[方法 {ref['id']}：{ref['title']}（只列标了用法的句子）]\n" + "\n".join(deal_lines()))
        else:
            parts.append(f"[方法 {ref['id']}：{ref['title']}]\n{deal_stage(stage)}")
    return "\n\n".join(parts)


def deal_agent() -> str:
    """原智能体的工作指令：「你的身份是」到「提示词 2」之间（前面的补充背景写的是别家公司，不用）。"""
    row = next(item for item in deal_sources() if item["id"] == "agent")
    text = _verified(DEALS / row["file"], row["sha256"])
    start, end = text.find("你的身份是"), text.find("提示词 2")
    if start < 0 or end < start:
        raise LibraryError("八大模型的智能体指令找不到。")
    return text[start:end].strip()
