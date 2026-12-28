"""产品卡（M10）：知识库「型号系列」页的规格，加上「产品照片」里的照片，按型号绑在一起。

信里写的尺寸和海报上的照片必须是同一个型号，所以业务员选的是型号，不是系列。
只读「已审核」的页（规则同知识库）；承重数字、检测、价格不进产品卡。
"""
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from django.conf import settings

from apps.ai_gateway.kb.base import KnowledgeBaseError
from apps.ai_gateway.registry import get_kb_client

SERIES_FOLDER = "/型号系列/"
PHOTO_FOLDER = "attachments/产品照片"
PHOTO_LIST = "照片清单.yaml"
SPEC, PACKING, LOAD = "规格参数", "包装与装柜", "承重"
SKIPPED_COLUMNS = {"型号", "名称", "原表位置"}
EMPTY = {"", "–", "-", "—"}
OUTSOURCED = re.compile(r"^\|\s*生产\s*\|\s*外采", re.M)
VIEW = re.compile(r"^(展开|折叠|正面|侧面|端面|背面)")  # 只说明从哪边拍的，不是产品特征


@dataclass(frozen=True)
class Photo:
    id: str  # 文件名去掉后缀
    path: str
    caption: str


@dataclass(frozen=True)
class ProductCard:
    code: str
    series: str
    name_zh: str
    name_en: str
    features: tuple[str, ...]
    photos: tuple[Photo, ...] = ()
    outsourced: bool = False  # 外采的产品，客户定过对外不能说是自己生产的

    @property
    def source_note(self) -> str:
        """给 AI 的说明：这款能不能说「我们生产」。"""
        return ("SOURCING: made by a partner factory and checked by us. Say \"we supply\" or \"we offer\"; never say or suggest that we make, "
                "produce or build it, or that it comes from our factory." if self.outsourced else "SOURCING: made in our own factory.")

    @property
    def label(self) -> str:
        return f"{self.name_zh} {self.code}"


def _section(content: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^## |\Z)", content, re.M | re.S)
    return match.group(1) if match else ""


def _table(section: str) -> list[dict]:
    lines = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in section.splitlines() if line.strip().startswith("|")]
    if len(lines) < 3:
        return []
    return [dict(zip(lines[0], row)) for row in lines[2:]]


def _photos() -> dict[str, list[Photo]]:
    folder = Path(settings.OUTREACH_KB_DIR or ".") / PHOTO_FOLDER
    try:
        rows = yaml.safe_load((folder / PHOTO_LIST).read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return {}
    found: dict[str, list[Photo]] = {}
    for row in rows if isinstance(rows, list) else []:
        name, models = str((row or {}).get("文件") or ""), (row or {}).get("型号") or []
        path = folder / Path(name).name
        if name and models and path.is_file():
            found.setdefault(str(models[0]), []).append(Photo(path.stem, str(path), str(row.get("说明") or "")))
    return {code: sorted(photos, key=lambda p: not p.id.endswith("-main")) for code, photos in found.items()}


# 规格表各类产品共用“座面”这一栏，桌子的桌面、伞的伞面也填在里面；照抄出去，写信和核对都会以为说的是座位
SEAT_COLUMN = (("桌", "桌面"), ("伞", "伞面"), ("车", "车厢面料"), ("秋千", "座面和顶篷"))


def _part(column: str, name_zh: str) -> str:
    return next((part for word, part in SEAT_COLUMN if word in name_zh), column) if column == "座面" else column


def _features(name_zh: str, spec: dict, packing: dict, load: str, photos: list[Photo], siblings: list[str]) -> tuple[str, ...]:
    lines = [f"{_part(name, name_zh)}：{re.sub(r'（[^）]*）', '', value).strip()}" for name, value in spec.items()
             if name not in SKIPPED_COLUMNS and value not in EMPTY]
    if packing.get("每箱件数", "–") not in EMPTY and packing.get("外箱（cm）", "–") not in EMPTY:
        lines.append(f"每箱 {packing['每箱件数']} 件，外箱 {packing['外箱（cm）']} cm")
    lines += [f"细节：{photo.caption}" for photo in photos if photo.caption and not VIEW.search(photo.caption)]
    if "按买家要求配置" in load:
        lines.append("承重按订单配置（调整管壁和配件），不写数字")
    if siblings:
        lines.append("同系列还有：" + "、".join(siblings[:8]))
    return tuple(lines)


def load() -> dict[str, ProductCard]:
    """{型号: 产品卡}。有照片的型号各一张，没有照片的系列给第一个型号一张；有照片的排前面。"""
    try:
        pages = [item for item in get_kb_client().list_items([]) if SERIES_FOLDER in f"/{item.id}"]
    except (KnowledgeBaseError, OSError):
        return {}
    photos, with_photo, without = _photos(), {}, {}
    for page in pages:
        series, _, name_zh = page.title.partition(" ")
        rows = {row.get("型号", ""): row for row in _table(_section(page.content, SPEC)) if row.get("型号")}
        packing = {row.get("型号", ""): row for row in _table(_section(page.content, PACKING))}
        outsourced = bool(OUTSOURCED.search(page.content))
        chosen = [code for code in rows if code in photos] or list(rows)[:1]
        for code in chosen:
            siblings = [row.get("名称", "") for other, row in rows.items() if other != code and row.get("名称")]
            card = ProductCard(
                code=code, series=series, name_zh=re.sub(r"（[^）]*）", "", name_zh).strip(), name_en=rows[code].get("名称", ""),
                features=_features(name_zh, rows[code], packing.get(code, {}), _section(page.content, LOAD), photos.get(code, []), siblings),
                photos=tuple(photos.get(code, [])), outsourced=outsourced)
            (with_photo if card.photos else without)[code] = card
    return {**with_photo, **without}
