"""验收通过、通过开发信改不回来：吩咐后面还跟着话的，先问一句，下面放按钮；点了再走一遍同一道判断，才出确认卡。

后面的话：认得出犹豫、认得出放心都试过，换一批没见过的句子照样漏（见 docs/superpowers/plans/2026-12-27-erp-assistant-details.md）。
所以只放几句固定的短话，整句对上才算，别的都问。
前面的话：有拿不准的字才问（D39）。多一道网，不是全拦住，换个说法会漏；后面还有点确认那一下。
"""
import json
import re

from datetime import datetime

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .asking_now import said_after, said_before, without_names
from .memory import Said, plain
from .prompts import as_material
from .proposals import KEEP
from .spoken import asked, requests, small_talk

VERIFY, LETTERS = "work-verify", "letters-approve"
# 按钮上的字，也是点了以后替他问的那一句。只有固定的字，不带他后面说的话
SENTENCES = {VERIFY: "现在就验收通过", LETTERS: "现在就通过开发信"}
QUOTED = 120  # 最多引他多少个字
REFUSED, ASKS, CARD = "不办", "先问", "出卡"

_UNIT = "(?:个|条|件|封|批|组|份|项|家|几[封件个组项家]|两[封件个组项家])"
_SETTLED = re.compile("|".join(f"(?:{phrase})" for phrase in (
    "(?:多?谢谢?|辛苦|麻烦)(?:你|他|她|他们|大家|xy)?(?:啦|了)?",  # 道谢
    "(?:你|他|她|他们|大家|xy)辛苦(?:啦|了)",  # 冯示例辛苦了
    "(?:我|都|也|全|已经|刚|刚刚|逐封|仔细|数|数量|内容|价格|标题|名单)*(?:看|核|查|点|数|对|读|检查|核对|确认|过目)(?:过|完)(?:了|一遍)?(?:没问题|没错)?",  # 我看过了
    "(?:数|数量|内容|东西|活|都|全|我|也)*(?:没问题|没毛病|没错|没意见|合格|对得上)(?:的|了)?",  # 数没问题
    "(?:那就|直接|就|都|全|全部|现在|马上|立刻|给(?:他|她|他们|xy))*(?:验收通过|通过|放行|过|发|发出去|发走|发掉|结掉)(?:了|吧|掉|了吧)?",  # 直接通过、现在就发
    f"(?:就|就是)?(?:xy|[a-z0-9]+)*的?(?:那|这){_UNIT}",  # 就王示例那批：只认系统里有的名字和单号
)), re.I)


# 吩咐前面的话。先去掉放心的、和看没看过没关系的，剩下的里面还有拿不准的字才问
_CALM = re.compile("|".join((
    "没(?:什么|啥|有)?(?:大|任何)?(?:问题|毛病|差错|错误?|意见|语病|出入|漏洞|讲究|挑的|可挑的|好挑的|好说的)", "没(?:什么|啥)(?:要|好|可)?(?:改|动|补|挑|说)的?(?:了)?",
    "没(?:写|算|点|数|标|弄|搞|报|填|看|对)?(?:错|漏|少|差|多)(?!看|核|点|数)(?:了|的)?", "不错|不赖|不差|差不多", "不(?:用|需要?|必)(?:再|去)?(?:一[封个条件]{1,2})?(?:改|看|等|核|查|动|问|管|点|返工|重做)[^，]{0,4}",
    "不等[^，]{0,4}了", "不(?:要紧|耽误|影响|碍事|少|止|超|缺|晚|急)", "别(?:再)?(?:拖|等|压|磨|耽误|卡|搁)[^，]{0,4}", "[^，]{0,2}(?:一|半)(?:根|个|支|条|件|张|米|套)(?:都|也)?不(?:少|差|缺|多)",
    "没(?:信号|网|电脑)|不方便(?:点|弄|操作|看手机)?|腾不(?:开|出)手?|走不开|回不(?:去|来)", "还没(?:下班|上班|走|睡|出门|放假|截止|过期|到期)", "(?:一直|上次|昨天|压着|积着|攒着)[^，]{0,4}没(?:发|处理|点|批|弄)[^，]{0,4}",
    "不是(?:外人|头一回|第一次)", "不(?:得了|得不|然)", "一点(?:儿|都|也)?不(?:含糊|马虎|差)", "一[封个条件根项]不(?:落|漏|少|差)", "挑不出(?:什么|啥|任何|半点)?(?:毛病|错|问题)", "错不了|不成问题|不改了",
    "(?<!应该)(?<!估计)(?<!大概)(?<!可能)不会(?:有)?错")))
_DOUBT = re.compile("没|不|未|好像|似乎|可能|大概|也许|估计|应该是|像是|说不定|有(?:点|些)?(?:问题|毛病|出入|疑问|蹊跷)|怕|担心|怀疑|纳闷|奇怪|心里|虚|犹豫|悬|够呛|吃力|只(?:粗略|大概|简单)?(?:看|抽|核|点|数|翻|扫)")


class AskFirst(ValidationError):
    """先问他一句，还不出卡；``action`` 是问的哪件事，按钮据此放。``ahead``、``tail`` 是他前面、后面说的。"""

    def __init__(self, action: str, tail: str = "", ahead: str = ""):
        said = [("你前面说了‘……’", f"他前面说的是：{as_material(_quoted(ahead))}")] if ahead else []
        said += [("后面又说了‘……’" if ahead else "你后面还说了‘……’", f"他后面说的是：{as_material(_quoted(tail))}")] if tail else []
        super().__init__(f"他{'前面说的像是还拿不准' if ahead else '吩咐完还说了别的话'}，这件事改不回来，先不出确认卡，也不用再调别的。只问他一句，原样引他说的："
                         f"“{'，'.join(ask for ask, _ in said)}，是{SENTENCES[action]}吗？”{''.join(words for _, words in said)}")
        self.action = action

    def noted(self) -> dict:
        """记在这一步的结果里：问的是哪件事、到什么时候为止算数。他答没答、答的是哪一问，只看这个，不看回答里的字。"""
        return {"error": str(self.detail[0]), "ask_first": self.action, "until": (timezone.now() + KEEP).isoformat()}


def _quoted(text: str) -> str:
    return text[:QUOTED] + ("……" if len(text) > QUOTED else "")


def judge(intent, *words: str, names=()) -> tuple[str, str]:
    """只看他说的话，不碰数据库：(不办、先问、出卡, 前面拿不准的、后面还说的)。``words`` 是他先后说的，两句以上时算上一次回答正等他补；``names`` 是认得的人名、厂名、料名。量句子也用它。"""
    said = Said(lambda text: text, words, names=names, offered=(intent.verb,) if len(words) > 1 else ())
    if not asked(said, intent.wants, listed_only=True, unless=intent.unless, **intent.how):
        return REFUSED, ""
    around = "；".join(filter(None, (doubted(said, intent), left(said, intent)))) if intent.final else ""
    return (ASKS, around) if around else (CARD, "")


def _order(said: Said, intent) -> str:
    """他吩咐的是哪一问：这一问，或者这一问只是来补是哪几件的，上一问。"""
    return next((text for text in reversed(said.words[-2:]) if requests(without_names(text, said.names), intent.wants, intent.unless, **intent.how)), "")


def _tidy(text: str) -> str:
    return re.sub(r"[\s，,。.！!；;]+$", "", text)


def doubted(said: Said, intent) -> str:
    """吩咐前面拿不准的那几小句，原话；没有的返回空的。"""
    text = _order(said, intent)
    masked, raw = (said_before(words, intent.wants, **intent.how) for words in (without_names(text, said.names), text))
    unsure = [bool(_DOUBT.search(_CALM.sub("", plain(clause)))) and not _SETTLED.fullmatch(plain(clause)) for clause in masked]
    if not any(unsure):
        return ""
    return _tidy("".join(clause for clause, doubt in zip(raw, unsure) if doubt) if len(raw) == len(masked) else text)  # 名字换成记号以后切得不一样的，引整句


def left(said: Said, intent) -> str:
    """吩咐说完以后还说了什么，原话；没有、或者只有那几句固定的短话，返回空的。"""
    text = _order(said, intent)
    if all(_SETTLED.fullmatch(plain(clause)) for clause in said_after(without_names(text, said.names), intent.wants, **intent.how)):
        return ""
    tail = "".join(said_after(text, intent.wants, **intent.how)) or text  # 名字换成记号以后才认得出的，引整句
    return _tidy(tail)


def check(said: Said, intent) -> None:
    """改不回来的事，出卡之前。点过按钮的，这一条算他已经答了。"""
    if said.settled != intent.action and any(around := (left(said, intent), doubted(said, intent))):
        raise AskFirst(intent.action, *around)


def only(said: Said, action: str) -> None:
    """点按钮问出来的那一问，借的是他原来那句话，只能办按钮上写的这一件。"""
    if said.settled and said.settled != action:
        raise ValidationError(f"他点的是“{SENTENCES[said.settled]}”，这一问只办这一件。别的事请他另外说。")


def asked_about(result) -> str:
    """这一步的结果是不是在让先问他；是的话，问的哪件事。和确认卡一样，过了时效就不算了。"""
    action = result.get("ask_first") if isinstance(result, dict) else None
    return action if isinstance(action, str) and action in SENTENCES and in_time(result.get("until")) else ""


def in_time(until) -> bool:
    """还没过时效。没有记时间的、读不出来的，一律当成过了。"""
    try:
        return datetime.fromisoformat(until) > timezone.now()
    except (TypeError, ValueError):  # 不是文字、不是时间、没有时区
        return False


def buttons(steps) -> list[dict]:
    until = {action: step.result["until"] for step in steps if (action := asked_about(step.result))}
    return [{"key": f"now-{action}", "title": SENTENCES[action], "ask": SENTENCES[action], "page": "", "number": "", "guide": "", "here": True, "until": moment, "used_at": None}
            for action, moment in until.items()]


def answered(turns: list[tuple[str, list[str]]], question: str) -> tuple[int, str] | None:
    """``turns`` 是前面每一问的（他说的话，工具结果）。这一问是不是在答“是现在就……吗”：答的第几问、哪件事。

    照着按钮上的字打也算，要整句对上；中间只应了声“对、好的”的不挡。过了时效的当成新的一问。
    """
    said = re.sub(r"[\s。.！!]+$", "", question.strip()).removesuffix("吧")  # 带问号的是在问，不去掉
    for at in range(len(turns) - 1, -1, -1):
        words, outputs = turns[at]
        for output in outputs:
            action = asked_about(_loads(output))
            if action and said == SENTENCES[action]:
                return at, action
        if not small_talk(words):
            return None
    return None


def _loads(output: str):
    try:
        return json.loads(output)
    except ValueError:
        return None
