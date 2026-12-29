"""做法沉淀：办成一件事，记下先查了哪几样、最后办了什么；同一岗位常这么做的，拼成一句话交给管理员审核。

只记程序登记的名字。原话、单号、客户、数量、价格不进 ``assistant_way``，也不连到那一问。
没有通过审核的一律不生效；通过了也只是告诉模型常见的先后、把按钮排前一点，不算他说要办，见 ``action_tools.requested``。
"""
import logging
import re
from collections import Counter
from collections.abc import Iterable
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import EmployeeRoleAssignment, RoleProfile

from . import features
from .models import AssistantSettings, Draft, Proposal, ProposalStatus, RoleNote, RoleNoteKind, RoleNoteStatus, Turn, TurnStatus, Way

logger = logging.getLogger(__name__)
KEEP = timedelta(days=180)
WINDOW = timedelta(days=30)  # 看最近多久的
TIMES, PEOPLE = 3, 2  # 出现几次、来自几个人才提
CHAIN, WITHIN = 5, timedelta(minutes=30)  # 一串最多几问、多久以内
PER_ROLE = 10
LINE = 80  # 那句话最多几个字；一口气查了太多样的，不算常见的先后
OFTEN = 3  # 自己点过几次的按钮才排前面
EXAMPLES = 3

# 查了什么，写进那句话里的说法
QUERIES = {
    "find_tasks": "生产任务", "production_progress": "生产进度", "production_overview": "今日总览", "delivery_risks": "交期风险", "material_shortages": "缺料",
    "outsourcing_status": "外发", "workforce_today": "出勤报工", "find_reports": "报工", "find_stock": "库存", "purchase_arrivals": "采购到货", "purchase_needs": "没下单的料",
    "bom_lines": "BOM 用料", "my_todos": "自己的待办", "run_flow": "固定检查", "factory_work": "安排的工作", "search_library": "公司资料",
    "find_leads": "线索客户", "lead_detail": "客户背调", "lead_mails": "来往邮件", "read_file": "上传的文件", "search_web": "网上的资料",
}
LOCATES = "find_tasks"  # 多半只是先认出是哪张单，还查了别的就不算，免得同一种做法拆成两种
# 办了什么。前面的是确认卡的操作，后面几样没有确认卡
RETURNED, WATCH, SCHEDULE = "work-return", "watch", "schedule"
DEEDS = {
    "task-pause": "暂停生产任务", "task-resume": "恢复生产任务", "schedule-create": "建排产", "tube-create": "建喷塑外发单", "wage-decide": "审核工价", "wage-hand-in": "工价交审批", "wage-withdraw": "撤回工价", "punch-submit": "核实打卡报工",
    "work-create": "派工作", "work-update": "改安排", "work-remind": "催办", "work-verify": "验收工作", RETURNED: "退回工作",
    "lead-search": "搜索客户", "letters-approve": "通过开发信", "leads-unfit": "标不合适", "leads-restore": "恢复客户", "letters-write": "写开发信",
    "form-PURCHASE": "开采购单", "form-ISSUE": "开领料单", WATCH: "让智能体盯着", SCHEDULE: "定时报",
}


def is_on() -> bool:
    return features.is_on(features.LEARNED_WAYS, AssistantSettings.load().disabled_tools)


# ── 记 ──


def _pressed(before: Turn, after: Turn) -> str:
    """``after`` 是不是点了 ``before`` 下面的按钮问出来的；是哪个按钮。"""
    return next((row["key"] for row in before.followups or [] if row["used_at"] and row["ask"] and row["ask"] == after.question), "")


def _chain(turn: Turn) -> tuple[list[Turn], list[str]]:
    """由按钮连起来的几问，加上最前面那一问；和点过的按钮。选项卡在同一问里选，不用另外连。"""
    turns, clicked = [turn], []
    for before in turn.conversation.turns.filter(number__lt=turn.number).order_by("-number")[:CHAIN - 1]:
        key = _pressed(before, turns[0])
        if not key or turn.created_at - before.created_at > WITHIN:
            break
        turns.insert(0, before)
        clicked.insert(0, key)
    return turns, clicked


def _looked_at(turns: Iterable[Turn]) -> list[str]:
    names = list(dict.fromkeys(step.tool for turn in turns for step in turn.steps.all() if step.succeeded and step.tool in QUERIES))
    return [name for name in names if name != LOCATES] or names


def _roles(employee_id) -> list[str]:
    from apps.access_control.selectors import current_assignments
    from apps.organizations.models import Employee

    return list(current_assignments(Employee.objects.get(pk=employee_id)).values_list("role_profile__role_code", flat=True).distinct())


def record(turn: Turn | None, action: str) -> None:
    """办成了一件事。记不下来不影响已经办成的。管理员用别人的身份测试的、一样都没有查就办的，不记。"""
    if turn is None or action not in DEEDS or turn.conversation.tested_by_id is not None or not is_on():
        return
    from .followups import NEEDS  # 只留还登记着的按钮

    try:
        with transaction.atomic():
            turns, clicked = _chain(turn)
            tools = _looked_at(turns)
            if tools:
                who = turn.conversation.employee_id
                clicked = [key for key in clicked if key in NEEDS]
                Way.objects.bulk_create(Way(employee_id=who, role_code=code, tools=tools, action=action, clicked=clicked) for code in _roles(who))
    except Exception:  # noqa: BLE001
        logger.exception("办成的事没有记下来 turn=%s", turn.pk)


def deed_of(proposal: Proposal) -> str:
    """验收和退回是同一个操作，常见的先后不一样，分开记。"""
    item = proposal.items.first()
    return RETURNED if proposal.action == "work-verify" and item and item.parameters.get("decision") == "return" else proposal.action


def carried_out(proposal: Proposal) -> None:
    """确认卡办成了。撤回的不算；一件事分几批办的，只记第一批。"""
    same = Proposal.objects.filter(turn_id=proposal.turn_id, action=proposal.action, status=ProposalStatus.DONE, reverses=None).exclude(pk=proposal.pk)
    if proposal.reverses_id is None and proposal.turn_id and not same.exists():
        record(proposal.turn, deed_of(proposal))


def set_up(turn: Turn) -> None:
    """点按钮让它盯着、定时报，建成了。他自己打字要的不算：前面没有按钮连着，看不出是接着什么来的。"""
    made = [action for action, rows in ((WATCH, turn.watches), (SCHEDULE, turn.schedules)) if rows.exists()]
    if made and _chain(turn)[1]:
        for action in made:
            record(turn, action)


# ── 提 ──


def sentence(role: str, tools: list[str], action: str) -> str:
    first, *rest = (QUERIES[name] for name in tools)
    return f"{role}查完{first}后，常接着" + (f"看{'、'.join(rest)}，再" if rest else "") + f"{DEEDS[action]}。"


def _structure(row) -> tuple:
    return row["role"], tuple(row["tools"]), row["action"]


def suggest(now=None) -> int:
    """同一岗位、同一串，次数和人数都够的，拼成一句等管理员审核。提过的不管后来怎么样都不再提。返回提了几条。"""
    if not is_on():
        return 0
    groups: dict[tuple, list[Way]] = {}
    for way in Way.objects.filter(created_at__gte=(now or timezone.now()) - WINDOW):
        groups.setdefault((way.role_code, tuple(way.tools), way.action), []).append(way)
    ready = {key: ways for key, ways in groups.items() if len(ways) >= TIMES and len({way.employee_id for way in ways}) >= PEOPLE
             and set(key[1]) <= QUERIES.keys() and key[2] in DEEDS}
    if not ready:
        return 0
    with transaction.atomic():
        AssistantSettings.objects.select_for_update().get(pk=AssistantSettings.load().pk)
        known = [note.way for note in RoleNote.objects.filter(kind=RoleNoteKind.WAY)]
        told = {_structure(way) for way in known}
        live = Counter(note.way["role"] for note in RoleNote.objects.filter(kind=RoleNoteKind.WAY, status__in=[RoleNoteStatus.PROPOSED, RoleNoteStatus.APPROVED]))
        roles = {role.role_code: role for role in RoleProfile.objects.filter(role_code__in={key[0] for key in ready}, archived_at__isnull=True)}
        made = 0
        for key, ways in sorted(ready.items(), key=lambda pair: (-len(pair[1]), pair[0])):
            code, tools, action = key
            if key in told or code not in roles or live[code] >= PER_ROLE or len(text := sentence(roles[code].display_name, list(tools), action)) > LINE:
                continue
            clicks = Counter(name for way in ways for name in set(way.clicked))
            note = RoleNote.objects.create(kind=RoleNoteKind.WAY, text=text, status=RoleNoteStatus.PROPOSED,
                                           way={"role": code, "tools": list(tools), "action": action, "clicked": sorted(name for name, count in clicks.items() if count * 2 >= len(ways))})
            note.roles.set([roles[code]])
            live[code] += 1
            made += 1
    return made


# ── 给管理员看 ──


def seen(note: RoleNote, now=None) -> str:
    """最近 30 天出现了几次、几个人。"""
    if note.way is None:
        return ""
    rows = Way.objects.filter(created_at__gte=(now or timezone.now()) - WINDOW, role_code=note.way["role"], tools=note.way["tools"], action=note.way["action"])
    people = rows.order_by().values("employee_id").distinct().count()
    return f"最近 30 天出现 {rows.count()} 次，{people} 个人" if people else "最近 30 天没有再出现"


def _done_since(since, turns) -> Iterable[tuple[Turn, str]]:
    for proposal in Proposal.objects.filter(turn__conversation__turns__in=turns, status=ProposalStatus.DONE, reverses=None, finished_at__gte=since).distinct().prefetch_related("items"):
        yield proposal.turn, deed_of(proposal)
    for draft in Draft.objects.filter(turn__conversation__turns__in=turns, created_at__gte=since).exclude(saved_numbers=[]).distinct():
        yield draft.turn, f"form-{draft.form}"
    for action, made in ((WATCH, "watches"), (SCHEDULE, "schedules")):
        for turn in Turn.objects.filter(conversation__turns__in=turns, created_at__gte=since, **{f"{made}__isnull": False}).distinct():
            if _chain(turn)[1]:
                yield turn, action


def examples(note: RoleNote, now=None) -> list[str]:
    """点了“有用”的那几问里，和这条做法对得上的，去掉名字和单号后给两句。现找现给，不存：他取消了、删了对话，这里就没有了。"""
    if note.way is None or not is_on():
        return []
    now = now or timezone.now()
    since = now - WINDOW
    people = EmployeeRoleAssignment.objects.filter(role_profile__role_code=note.way["role"], effective_from__lte=now).filter(
        Q(effective_to__isnull=True) | Q(effective_to__gt=now)).values("employee_id")
    useful = Turn.objects.filter(useful_at__gte=since, conversation__employee__in=people, conversation__tested_by=None)
    found: dict[str, None] = {}
    clean = None  # 要读全部名字，对得上才建
    for turn, action in _done_since(since, useful):
        if action != note.way["action"]:
            continue
        turns, _ = _chain(turn)
        if _looked_at(turns) != note.way["tools"] or _heard_from_outside(turn.conversation):
            continue
        clean = clean or Anonymous()
        for one in turns:
            if one.useful_at and (text := clean(one.question)):
                found[text] = None
        if len(found) >= EXAMPLES:
            break
    return list(found)[:EXAMPLES]


def _heard_from_outside(conversation) -> bool:
    """这段对话里有没有文件、邮件、消息、网页里的字，和 ``runner._from_outside`` 看的是同几样。有的话他的问法可能是照着抄的，不拿来当例子。"""
    from .action_tools import OUTSIDE

    turns = conversation.turns
    return turns.filter(about__isnull=False).exists() or conversation.files.exists() or turns.filter(steps__tool__in=OUTSIDE).exists()


class Anonymous:
    """问法去掉认得的名字（``names.py`` 那一套，加上供应商、客户和线索公司）、英文名、单号、数字、电话和邮箱。去完没剩什么的不要。"""

    LONGEST = 60
    _CODE = re.compile(r"[A-Za-z]*-?\d[\dA-Za-z.,，\-/×*%]*(?<![,，.])")
    _LATIN = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ&.'’\-]*(?:\s+[A-Za-zÀ-ÿ&][A-Za-zÀ-ÿ&.'’\-]*)*")
    _NUMBER = "零〇一二两三四五六七八九十百千万亿壹贰叁肆伍陆柒捌玖拾佰仟"
    _MONEY = re.compile(rf"[{_NUMBER}半几…]+(?:块|元|毛|角|分钱)钱?(?:[{_NUMBER}半…]+(?:毛|角|分)?)?")  # 三块五、四十五元六角、五毛
    _COUNT = re.compile(rf"[{_NUMBER}]{{2,}}|[{_NUMBER}](?=[来多几]?[个件根支条套张只箱包卷米吨台块片斤克家车把份批单倍折成天号])")  # 宁可多去，只是给管理员看个大概
    _FULL_WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F) if chr(code) not in "，！？：；（）"}
    _MASKED = re.compile(r"客户\s*#\s*\d+|\[(?:电话|邮箱|证件号)\]")
    _KEPT = {"bom", "erp", "excel", "ok"}

    def __init__(self):
        from apps.organizations.models import Employee
        from apps.outreach.models import LeadCompany
        from apps.outsourcing.models import OutsourcingFactory
        from apps.procurement.models import Supplier

        from .names import known_names
        from .redactor import Redactor

        # known_names 隔 10 分钟才更新，人名和厂名这里再取一遍现在的
        names = {*known_names(), *Employee.objects.values_list("display_name", flat=True), *OutsourcingFactory.objects.values_list("name", flat=True),
                 *Supplier.objects.values_list("supplier_name", flat=True), *LeadCompany.objects.values_list("name", flat=True)}
        known = sorted((re.escape(name.strip()) for name in names if len(name.strip()) >= 2), key=len, reverse=True)
        self.names = re.compile("|".join(known)) if known else None
        self.mask = Redactor.from_database().mask

    def __call__(self, text: str) -> str:
        text = self._MASKED.sub("某某", self.mask(" ".join(text.translate(self._FULL_WIDTH).split())))
        if self.names:
            text = self.names.sub("某某", text)
        text = self._CODE.sub("…", text)
        text = self._LATIN.sub(lambda found: found[0] if found[0].lower() in self._KEPT else "某某", text)
        text = self._COUNT.sub("…", self._MONEY.sub("…", text))
        return text[:self.LONGEST] if len(re.findall("[一-鿿]", text.replace("某某", ""))) >= 4 else ""


# ── 用 ──


def buttons_first(employee, *, tested: bool = False) -> tuple[list[str], list[str]]:
    """哪些下一步按钮排前面：（他自己点得多的，这个岗位的做法里有的）。管理员测试时不看这位员工个人的。"""
    if not is_on():
        return [], []
    own: Counter = Counter()
    if not tested:
        rows = Turn.objects.filter(conversation__employee=employee, conversation__tested_by=None, status=TurnStatus.DONE, created_at__gte=timezone.now() - WINDOW,
                                   followups__isnull=False).exclude(followups=[]).values_list("followups", flat=True)
        own.update(button["key"] for buttons in rows for button in buttons if button["used_at"])
    return [key for key, count in own.most_common() if count >= OFTEN], _from_ways(employee)


def _from_ways(employee) -> list[str]:
    from .followups import LEADS_TO
    from .role_notes import for_employee, latest_ways

    if not AssistantSettings.load().role_notes_enabled:
        return []
    ways = [note.way for note in latest_ways(for_employee(employee)) if note.way]
    return list(dict.fromkeys(key for way in ways for key in (*way["clicked"], *(key for tool in way["tools"][1:] for key in LEADS_TO.get(tool, ())))))


def clean_up(now) -> None:
    Way.objects.filter(created_at__lt=now - KEEP).delete()
