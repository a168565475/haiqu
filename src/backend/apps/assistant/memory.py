"""记住习惯和叫法。写之前核对来源：只收本人在这次对话里说过的话，查询结果、备注、文件里的文字记不进来。"""
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Alias, AliasStatus, Memory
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


def plain(text: str) -> str:
    """只留字、数字和规格里的符号，好比对原话：标点、空格、全角半角都不算差别。"""
    text = unicodedata.normalize("NFKC", text).lower().replace("×", "*")
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[^\w.*#]|_", "", text)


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

    def _in(self, text: str, sources: Sequence[str]) -> bool:
        text = plain(self.mask(text))
        return bool(text) and any(text in plain(source) for source in sources)

    def has(self, text: str) -> bool:
        return self._in(text, self.words)

    def showed(self, text: str) -> bool:
        return self._in(text, [self.shown])

    def has_name(self, text: str) -> bool:
        """名称可以分几次说，每个词都要是他说过的；或者他刚选中了上一次回答里列出的。"""
        parts = [part for part in _SPLIT.split(text) if part]
        now = plain(self.words[-1]) if self.words else ""
        picked = len(now) <= _PICK_CHARS and _PICK.search(now)
        return bool(parts) and all(self.has(part) or (picked and self.showed(part)) for part in parts)


@dataclass(frozen=True)
class Recall:
    habits: tuple[str, ...] = ()
    aliases: tuple[tuple[str, str], ...] = field(default=())


def check_content(text: str, mask: Callable[[str], str]) -> None:
    if _MONEY.search(text):
        raise ValidationError("价格、工资这类内容不记。")
    if any(label in mask(text) for label in _CONTACT):
        raise ValidationError("电话、邮箱、证件号不记。")
    if _DOCUMENT.search(text) or _STATE.search(text):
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
    rows[0].delete()
    return Found({"forgotten": text})


def _pairs(text: str) -> set[str]:
    text = plain(text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def recall(actor, texts: Sequence[str]) -> Recall:
    """这一问要带上的：习惯最多 20 条，叫法只带话里出现的。管理员测试时只有全厂叫法。"""
    now, spoken = timezone.now(), plain(" ".join(texts))
    own = Memory.objects.none() if actor.tester_id is not None else Memory.objects.filter(employee=actor.employee)
    habits = list(own)
    if len(habits) > SHOWN_HABITS:
        pairs = _pairs(" ".join(texts))
        habits.sort(key=lambda row: (-len(_pairs(row.text) & pairs), -(row.last_used_at or row.created_at).timestamp()))
        habits = habits[:SHOWN_HABITS]
    visible = Q(status=AliasStatus.APPROVED)
    if actor.tester_id is None:
        visible |= Q(employee=actor.employee)
    found = {}
    for row in sorted(Alias.objects.filter(visible), key=lambda row: row.status != AliasStatus.APPROVED):
        if plain(row.phrase) in spoken:
            found[plain(row.phrase)] = row  # 本人的排在后面，盖过全厂的
    Memory.objects.filter(pk__in=[row.pk for row in habits]).update(last_used_at=now)
    Alias.objects.filter(pk__in=[row.pk for row in found.values()]).update(last_used_at=now)
    return Recall(tuple(row.text for row in habits), tuple((row.phrase, row.meaning) for row in found.values()))
