"""单号只是原因、要办的是另一张：“90001 缺螺丝做不了，先把明天要交的停一下”。

替模型补单号之前过这一道（见 task_numbers.py）。拿不准就算是另一张：不补，照旧放选项卡让他点，多点一下总比填错单好。
"""
import re

from .grounding import plain
from .tool_queries import CLOSED

_NOT_THIS = re.compile(r"(?:不是|除了|除开|除|照着?|参照|参考|像|仿照|从|比)\s*$")
_LIKE_THIS = re.compile(r"(?:[这那]?[张单])?(?:一样|那样|那么|似的|的做法|的样子)|[^,。;]{0,8}(?:挪|匀|借|调[给来到过])")
_ANOTHER = re.compile(r"另外?一?[张单个批]|另外的?[那这一两几]?[张单]|(?:别的|其他的?|其它的?|其余的?|剩下的?)[那这一两几]*[张单]|(?:别的|其他的?|其它的?|其余的?)(?=都|也|先|全|统统)")
_POINTS = re.compile(r"([这那])[一两几]?(?:张单子?|张|单子|单|批货|批单)")  # “那批喷塑件”说的是货，不是单
_BESIDE = re.compile(r"[的,\s]*")
_CLAUSE = re.compile(r"(?:[^,。;:!?、\n.]|(?<=\d)\.(?=\d))+")

# 暂停、恢复：要办的那半句去掉这些以后还剩下字，就是他另外说了是哪张
_WHY = re.compile(r"(?:因为|缺|等|没|差|怕|免得|省得)[^的]*$")
_WHEN = r"(?:今天|明天|[今明][早晚]|大?后天|[下这本]?个?(?:周|星期|礼拜)[一二三四五六日天]|[下这]周|早上|上午|中午|下午|晚上|(?:\d+|[一两二三四五六七八九十几半]+)个?(?:天|周|星期|礼拜|月|小时))"
_LOOSE = re.compile("|".join((
    _WHEN, "停一停|停一下|停下来|停[下住掉产工]?|叫停|暂[停时且]?", "[放搁压缓歇][一上]?[放搁压缓歇着]?", "挂起来?", "恢复|复[工产]|[开动投]工|[投开]产|在产|转[回成]|放开|解除|取消|撤[了掉]?|重新|继续|接着",
    "金工|装配|车缝|裁剪|喷塑|包装", "车间|工人|工序", "生产|任务|单子|这?个?[单活货]|[这整][张个批单]|它", "不要|不用|不能|往下|往后|[别做干排弄动办安排]", "麻烦|帮|替|给|让|叫|请|[你我他]们?|大家|咱们?",
    "先|把|将|都|全部?|也|就|要|得|可以|能|行|再|和|跟|与|个|一下|[下上回出]来?|起来?|来|去|到|着|了|吧|啊|呀|哈|呢|嘛|哦|按|现在|马上|立[刻马]|赶[紧快]|暂时|一起|统统|手上|手头|眼下|目前")))
_HEADLESS = re.compile("的(?=$|先|都|也|就|给|再|全|赶|马上|停|暂|恢复|复工|继续|接着|搁|放|缓|压|别|开|排|领|买|报|盯|到[了齐]|回[来齐]|一到|料|货|排产)")
_HANDLE = re.compile("先|把|将")

# 开单、排产、外发、盯单：说的是料、部位、哪一道、要开的单，都还是这一张的
_NOT_NOW = re.compile("先不|先别|先放|不急|不着急|不忙|不用|不管")  # “90008 先不送，把……送去喷”
_ITS_OWN = re.compile("(?:^等|缺|差|欠|剩下?|剩余|要用?|需要|用|订|买|领|拿|备|算|计划|作业|配|没[到回买下领发送喷]单?|要喷|喷塑?|外发|采购|能[领买发]|金工|装配|车缝|裁剪|包装|车间|厂|仓库|这[张单批个]|它|[我你他]们?)$")
_A_FORM = re.compile(r"(?:采购|领料|买料|外发)?[单条票表]")
_LEAD = re.compile("把|将|给|先|照|按|[开出]张?|[,0-9A-Z]")


def means_another(actor, tool: str, args: dict, text: str, found: list[str], places: list, seen: set[str]) -> bool:
    """``text`` 是他这一问，``places`` 是单号在哪儿，``found`` 是对上的单，``seen`` 是他看得到的单。"""
    if any(_NOT_THIS.search(text[:place.start()]) or _LIKE_THIS.match(text, place.end()) for place in places):
        return True
    if _ANOTHER.search(text) or _points_elsewhere(actor, text, found, places):
        return True
    return _has_its_own_object(tool, args, text, places) or _names_another(actor, text, found, seen)


def _points_elsewhere(actor, text: str, found: list[str], places: list) -> bool:
    """“那张、那单”没有紧挨着单号，说的是别的；“这张”就是刚说的，除非他正开着另一张单的页面。"""
    elsewhere = bool(re.search(r"\d{4,}", actor.said.page)) and not any(number in actor.said.page.split() for number in found)
    for point in _POINTS.finditer(text):
        beside = any(_BESIDE.fullmatch(text[place.end():point.start()] if place.end() <= point.start() else text[point.end():place.start()]) for place in places)
        if not beside and (point[1] == "那" or elsewhere):
            return True
    return False


# ── 要办的那半句自己带了对象 ──


def _wants(tool: str, args: dict):
    """认得出是在要求办这件事的那几个词；盯单没有。"""
    from . import action_tools, forms, schedule_tools, punch_tools, wage_tools

    if tool == "change_task":
        return action_tools.CHANGES[args["change"]].wants
    if tool == "prepare_form":
        return forms.WANTS[args["form"]]
    return {"create_schedule": schedule_tools.CREATE.wants, "review_wage": wage_tools.REVIEW.wants, "submit_reports": punch_tools.SUBMIT.wants, "hand_in_wage": re.compile(f"{wage_tools.SUBMIT.wants.pattern}|{wage_tools.WITHDRAW.wants.pattern}")}.get(tool)


def _halves(text: str, places: list) -> list[tuple[str, bool]]:
    """按标点切开；单号所在的那句再按单号分前后。第二项：这一段和单号不在一句里。"""
    found, before = [], ""
    for clause in _CLAUSE.finditer(text):
        inside = [place for place in places if clause.start() <= place.start() < clause.end()]
        if inside:
            found += [(text[clause.start():inside[0].start()], False), (text[inside[-1].end():clause.end()], False)]
            before = ""
            continue
        words = re.sub(r"\s", "", clause[0])
        found.append((before + words, True))
        before = words if words.endswith("的") else ""  # “明天要交的，先停”
    return [(re.sub(r"\s", "", words), apart) for words, apart in found]


def _has_its_own_object(tool: str, args: dict, text: str, places: list) -> bool:
    wants, halves = _wants(tool, args), [row for row in _halves(text, places) if row[0]]
    asking = [row for row in halves if wants is None or wants.search(row[0])]
    if not asking and wants is not None and not any(wants.search(text[place.start():]) for place in places):
        quote = plain(args.get("his_words", ""))
        asking = [row for row in halves if quote and (plain(row[0]) in quote or quote in plain(row[0]))]
    if tool != "change_task" and any(apart for _, apart in asking) and any(not apart and _NOT_NOW.search(words) for words, apart in halves):
        return True
    return any((_stops_another if tool == "change_task" else _about_another)(words, apart) for words, apart in asking)


def _left(words: str) -> str:
    """去掉谁都会说的字，还剩什么。"""
    rest = _LOOSE.sub("", _WHY.sub("", words))
    return rest if len(rest.replace("的", "")) >= (1 if "的" in rest else 2) else ""


def _stops_another(words: str, apart: bool) -> bool:
    if apart:
        return bool(_left(words))
    handled = _HANDLE.split(words, maxsplit=1)[1:]  # 和单号同一句的，前面多半是原因，只看“先、把”后面
    return any(_left(part) for part in handled) or any(_left(_HANDLE.split(words[:place.end()])[-1]) for place in _HEADLESS.finditer(words))


def _about_another(words: str, apart: bool) -> bool:
    for place in re.finditer("的", words):
        what = _LEAD.split(words[:place.start()])[-1]
        if not what or _ITS_OWN.search(what) and not re.match("缺.", what) or _A_FORM.match(words, place.end()) and re.search("买|领|拿|采购|送|发|喷", what):
            continue
        return True
    return False


# ── 说了别的单的品名、客户 ──


def _pieces(name: str) -> set[str]:
    """品名、客户名常常只说一半：“藤编沙发”说成“沙发”或“藤编”。英文名按词。"""
    name = name.strip()
    if re.search(r"[一-龥]", name):
        return {piece for size in range(2, len(name) + 1) for piece in (name[:size], name[-size:])}
    return {name, *(word for word in re.findall(r"[A-Za-z]+", name) if len(word) > 2)}


def _names_another(actor, text: str, found: list[str], seen: set[str]) -> bool:
    from apps.production_tasks.models import ProductionTask

    own, others = set(), set()
    rows = ProductionTask.objects.filter(task_number__in=seen | set(found)).values_list(
        "task_number", "status", "products__product_name_snapshot", "customer_account__short_name", "customer_account__account_name")
    for number, status, product, *customers in rows:
        names = {plain(piece) for name in (product, *customers) if name for piece in _pieces(name)} | {plain(actor.said.mask(name)) for name in customers if name}
        if number in found:
            own |= names
        elif status not in CLOSED:
            others |= names
    spoken = plain(text)
    return any(name and name in spoken for name in others - own)
