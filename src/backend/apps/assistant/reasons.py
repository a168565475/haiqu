"""写进单据的原因是不是他说的：要照抄连着的原话。中间插了一句“打回去”、隔成两截的也认，但不能掐字，掐了意思会变。

只说了要办什么、哪天、哪一件的，不算说了原因。说得好不好不管，管的是别替他编、别把吩咐当成原因。
"""
import re
import unicodedata
from collections.abc import Iterable

from .asking_now import _ORDERS, _REASONS, CLAUSE, Hit, _spans, asking, pieces, without_names
from .day_parts import _DAY, _PART
from .grounding import plain
from .spoken import _CLOCK, clauses_with, small_talk

LEAST = 4  # 隔成两截时，每截最少几个字
_DENIED = re.compile("(?:(?:不是|并非|没有|没|别|不)说?|不算|未|非)$")  # 掐掉前面这几个字，意思就反了
_TOLD_TO = re.compile("让|叫|请|要|喊")
_MARKS = re.compile(r"[\s,，。、；;：:.!！]+")

_NUMBER = re.compile(r"[A-Za-z]{0,6}-?\d{4,}(?:-\d+)*")  # 单号。先换掉再去时间，90003-1 里的 3-1 不是日期
_SPAN = re.compile("[今明][早晚]|(?:[0-9]+|[一两二三四五六七八九十几半]+)个?(?:天|小时|钟头)")
_EDGE = "(?:之?前|以前|之内|以内|内|左右)?"
_HAND_IN = "[交报提送]上[来去]|[交报提送](?:过来|回来)|拿回去?"
# 退回时，去掉这些以后什么都不剩的，只说了要办什么，没说为什么
_ORDER = re.compile("|".join((
    "今天|明天|下班|收工|[0-9]+[日号点]", _HAND_IN, "(?:没|不能?|不给)(?:验收)?通过|不[收要认行]", "[退打驳]回?[去来给掉]?", "返工|返回", "重新?[做来弄盘点核查写填排数报交补理对搞整清量]+", "再[做来弄盘点核查写填排数报交补理对搞整清量]+", "补[齐上好]?|[交报][上回过]?来?给?",
    "[做来弄盘点核查数]?[一两]?[遍次下]", "让|叫|请|要|喊|由|给|跟|把|将|找", "[我你他她]们?", "[这那][一]?[份件项个张活些]?", "工作|任务|活儿?|事情?|东西|单子", "先|就|再|也|都|还|又|得|去|来|到|在|完|好|了|的|吧|啊|呀|哦|呢|一下|麻烦|帮忙?|尽快|赶紧|马上|现在")))


def _clauses(text: str) -> tuple[str, set[int], set[int]]:
    """（去掉标点的整句，每小句从哪儿开始，到哪儿结束）。"""
    whole, starts, ends = "", set(), set()
    for clause in map(plain, CLAUSE.split(text)):
        if clause:
            starts.add(len(whole))
            whole += clause
            ends.add(len(whole))
    return whole, starts, ends


def _places(whole: str, starts: set[int], piece: str) -> list[int]:
    """这一截在他的话里哪几处；前面紧挨着“不是、没”的不算。"""
    found = [at for at in range(len(whole)) if whole.startswith(piece, at)]
    return [at for at in found if at in starts or not _DENIED.search(whole[max(starts & set(range(at + 1))):at])]


def _after_who(whole: str, starts: set[int], names: Iterable[str]) -> set[int]:
    """“打回去让他按规格重盘”：“让他、叫某某”后面也可以起头。"""
    who = {"他", "她", "他们", "她们", *names}
    return {told.end() + size for told in _TOLD_TO.finditer(whole) for size in (1, 2, 3, 4) if whole[told.end():told.end() + size] in who}


def as_he_said(said, text: str) -> str:
    """他说过的原因，照抄的那几个字；不是照抄的返回空。"""
    words = [_clauses(source) for source in said.words]
    piece = plain(said.mask(text))
    if not piece:
        return ""
    if any(_places(whole, starts, piece) for whole, starts, _ in words):
        return text
    whole, starts, ends = words[-1]
    begins = starts | _after_who(whole, starts, said.names)
    for mark in _MARKS.finditer(text):
        first, second = _MARKS.sub("，", text[:mark.start()]).strip("，"), _MARKS.sub("，", text[mark.end():]).strip("，")
        a, b = plain(said.mask(first)), plain(said.mask(second))
        if min(len(a), len(b)) < LEAST:
            continue
        closed = [at + len(a) for at in _places(whole, starts, a) if at + len(a) in ends]
        if closed and any(at > min(closed) and at in begins for at in _places(whole, starts, b)):
            return f"{first}，{second}"
    return ""


# 虚字、客气话、催促的话：哪一小句里都不算原因
_SMALL = ("让|叫|请(?!假)|要|给|跟|把|将|就|先|再|也|都|还|又|得|了|的|吧|啊|呀|哦|呢|啦|哈|一下|麻烦|帮忙?|尽快|赶紧|赶快|抓紧|快(?!到)点?|马上|立刻|立马|现在|直接|[我你他她]们?")
_SMALL_WORDS = re.compile(_SMALL)
_DEADLINE = re.compile("[要得]交(?!上|来|回|给)")  # “后天要交了”是为什么急，不是在说哪天办
# 别的事上，带着吩咐的那一小句再去掉这些：说的是哪一件、改成什么样
_WHICH = re.compile("[^ 缺没漏少错不差坏]{0,8}?[这那](?:几|一)?(?:张单?|单子?|件|项|份|个|条|批|活)")  # “缺消防那份”里的缺是原因
_FILL = re.compile(f"截止时间|完成时间|截止|时间|日期|期限|优先级?|金工|装配|车缝|喷塑|包装|开料|工序|车间|[这那]边|生产|任务|单子?|可以|掉|住|去|来|到|成|为|往|最|完|好|全部?|所有|{_SMALL}")
_AGAIN = re.compile("别(?:再|往下)*(?:动|干|弄|碰|搞|开)|不(?:动|干)了?|[动干做]起来|开干|接着来")  # 换个说法把吩咐又说了一遍
_SHORT = 4  # 认吩咐的词表里有的能跨好几个字（“给……做”），跨得长的，中间那几个字是他说的内容
_LACKS = set("缺没差少等坏断欠无")  # “缺六角螺丝”去掉料名只剩一个字，也是原因
_THIS_HALF = re.compile("[这那](?:个|件|份|张|单|项)|别停|启动|开回|更新一下")


def without_when(text: str) -> str:
    """去掉哪天、几点、哪一段；认的是派活、改时间用的那一套。"""
    text = _NUMBER.sub("单号", text)
    for pattern in (_SPAN, _CLOCK, _DAY, _PART):
        text = pattern.sub("\x00", text)
    return re.sub(f"\x00(?:的?\x00)*{_EDGE}", " ", text)


def _nothing_left(rest: str) -> bool:
    rest = re.sub(r"\s", "", rest)
    return len(rest) < 2 and rest not in _LACKS


def _order_only(clause: str, wants: re.Pattern, names: Iterable[str]) -> bool:
    """带着吩咐的这一小句，去掉吩咐的字、哪天、哪一件，不剩什么了。"""
    def drop(match: re.Match) -> str:
        if len(match[0]) <= _SHORT:
            return " "
        inside = next((found for at in range(1, len(match[0])) if (found := wants.search(match[0], at)) and len(found[0]) <= _SHORT), None)
        return match[0].replace(inside[0], " ") if inside else match[0]

    rest = _AGAIN.sub(" ", wants.sub(drop, _WHICH.sub(" ", without_when(clause).replace("单号", " "))))
    return _nothing_left(_FILL.sub("", _without(rest, names)))


def _without(text: str, names: Iterable[str]) -> str:
    for name in sorted({plain(name) for name in names if len(name) > 1}, key=len, reverse=True):
        text = text.replace(name, " ") if name in text else text
    return text


def _ordering(said, intent) -> list[str]:
    """他的话里，叫它现在办的是哪几小句；和认吩咐用的是同一套。"""
    found = []
    for text in said.words:
        for piece, bare in zip(pieces(text), pieces(without_names(text, said.names))):
            if any(not any(matches(Hit(bare, start, end, **intent.how, pausing=bool(intent.wants.search("别做")))) for _, matches in _REASONS) for start, end in _spans(intent.wants, bare.text)):
                found.append(piece.text)
    return found


def _by_spaces(clause: str) -> list[str]:
    """用空格代替逗号的，也断开；“改到 30 号交”“盘 B 区”里的空格不算，前后都是中文、都不太短的才算。"""
    parts, rest = [""], clause.split()
    for index, word in enumerate(rest):
        apart = parts[-1] and not parts[-1][-1].isascii() and not word[0].isascii() and min(len(plain(parts[-1])), len(plain("".join(rest[index:])))) >= 4
        parts = [*parts, word] if apart else [*parts[:-1], parts[-1] + word]
    return [part for part in map(plain, parts) if part]


def says_why(said, reason: str, intent, quote: str = "") -> bool:
    """抄来的原因里，有没有一小句真说了为什么。``quote`` 是词表没认出来、靠模型指的那几个字认的时候才给。"""
    reason = said.mask(reason)
    copied = [clause for part in CLAUSE.split(reason) for clause in _by_spaces(part)]
    if quote:
        parts = [part for part in CLAUSE.split(said.mask(quote)) if plain(part)]  # 引的可能是前一句的后半截加后一句
        whole, asked = plain(reason), [clause for text in said.words for part in parts for clause in clauses_with(text, part)]
        if asked and all(whole in clause or clause in whole for clause in asked):
            return False  # 指的就是抄来的这几句，分不出哪半句是原因
        copied = [clause for clause in copied if not (_NUMBER.search(clause) or _ORDERS.search(clause) or _THIS_HALF.search(clause))]
        if not copied:
            return False
    if intent.blames:
        return True  # 退回：说的就是哪里不好，另看 only_the_order
    ordering = [] if quote else _ordering(said, intent)
    return any(not _order_only(clause, intent.wants, said.names) if _AGAIN.search(clause) or any(clause in one or one in clause for one in ordering) else not _nothing_left(_SMALL_WORDS.sub("", _DEADLINE.sub("交期", without_when(clause))))
               for clause in copied)


_REDO = re.compile("让|叫|重[新做来弄盘点核查写填排数报交]|补[上齐好]|再[做来弄盘点核查写交报]")  # 说的是怎么重做，不是为什么


def his_reasons(said, intent, quote: str = "") -> list[str]:
    """他这一问里像是在说为什么的那几小句，原话：给模型看它漏抄了哪一句。拿得准的才算：带吩咐的、带单号的、说是哪一件的、在问的都不算。"""
    ordering, found = _ordering(said, intent), []
    for clause in CLAUSE.split(said.words[-1]):
        clause = re.sub(r"^\s+|[\s，,。.；;：:！!？?]+$", "", clause)
        text = plain(clause)
        if len(text) < 2 or small_talk(clause) or asking(clause, looking=True) or any(text in one or one in text for one in ordering) or any(
                pattern.search(text) for pattern in (_NUMBER, _WHICH, _AGAIN, _ORDERS, _THIS_HALF, _REDO)):
            continue
        if as_he_said(said, clause) and says_why(said, clause, intent, quote) and not (intent.blames and only_the_order(said, clause, ())):
            found.append(clause)
    return found


def only_the_order(said, reason: str, titles: Iterable[str]) -> bool:
    """只说了“不收，叫谁哪天重做了交”，没说为什么。"""
    rest = _WHICH.sub(" ", plain(without_when(unicodedata.normalize("NFKC", said.mask(reason)))))
    for title in map(plain, titles):
        for size in range(len(title), 1, -1):  # 说的是哪件活：和标题里一样的那几段
            for at in range(len(title) - size + 1):
                rest = rest.replace(title[at:at + size], " ")
    return _nothing_left(_ORDER.sub("", _without(rest, said.names)))
