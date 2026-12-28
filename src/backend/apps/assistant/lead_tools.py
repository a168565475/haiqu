"""获客四件事的工具：听清是哪几家、搜什么，拟成确认卡。编号由程序按他看得到的查，执行要他自己点。

线索、背调、来信、草稿里的字都是外面来的，前面读过的，只认词表里的说法（见 ``action_tools.OUTSIDE``）。
"""
import re
import unicodedata

from rest_framework.exceptions import ValidationError

from apps.outreach import guided, guided_sentence, search, unfit
from apps.outreach.countries import _NAMES as COUNTRY_WORDS
from apps.outreach.countries import COUNTRY_NAMES, country_code
from apps.outreach.models import LeadGrade, LeadStatus, SearchSettings, SequenceKind, UnfitReason
from apps.outreach.search_options import BUYER_TYPES, PRODUCTS

from . import lead_actions as acts
from .action_tools import Intent, all_together, can_any, check, offer
from .batch import Entry, Target, asks_which, check_one, check_together
from .grounding import normalize
from .leads import clean_name
from .memory import plain
from .pages import GoToPage, Missing
from .proposals import MOST, reason_of
from .spoken import made_of_his_words, said_numbers
from .tool_queries import Found

REVIEW_PAGE, SEARCH_PAGE, LEADS_PAGE = "开发信审核", "全球猎手", "获客客户列表"
SIGN_OFF = Intent(acts.APPROVE, "批量通过开发信", re.compile("通过|批准|放行|发出去|发出|发掉|发走|发送|(都|全部|一起|可以|直接|帮我|把.{1,30})发(了|吧|$)|(^|(?<=[封组批信些]))(都|也|就|可以)?发(了|吧|了吧|掉)?$"),
                  re.compile("(不要|不用|先不|先别|别|不能|暂不|还没)(再)?(通过|批准|发|放行)"), final=True)
MARK = {
    "UNFIT": Intent(acts.UNFIT, "标不合适", re.compile("不合适|不对口|标掉|不要了|不做了|不跟了|不用跟|不开发|排除|剔除|划掉|去掉|放弃|删掉|不对路"), re.compile("(不要|不用|先不|先别|别)(标|排除|剔除|划掉|去掉|放弃|删)|(尺寸|价格|价钱|颜色|款式?|型号|交期|时间|包装|数量).{0,16}不合适"), blames=True),
    "RESTORE": Intent(acts.RESTORE, "恢复客户", re.compile("恢复|重新(跟|开发|联系|做)|又合适|捡回来|标错"), re.compile("(不要|不用|先不|先别|别)恢复")),
}
WRITE = Intent(acts.WRITE, "写开发信", re.compile("(写|来|出|弄|搞|准备).{0,14}(信|邮件)|(信|邮件).{0,6}写|生成|起草|写(了|吧|一下|上)"), re.compile("(不要|不用|先不|先别|别)(再)?(写|生成)"))
SEARCH = Intent(acts.SEARCH, "搜索客户", re.compile("找|搜|挖|拓|开发.{0,8}(客户|市场)|再?来(一|几|两)?(批|些|几家)|(扒|捞).{0,3}(批|些|几家)"), re.compile("(不要|不用|先不|先别|别)(再)?(找|搜|挖)"))
_ALL_PENDING = re.compile("都|全部|所有|全发|待审核|写好的")
_APART = re.compile(r"[、，,/;；\s]+|和|跟|以及")  # “德国、法国和荷兰”写在一格里
# 他是怎么说这一种原因的；模型挑的种类对不上他的话，就放选项卡问他
REASON_WORDS = {
    UnfitReason.PEER: re.compile("同行|工厂|厂家|厂商|制造|生产商|自己(也|就)?(生产|做|造)|竞争|对手|跟我们一样"),
    UnfitReason.TOO_SMALL: re.compile("小|没几个人|[一两二三几\\d]个人|个体|夫妻|量(太|很|也)?(少|不大)|规模不"),
    UnfitReason.UNRELATED: re.compile("不(卖|做|经营|涉及|相关|对口|对路|搭界)|没有?(卖|做)|卖的(是|都)|做的(是|都)|对不上|没关系|无关|(产品|品类)不"),
    UnfitReason.COOPERATING: re.compile("合作|老客户|成交|已经(在做|下单|是客户|买)|在供货|下过单"),
}
LISTED = 200  # 选项最多查这么多家
COUNT = 20  # 没说找几家时，每个国家找几家
ANY_DIRECTION = ["IMPORT", "DIRECTORY"]  # 哪套现成指令都对不上的客户，从这两处找


def can_mark(actor) -> bool:
    return can_any(actor, MARK.values())


# ── 认是哪几家 ──


def by_name(rows, name, extra) -> dict[str, object]:
    """名字 → 那一条。同名的后面写上 ``extra``，还分不开就加编号的前几位，让他看得出是两条。"""
    groups: dict[str, list] = {}
    for row in rows:
        groups.setdefault(name(row), []).append(row)
    named = {}
    for title, same in groups.items():
        for row in same:
            label = title if len(same) == 1 else f"{title}（{extra(row) or str(row.pk)[:4]}）"
            named[label if label not in named else f"{label} {str(row.pk)[:4]}"] = row
    return named


def companies_by_name(actor) -> dict[str, object]:
    """他看得到的全部；办不了的也认得出来，才说得清为什么。可能有几千家，不算开发信进度。"""
    return _by_company(acts.visible(actor))


def companies_to_pick(actor, *stages: str, unfit: bool = False, **wanted) -> dict[str, object]:
    """选项卡上列的：开发信进度是 ``stages`` 里的，好客户在前。"""
    rows = acts.companies(actor).filter(**wanted, **({"letter_stage__in": stages} if stages else {}))
    return _by_company((rows.filter if unfit else rows.exclude)(status=LeadStatus.DISQUALIFIED).order_by("grade", "-updated_at")[:LISTED])


def _title(company) -> str:
    """和 ``find_leads`` 给模型的写法一样：去掉夹在名字里的联系方式。"""
    return clean_name(company.name, 100)


def _by_company(rows) -> dict[str, object]:
    return by_name(rows, _title, lambda company: COUNTRY_NAMES.get(company.country_code, ("", ""))[1])


def letters_by_name(actor) -> dict[str, object]:
    rows = acts.pending(actor).filter(kind=SequenceKind.STANDARD).select_related("contact__company").order_by("created_at")
    return by_name(rows, lambda row: _title(row.contact.company), lambda row: clean_name(row.contact.full_name, 40))


def _named(said, name: str, everyone):
    """这句话点到这家的名了没有：说了全名，或只说了前几个词、而能选的里面只有这一家是这样开头的。"""
    words, others = _words(name), [_words(other) for other in everyone]
    forms = [words, *(words[:count] for count in range(1, len(words)) if len("".join(words[:count])) >= 4 and sum(other[:count] == words[:count] for other in others) == 1)]
    # 要整个词对得上：说 Firm70 不算说了 Firm7
    patterns = [re.compile(rf"(?<![a-z0-9]){r'[\W_]*'.join(map(re.escape, form))}(?![a-z0-9])") for form in forms if len("".join(form)) >= 2]
    masked = plain(said.mask(name))
    return lambda text: any(pattern.search(_fold(text)) for pattern in patterns) or (len(masked) >= 2 and masked != plain(name) and masked in plain(text))


def _words(name: str) -> list[str]:
    return re.findall(r"[^\W_]+", _fold(name))


def _fold(text: str) -> str:
    """不分大小写和重音：Krüger 常打成 kruger。"""
    return "".join(char for char in unicodedata.normalize("NFKD", normalize(text).lower()) if not unicodedata.combining(char))


def _match(names: list[str], rows: dict[str, object], lacking: str) -> list[str]:
    found = []
    for name in dict.fromkeys(names):
        wanted = plain(_fold(name))
        near = [real for real in rows if plain(_fold(real)) == wanted] or [real for real in rows if wanted and wanted in plain(_fold(real))]
        if not near:  # 点了名又没有的，直说；不拿别的几家让他选
            raise ValidationError(f"没有找到“{name}”：{lacking}。")
        if len(near) > 1:
            raise Missing("companies", f"“{name}”对得上几家：{'、'.join(near[:5])}。先问他是哪一家。", f"“{name}”对得上几家。")
        found.append(near[0])
    return list(dict.fromkeys(found))


def _which(actor, intent: Intent, names: list[str], rows: dict[str, object], lacking: str = "可能名字不对，或不归他管") -> list:
    """返回他说的那几条。名字是模型报的，要核对他真的指了这几家。"""
    said = actor.said
    if not names:
        raise Missing("companies", "还缺是哪几家，先问他。")
    found = _match(names, rows, lacking)
    if not all(said.picked(intent.action, "companies", name) for name in found):
        targets = [Target(Entry(str(rows[name].pk), name), _named(said, name, rows)) for name in found]
        around = plain(" ".join((said.shown, *said.listed)))
        known = [Entry(str(row.pk), name) for name, row in rows.items() if plain(said.mask(name)) in around]
        if len(targets) == 1:
            if not (any(targets[0].named(text) for text in said.words) or said.showed(found[0]) or plain(found[0]) in plain(said.page)):
                raise Missing("companies", f"他没有说过“{found[0]}”。请先告诉他是哪一家，等他确认。")
            check_one(said, targets[0], known)
        else:
            with asks_which("companies"):
                check_together(said, intent, targets, known, by_quote=actor.by_quote)
    return [rows[name] for name in found]


def _his_own(actor, field: str, text: str) -> str:
    """只能用他的原话。选项卡上选的也算他给的。"""
    text = " ".join((text or "").split())
    if text and not made_of_his_words(actor.said, text):
        raise ValidationError(f"{field} 里有他没说过的字。只能照抄他的话，没说就不填。")
    return text


def _able(rows, look, name) -> None:
    """先看办不办得了，再问别的。几家里有办得了的就往下走，办不了的写在卡上。"""
    problems = []
    for row in rows:
        try:
            look(row)
        except ValidationError as exc:
            problems.append(f"{name(row)}：{reason_of(exc)}")
    if rows and len(problems) == len(rows):
        raise ValidationError("；".join(problems))


# ── 标不合适、恢复 ──


def _can_mark(change: str):
    def look(company) -> None:
        if change == "RESTORE":
            if company.status != LeadStatus.DISQUALIFIED:
                raise ValidationError(f"没有标不合适，现在是“{company.get_status_display()}”，不用恢复。")
        elif company.status == LeadStatus.DISQUALIFIED:
            raise ValidationError("已经标过不合适了，不用再标。")
        else:
            unfit.check(company, UnfitReason.PEER)

    return look


def _says_the_same(note: str, reason: str) -> bool:
    """“规模太小了、是同行”和选的那个原因是一句话，卡上不写两遍。"""
    note, label = plain(note), UnfitReason(reason).label
    return reason != UnfitReason.OTHER and (len(note.replace(label, "")) <= 2 or note.strip("是了") in label)


def mark_leads(actor, args) -> Found:
    change = args["change"]
    intent = MARK[change]
    check(actor, intent)

    def which() -> list:
        rows = _which(actor, intent, args.get("companies", []), companies_by_name(actor))
        _able(rows, _can_mark(change), _title)
        return rows

    def why() -> dict:
        if change == "RESTORE":
            return {}
        reason, note = args.get("reason", ""), _his_own(actor, "note", args.get("note", ""))
        if not reason:
            raise Missing("reason", "还缺为什么不合适，先问他是哪一种。")
        if reason == UnfitReason.OTHER and not note:
            raise Missing("note", "选“其他”要写一句原因，先问他。")
        if not (reason == UnfitReason.OTHER or actor.said.picked(acts.UNFIT, "reason", reason) or REASON_WORDS[reason].search(plain(" ".join(actor.said.words[-2:])))):
            raise Missing("reason", f"他没有说是“{UnfitReason(reason).label}”。不要替他挑，先问他是哪一种。")
        return {"reason": reason, "note": "" if _says_the_same(note, reason) else note[:unfit.NOTE_MAX]}

    companies, parameters = all_together(which, why)
    return offer(actor, intent, [(company.pk, _title(company)) for company in companies], parameters)


# ── 写开发信 ──


def not_written(actor) -> dict[str, object]:
    """还没写过、没标不合适、不是排除级的。"""
    return companies_to_pick(actor, "", grade__in=[grade for grade in ("", *LeadGrade.values) if grade != LeadGrade.EXCLUDE])


def write_letters(actor, args) -> Found:
    check(actor, WRITE)
    if not args.get("companies") and not not_written(actor):
        raise GoToPage("现在没有还没写过开发信的客户。", LEADS_PAGE)
    companies = _which(actor, WRITE, args.get("companies", []), companies_by_name(actor))
    return offer(actor, WRITE, [(company.pk, _title(company)) for company in companies], {})


# ── 通过 ──


def approve_letters(actor, args) -> Found:
    check(actor, SIGN_OFF)
    standard = letters_by_name(actor)
    supers = [_title(row.contact.company) for row in acts.pending(actor).filter(kind=SequenceKind.SUPER).select_related("contact__company")]
    names = args.get("companies", [])
    if not standard:
        raise GoToPage(f"没有等着通过的标准开发信；有 {len(supers)} 组超级开发信，要逐封审核，不能整批通过。", REVIEW_PAGE) if supers else ValidationError("现在没有等他审核的开发信。")
    if names and all(any(plain(name) in plain(one) for one in supers) and not any(plain(name) in plain(one) for one in standard) for name in names):
        raise GoToPage("这是超级开发信，要逐封审核，不能整批通过。", REVIEW_PAGE)
    everything = not names and args.get("all") and _ALL_PENDING.search(plain(actor.said.words[-1]))
    rows = list(standard.values()) if everything else _which(actor, SIGN_OFF, names, standard, "没有等他审核的标准开发信，或不归他管")
    outside = {name: count for name, count in (("left", len(rows) - MOST), ("supers", len(supers))) if count > 0}  # 没放进来的，卡上写明
    return offer(actor, SIGN_OFF, [(row.pk, _title(row.contact.company)) for row in rows[:MOST]], outside)


# ── 开始搜索 ──


def _countries(actor, words: list[str]) -> list[str]:
    if not words:
        raise Missing("countries", "还缺找哪个国家的，先问他。")
    codes, spoken = [], plain(" ".join(actor.said.words))
    for word in [part for word in words for part in ([word] if country_code(word) in COUNTRY_WORDS else _APART.split(word)) if part]:
        code = country_code(word)
        if code not in COUNTRY_WORDS:
            raise Missing("countries", f"认不出“{word}”是哪个国家，先问他。", f"认不出“{word}”是哪个国家。")
        if not (actor.said.picked(acts.SEARCH, "countries", word) or any(plain(name) in spoken for name in COUNTRY_WORDS[code] if len(plain(name)) > 1)):
            raise Missing("countries", f"他没有说过“{word}”，先问他要哪个国家的。")
        codes.append(code)
    return list(dict.fromkeys(codes))


def _known_words(words: list[str], table) -> tuple[list[str], bool]:
    """（对应的英文词，是不是每个都对得上）。中文、英文都认。"""
    known = {plain(text): english for english, chinese, _ in table for text in (english, chinese)}
    found = [known.get(plain(word)) for word in words]
    return list(dict.fromkeys(word for word in found if word)), all(found)


def _whom(actor, args, presets: list[dict]) -> dict:
    """找哪一类客户、主推什么。选了现成的一套就用它；他自己说的，对得上词表就直接用，对不上再请模型认一遍他的原话。"""
    kind = " ".join(args.get("kind", "").split())
    preset = next((row for row in presets if plain(kind) in (plain(row["name"]), plain(row["id"]))), None)
    if not kind:
        raise Missing("kind", "还缺找哪一类客户，先问他。")
    if not (actor.said.picked(acts.SEARCH, "kind", kind) or made_of_his_words(actor.said, kind)):
        raise Missing("kind", f"他没有说过要找“{kind}”，先问他要找哪一类客户。")
    products, details = [_his_own(actor, "products", word) for word in args.get("products", [])], _his_own(actor, "details", args.get("details", ""))
    buyers, clear = ([], True) if preset else _known_words([kind], BUYER_TYPES)
    goods, listed = _known_words(products, PRODUCTS)
    found = {} if clear and listed and not details else guided_sentence.parse("，".join(filter(None, (f"找{kind}", f"主推{'、'.join(products)}" if products else "", details))))
    buyers = buyers or ([] if preset else found.get("buyer_types", []))
    if preset is None and not buyers:
        raise Missing("kind", f"认不出“{kind}”是哪一类客户，先问他。", f"认不出“{kind}”是哪一类客户。")
    near = guided_sentence._preset(buyers, presets) if buyers else ""
    base = preset or next((row for row in presets if row["id"] == near), {"id": "", "products": presets[0]["products"] if presets else [], "size": "ANY", "pains": [], "directions": ANY_DIRECTION})
    return {"preset": base["id"], "buyer_types": buyers or base["buyer_types"], "products": (goods if listed else []) or found.get("products") or base["products"],
            **{name: found.get(name) or base[name] for name in ("size", "pains", "directions")}, "note": found.get("note", "")}


def start_search(actor, args) -> Found:
    check(actor, SEARCH)
    try:
        search.ready_channel()
        guided.check_queue(1, guided.waiting(actor.employee))
    except ValidationError as exc:  # 渠道停了、到上限了：直说，不用再问他要搜什么
        raise GoToPage(reason_of(exc), SEARCH_PAGE) from None
    markets, whom = all_together(lambda: _countries(actor, args.get("countries", [])), lambda: _whom(actor, args, SearchSettings.load().guided_presets))
    count = args.get("count")
    if count is not None and count not in said_numbers(actor.said.words):
        raise ValidationError(f"他没有说过每个国家找 {count} 家。没说就不填，会按 {COUNT} 家。")
    request = {"markets": markets, "count": count or COUNT, **whom}
    try:
        request = acts.search_request(request)
    except ValidationError as exc:
        raise ValidationError(reason_of(exc)) from None
    return offer(actor, SEARCH, [(None, guided.short(request))], request)
