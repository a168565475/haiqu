"""海报（M10）：真实产品照片 + 固定版式，AI 只写字。横版放进第二封邮件，竖版给业务员发 WhatsApp。

起订量、交期、认证由程序从知识库「对外事实使用规则」取，不经过 AI。产品永远是真实照片，不让 AI 画：画出来的和发的货会不一样。
"""
import io
import re
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .generation.checks import banned_reasons
from .generation.service import kb_pages

FACTS_PAGE = "对外事实使用规则"
KICKER_MAX, LINE_MAX, SUB_MAX = 40, 19, 80
COMPANY = "Hitree Leisure Products"
SCALE = 2  # 横版按 1000×400 设计，出 2 倍图，手机上不糊
WIDE, TALL = (1000, 400), (1284, 2778)
GROUND, INK, SOFT, BODY = (236, 238, 241), (22, 34, 45), (74, 90, 104), (51, 66, 79)
RED, BAR_TEXT, WHITE = (196, 40, 26), (185, 198, 209), (255, 255, 255)
FONTS = Path(settings.BASE_DIR) / "apps" / "procurement" / "fonts"  # 思源黑体（OFL，可商用），采购单导出也用它


LARGE = re.compile("桌|套装")  # 知识库里另定起订量的大件


def our_facts(product_name: str = "") -> dict[str, str]:
    """{moq, moq_large, days, iso}：知识库里客户确认过的起订量、交期、认证。页还没审核就是空的。
    给了产品名时，moq 就是这个产品的起订量（桌子、套装是大件，另有一个数）。"""
    text, _refs, _warnings = kb_pages([FACTS_PAGE])

    def cell(name: str, pattern: str) -> str:
        row = re.search(rf"^\|\s*{name}\s*\|(.+)\|\s*$", text, re.M)
        found = re.search(pattern, row.group(1)) if row else None
        return found.group(1) if found else ""

    facts = {"moq": cell("MOQ", r"每款\s*(\d+)"), "moq_large": cell("MOQ", r"大件\s*(\d+(?:[–-]\d+)?)"), "days": cell("交期", r"(\d+)\s*天"), "iso": cell("认证", r"(ISO \d+:\d+)")}
    if facts["moq_large"] and LARGE.search(product_name):
        facts["moq"] = facts["moq_large"]
    return {name: value for name, value in facts.items() if value}


def problems(texts: dict) -> list[str]:
    """海报上的字哪里不行（中文）。固定的几项（起订量、交期、认证）不查。"""
    lines, issues = [str(line) for line in texts.get("headline") or []], []
    if len(lines) != 2 or not all(line.strip() for line in lines):
        issues.append("海报标题要正好两行。")
    for label, text, limit in [("小标题", texts.get("kicker", ""), KICKER_MAX), *[("标题", line, LINE_MAX) for line in lines],
                               ("说明", texts.get("sub", ""), SUB_MAX)]:
        if len(text) > limit:
            issues.append(f"海报{label}太长（{len(text)} 个字符，最多 {limit}）：{text}")
    reasons = banned_reasons(" \n".join([str(texts.get("kicker", "")), *lines, str(texts.get("sub", ""))]))
    if reasons:
        issues.append(f"海报上不能写：{'、'.join(reasons)}。")
    return issues


# ── 画 ──

def _font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"NotoSansSC-{'Bold' if bold else 'Regular'}.ttf"), round(size))


def _fit(text: str, size: float, width: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    """一行放得下的最大字号，不超过 size。"""
    font = _font(size, bold)
    length = font.getlength(text)
    return font if length <= width else _font(max(size * width / length, 8), bold)


def _wrap(text: str, font, width: float) -> list[str]:
    lines, line = [], ""
    gap = " " if " " in text else ""  # 日文没有空格，按字换行
    for word in text.split() if gap else text:
        trial = f"{line}{gap}{word}".strip()
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return [*lines, line] if line else lines


def _paragraph(text: str, size: float, width: float, max_lines: int):
    """放进 max_lines 行：放不下就缩小字号；能均匀分行时不留只有一个词的末行。"""
    while True:
        font = _font(size)
        lines = _wrap(text, font, width)
        if len(lines) <= max_lines or size <= 10:
            break
        size *= 0.94
    count = len(lines)
    if count > 1:
        narrow = width
        while narrow > width * 0.55 and len(_wrap(text, font, narrow - 8)) == count:
            narrow -= 8
        lines = _wrap(text, font, narrow)
    return font, lines[:max_lines]


def _product(size: tuple[int, int], photo: str, box: tuple[float, float, float, float]) -> Image.Image:
    """把照片铺成和版面一样大的一层：找出产品在哪，让它正好放进 box，照片的灰白背景化进底色。"""
    image = Image.open(photo).convert("RGB")
    width, height = image.size
    edge = max(8, width // 60)
    corners = [image.crop((x, y, x + edge, y + edge)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
               for x, y in ((0, 0), (width - edge, 0), (0, height - edge), (width - edge, height - edge))]
    white = [max(sorted(corner[band] for corner in corners)[1], 1) for band in range(3)]
    image = Image.merge("RGB", [band.point([min(255, round(value * 255 / white[index])) for value in range(256)])
                                for index, band in enumerate(image.split())])
    gray, saturation = image.convert("L"), image.convert("HSV").split()[1]
    mask = ImageChops.lighter(gray.point(lambda value: 255 if value < 140 else 0), saturation.point(lambda value: 255 if value > 70 else 0))
    left, top, right, bottom = mask.filter(ImageFilter.MedianFilter(5)).getbbox() or (0, 0, width, height)
    ratio = min((box[2] - box[0]) / (right - left), (box[3] - box[1]) / (bottom - top))
    image = image.resize((round(width * ratio), round(height * ratio)), Image.Resampling.LANCZOS)
    x = round((box[0] + box[2]) / 2 - (left + right) / 2 * ratio)
    y = round((box[1] + box[3]) / 2 - (top + bottom) / 2 * ratio)
    soft = max(6, round(min(size) * 0.05))
    alpha = Image.new("L", image.size, 0)
    alpha.paste(255, (soft, soft, max(soft + 1, image.width - soft), max(soft + 1, image.height - soft)))
    layer = Image.new("RGB", size, WHITE)
    layer.paste(image, (x, y), alpha.filter(ImageFilter.GaussianBlur(soft / 2)))
    return layer


def _wide(texts: dict, photo: str) -> Image.Image:
    size = (WIDE[0] * SCALE, WIDE[1] * SCALE)
    canvas = ImageChops.multiply(Image.new("RGB", size, GROUND), _product(size, photo, tuple(v * SCALE for v in (560, 18, 960, 326))))
    draw = ImageDraw.Draw(canvas)
    left, width = 44 * SCALE, 460 * SCALE
    draw.text((left, 30 * SCALE), texts["kicker"], font=_fit(texts["kicker"], 15 * SCALE, width), fill=SOFT)
    head = min((_fit(line, 39 * SCALE, width, bold=True) for line in texts["headline"]), key=lambda font: font.size)
    for index, line in enumerate(texts["headline"]):
        draw.text((left, (50 + index * 43) * SCALE), line, font=head, fill=INK)
    font, lines = _paragraph(texts["sub"], 17 * SCALE, 430 * SCALE, 3)
    for index, line in enumerate(lines):
        draw.text((left, 152 * SCALE + index * font.size * 1.36), line, font=font, fill=BODY)
    big = _fit(texts["big"], (52 if len(texts["big"]) <= 8 else 42) * SCALE, 330 * SCALE, bold=True)
    base = 296 * SCALE
    draw.text((left, base), texts["big"], font=big, fill=RED, anchor="ls")
    after = left + big.getlength(texts["big"]) + 12 * SCALE
    draw.text((after, base), texts["big_note"], font=_fit(texts["big_note"], 18 * SCALE, 560 * SCALE - after, bold=True), fill=RED, anchor="ls")
    draw.rectangle((0, 344 * SCALE, size[0], size[1]), fill=INK)
    middle, name = 372 * SCALE, _font(15 * SCALE, bold=True)
    room = size[0] - 2 * left - name.getlength(texts["company"]) - 24 * SCALE
    joined = "      ".join(texts["facts"])
    draw.text((left, middle), joined, font=_fit(joined, 14.5 * SCALE, room), fill=BAR_TEXT, anchor="lm")
    draw.text((size[0] - left, middle), texts["company"], font=name, fill=WHITE, anchor="rm")
    return canvas


def _tall(texts: dict, photo: str) -> Image.Image:
    canvas = ImageChops.multiply(Image.new("RGB", TALL, GROUND), _product(TALL, photo, (110, 1010, 1174, 1960)))
    draw = ImageDraw.Draw(canvas)
    left, width = 96, TALL[0] - 192
    draw.text((left, 210), texts["kicker"], font=_fit(texts["kicker"], 46, width), fill=SOFT)
    head = min((_fit(line, 128, width, bold=True) for line in texts["headline"]), key=lambda font: font.size)
    for index, line in enumerate(texts["headline"]):
        draw.text((left, 290 + index * 146), line, font=head, fill=INK)
    font, lines = _paragraph(texts["sub"], 54, width, 4)
    for index, line in enumerate(lines):
        draw.text((left, 630 + index * font.size * 1.36), line, font=font, fill=BODY)
    draw.text((left, 2190), texts["big"], font=_fit(texts["big"], 150, width, bold=True), fill=RED, anchor="ls")
    draw.text((left, 2270), texts["big_note"], font=_fit(texts["big_note"], 58, width, bold=True), fill=RED, anchor="ls")
    draw.rectangle((0, 2350, *TALL), fill=INK)
    for index, line in enumerate(texts["facts"][:3]):
        draw.text((left, 2424 + index * 66), line, font=_fit(line, 44, width), fill=BAR_TEXT, anchor="lm")
    draw.text((left, 2690), texts["company"], font=_font(50, bold=True), fill=WHITE, anchor="lm")
    return canvas


def render(texts: dict, photo: str, *, tall: bool = False) -> bytes:
    out = io.BytesIO()
    (_tall if tall else _wide)(texts, photo).save(out, "JPEG", quality=84, optimize=True)
    return out.getvalue()
