"""129 项方法和全球猎手资料：加载、校验、按场景挑选。资料原样收录（见 assets/README.md），只读。"""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
METHODS = ASSETS / "methods"
HUNTER = ASSETS / "hunter"

GROUPS = {
    "CUST": "外贸新客户开发", "MARK": "海外市场与行业机会", "SRCH": "买家搜索与商业情报", "LINK": "LinkedIn 决策链开发",
    "MAIL": "邮件触达与回复推进", "CHAT": "WhatsApp 对话", "SOCI": "Facebook 社交获客", "QUOT": "报价与利润保护",
    "NEGO": "谈判与异议化解", "COLL": "回款与信用风控", "SERV": "订单交付与客户成功", "FAIR": "展会获客", "CONT": "内容与增长",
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


BRAND_LINE = re.compile(r"大宗师|外贸社媒训练营|企业AI智能体培训版|旧品牌、旧作者")


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    rows = json.loads((METHODS / "catalog.json").read_text(encoding="utf-8"))
    if len(rows) != 129 or len({row["id"] for row in rows}) != 129:
        raise LibraryError("129 项方法目录不完整。")
    return rows


def method(method_id: str) -> dict:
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
