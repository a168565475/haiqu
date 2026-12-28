"""记住习惯和叫法。写之前核对来源：只收本人在这次对话里说过的话，查询结果、备注、文件里的文字记不进来。"""
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .grounding import plain
from .models import Alias, AliasStatus, Memory, RoleNoteKind
from .tool_queries import Found

MAX_ITEMS = 100  # 每人习惯加叫法一共多少条
SHOWN_HABITS = 20
MIN_PHRASE = 2  # 一个字的叫法会到处误中

_MONEY = re.compile(r"单价|价格|报价|多少钱|工资|薪水|成本|应付|应收|货款|[¥￥$]|\d\s*(?:元|块钱|美元|美金|rmb)", re.IGNORECASE)
_STATE = re.compile(r"(?:库存|还有|还剩|剩下|已到|到货|完成|进度)\D{0,8}\d")
_DOCUMENT = re.compile(r"[A-Za-z]{1,8}-?\d{5,}")
_CONTACT = ("[电话]", "[邮箱]", "[证件号]")
_SPLIT = re.compile(r"[\s,，、/]+")
_PICK = re.compile(r"第|[一二三四五六七八九十\d]个|对|是|嗯|没错|就|这个|那个|前者|后者|前面|后面|上面|下面")
_PICK_CHARS = 12


@dataclass(frozen=True)
class Choice:
    """他在选项卡上点的一项：哪个操作、哪一项、规范值，和他看到的字。只说明他指的是哪一个，不算他说要办。"""

    operation: str
    field: str
    value: str
    label: str


@dataclass(frozen=True)
class Said:
    """本人在这次对话里说过的话，最后一句是现在这一问；``shown`` 是上一次给他看的回答。都换成代号以后再比。

    ``page`` 是他正开着的页面，``meanings`` 是这一问带上的叫法对应的名称。
    """

    mask: Callable[[str], str]
    words: tuple[str, ...]
    shown: str = ""
    page: str = ""
    meanings: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()  # 上一次回答的待办卡上列出的，按先后；只用来认是哪几条，不当成他同意办事
    chosen: tuple[Choice, ...] = ()  # 选项卡上点的，只在那个操作的那一项上认；里面的字来自单据，不能并进 words

    chosen_before: tuple[Choice, ...] = ()  # 上一问的选项卡上点的
    offered: tuple[str, ...] = ()  # 上一次回答下面放了哪几件事的选项卡，正等他补
    outside: bool = False  # 前文或这一问里有文件、邮件、消息、网页里的字
    names: Collection[str] = ()  # 认得的人名、厂名、料名，见 names.py；判断他是不是叫它现在办之前先去掉
    typed: tuple[str, ...] = ()  # 他在选项卡上自己打的字，words 里也有一份
    meant: tuple[str, ...] = ()  # 他说的单号，程序对上的是哪几张，见 task_numbers.py
    settled: str = ""  # 他点了“现在就……”的是哪件事；这时前面几项都是他原来那一问的，见 ask_first.py

    def _in(self, text: str, sources: Sequence[str]) -> bool:
        text = plain(self.mask(text))
        return bool(text) and any(text in plain(source) for source in sources)

    def has(self, text: str) -> bool:
        return self._in(text, self.words)

    def showed(self, text: str) -> bool:
        return self._in(text, [self.shown])

    def picked(self, operation: str, name: str, text: str) -> Choice | None:
        """这个操作的这一项，他点过的里面有没有这个。"""
        return next((row for row in (*self.chosen, *self.chosen_before) if (row.operation, row.field) == (operation, name) and text.strip() in (row.value, row.label)), None)

    def has_name(self, text: str) -> bool:
        """名称可以分几次说，每个词都要是他说过的；或者他刚选中了上一次回答里列出的。"""
        parts = [part for part in _SPLIT.split(text) if part]
        now = plain(self.words[-1]) if self.words else ""
        picked = len(now) <= _PICK_CHARS and _PICK.search(now)
        return bool(parts) and all(self.has(part) or (picked and self.showed(part)) for part in parts)


@dataclass(frozen=True)
class Recall:
    rules: tuple[str, ...] = ()  # 本岗位的约定
    habits: tuple[str, ...] = ()
    aliases: tuple[tuple[str, str], ...] = field(default=())
    ways: tuple[str, ...] = ()  # 本岗位常见的先后，见 ways.py


def looks_like_state(text: str) -> bool:
    return bool(_STATE.search(text))


def check_content(text: str, mask: Callable[[str], str], *, rule: bool = False) -> None:
    """``rule`` 是管理员审核的岗位说明：“库存低于 100 根的先列出来”是规则，不当成会变的数量来拦。"""
    if _MONEY.search(text):
        raise ValidationError("价格、工资这类内容不记。")
    if any(label in mask(text) for label in _CONTACT):
        raise ValidationError("电话、邮箱、证件号不记。")
    if _DOCUMENT.search(text) or (not rule and looks_like_state(text)):
        raise ValidationError("单据和数量随时会变，不记；要用时现查。")


def _own_aliases(employee):
    return Alias.objects.filter(employee=employee).exclude(status=AliasStatus.APPROVED)


def _check_room(employee) -> None:
    if Memory.objects.filter(employee=employee).count() + _own_aliases(employee).count() >= MAX_ITEMS:
        raise ValidationError(f"已经记了 {MAX_ITEMS} 条，满了。请他在“我的智能体”里删掉一些再记。")


def remember(actor, args) -> Found:
    if actor.tester_id is not None:
        raise ValidationError("现在是管理员在用这位员工的身份测试，不能替他记。")
    said = actor.said
    if said is None:
        raise ValidationError("这里不能记。")
    return {"HABIT": _habit, "ALIAS": _alias, "FORGET": _forget}[args["action"]](actor, args, said)


def _habit(actor, args, said) -> Found:
    text = " ".join(args.get("quote", "").split())
    if len(text) < MIN_PHRASE or not said.has(text):
        raise ValidationError("这不是他在这次对话里说的原话，不能记。要照抄他说过的话，否则就不记。")
    check_content(text, said.mask)
    if not Memory.objects.filter(employee=actor.employee, text=text).exists():
        _check_room(actor.employee)
    Memory.objects.update_or_create(employee=actor.employee, text=text, defaults={"turn_id": actor.turn_id})
    return Found({"remembered": text})


def _alias(actor, args, said) -> Found:
    phrase, meaning = (" ".join(args.get(name, "").split()) for name in ("phrase", "meaning"))
    if len(plain(phrase)) < MIN_PHRASE or not meaning or plain(phrase) == plain(meaning):
        raise ValidationError("要有叫法（至少两个字）和它在 ERP 里的名称，两个不能一样。")
    if not said.has(phrase) or not said.has_name(meaning):
        raise ValidationError("叫法和名称都要是他自己说过的，或者他刚从你列出的里面选中的。请先问清楚他指的是哪个。")
    check_content(f"{phrase} {meaning}", said.mask)
    mine = _own_aliases(actor.employee).filter(phrase__iexact=phrase).first()
    if mine is None:
        _check_room(actor.employee)
        mine = Alias(employee=actor.employee, phrase=phrase)
    changed = mine.meaning not in ("", meaning)
    # 改了意思就不再是送审的那一条，回到只对本人生效。
    mine.meaning, mine.turn_id = meaning, actor.turn_id
    if changed:
        mine.status, mine.reviewed_by, mine.reviewed_at = AliasStatus.PRIVATE, None, None
        _forget_source(mine)
    mine.save()
    return Found({"remembered": str(mine), "replaced_old": changed or None})


def _forget(actor, args, said) -> Found:
    words = " ".join(args.get("quote", "").split())
    if len(plain(words)) < MIN_PHRASE or not said.has(words):
        raise ValidationError("请照抄他说的要忘掉的那几个字。")
    rows = [*Memory.objects.filter(employee=actor.employee, text__icontains=words),
            *_own_aliases(actor.employee).filter(Q(phrase__icontains=words) | Q(meaning__icontains=words))]
    if not rows:
        raise ValidationError("没有记过这一条。全厂通用的叫法要请管理员删。")
    if len(rows) > 1:
        raise ValidationError(f"有 {len(rows)} 条都符合，请问清楚是哪一条：{'；'.join(map(str, rows[:10]))}")
    text = str(rows[0])
    _forget_source(rows[0])
    rows[0].delete()
    return Found({"forgotten": text})


def _forget_source(row) -> None:
    from .role_notes import forget_source

    forget_source(row)


def _pairs(text: str) -> set[str]:
    text = plain(text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _closest(rows: list, texts: Sequence[str], newest) -> list:
    """太多时只带和这几句话最像的，一样像就带近的。"""
    if len(rows) <= SHOWN_HABITS:
        return rows
    pairs = _pairs(" ".join(texts))
    return sorted(rows, key=lambda row: (-len(_pairs(row.text) & pairs), -newest(row).timestamp()))[:SHOWN_HABITS]


def recall(actor, texts: Sequence[str], *, remembers: bool = True, roles: bool = False) -> Recall:
    """这一问要带上的：岗位约定和习惯各最多 20 条，叫法只带话里出现的，个人盖过岗位、岗位盖过公司。

    管理员测试时没有这位员工个人的内容；岗位的和全厂的照带。
    """
    from .role_notes import for_employee, latest_ways

    now, spoken = timezone.now(), plain(" ".join(texts))
    habits, aliases, notes = [], [], for_employee(actor.employee) if roles else []
    if remembers:
        visible = Q(status=AliasStatus.APPROVED)
        if actor.tester_id is None:
            visible |= Q(employee=actor.employee)
            habits = _closest(list(Memory.objects.filter(employee=actor.employee)), texts, lambda row: row.last_used_at or row.created_at)
        aliases = list(Alias.objects.filter(visible))
    rules = _closest([row for row in notes if row.kind == RoleNoteKind.NOTE], texts, lambda row: row.reviewed_at)
    found = {}
    for phrase, meaning, row in (
            *((row.phrase, row.meaning, row) for row in aliases if row.status == AliasStatus.APPROVED),
            *((row.phrase, row.text, None) for row in notes if row.phrase),
            *((row.phrase, row.meaning, row) for row in aliases if row.status != AliasStatus.APPROVED)):
        if plain(phrase) in spoken:
            found[plain(phrase)] = (phrase, meaning, row)
    Memory.objects.filter(pk__in=[row.pk for row in habits]).update(last_used_at=now)
    Alias.objects.filter(pk__in=[row.pk for _, _, row in found.values() if row]).update(last_used_at=now)
    return Recall(tuple(row.text for row in rules), tuple(row.text for row in habits), tuple((phrase, meaning) for phrase, meaning, _ in found.values()),
                  tuple(row.text for row in latest_ways(notes)))
