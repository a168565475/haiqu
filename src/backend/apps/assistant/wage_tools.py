"""工价的卡：审核（批准、退回）、交审批、撤回。这里只找出是哪一份。

工序、计件方式、单价由页面直接从工价方案的接口取来放在卡上，不经过这里，模型一个数都看不到。按钮由他在卡上点，见 ``proposals.decide``。
"""
import re
from collections.abc import Callable
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from apps.access_control.module_policy import has_permission
from apps.assistant_api.write_actions import perform
from apps.assistant_api.write_wages import DECIDE, HAND_IN

from .action_tools import Intent, can_any, check, offer
from .memory import plain
from .pages import WAGES, GoToPage, Missing, as_page
from .reasons import as_he_said
from .spoken import knows_material, knows_task
from .tool_queries import Found

REVIEW = Intent("wage-decide", "审核工价", re.compile("审|批|签(掉|了|字|一下|$)|[拿调找]出?来|同意|通过|放行|退回|退掉|退给|打回|驳回|不同意|给.{0,6}过了?$"),
                re.compile("(不要|不用|先不|先别|别|暂不)(急着)?(审|批|退|通过)|几级|几天|多久|流程|撤回|交上去|(交|报|送|递|提交?).{0,3}审"))
SUBMIT = Intent("wage-hand-in", "把工价交审批", re.compile("交上去|交审|交了|交给|交一?下|提交|提上去|送审|送上去|报审|报上去|递上去|上报|(给|让|请)厂长(审|批)|交吧?$"),
                re.compile("(不要|不用|先不|先别|别|暂不|还没)(急着)?(交|提|送|报)|交了(没|吗|几)|撤回|几级|几天|多久|流程"))
WITHDRAW = Intent("wage-withdraw", "撤回工价", re.compile("撤回|撤下|撤掉|撤了|撤一下|收回|拿回来|要回来|抽回|拉回来"),
                  re.compile("(不要|不用|先不|先别|别|暂不)(急着)?(撤|收回|拿回)"))
CHANGES = {"SUBMIT": SUBMIT, "WITHDRAW": WITHDRAW}
READ = 100  # 一次最多列这么多
WAITS_FOR = {"DRAFT": "还没交上去", "PENDING_APPROVAL": "等厂长批", "PENDING_FINAL": "等总经理批", "RETURNED": "退回了，还没重新交"}
RETURNED = "退回原因"  # 别人写的，里面可能有价钱：只给页面，不给模型


def may_decide(actor) -> bool:
    return has_permission(actor, DECIDE)


def may_hand_in(actor) -> bool:
    return has_permission(actor, HAND_IN)


def can_review(actor) -> bool:
    return can_any(actor, [REVIEW])


def can_hand_in(actor) -> bool:
    return can_any(actor, CHANGES.values())


# ── 找是哪一份 ──


def _listed(actor, **query) -> list[dict]:
    """和工价方案页同一份清单；只留说得出口的几样，单价、合计都不带出来。"""
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    with as_page(actor, WageSchemeViewSet, "list", "本人没有查看工价方案的权限。") as view:
        actor.query_params = {"page_size": str(READ), "ordering": "updated_at", **{key: value for key, value in query.items() if value}}
        try:
            rows = view.list(actor).data["data"]
        finally:
            actor.query_params = {}
    return [{"id": row["id"], "task_number": row["production_task"]["task_number"], "product": row["product"]["name"], "workshop": row["workshop"]["name"],
             "craft": row["scope_craft"]["name"], "change": bool(row["parent_scheme"]), "by": row["created_by"], "status": row["status"], "status_label": row["status_display"],
             "can_decide": row["can_decide"], "can_withdraw": row["can_withdraw"]} for row in rows]


def waiting(actor, number: str = "") -> list[dict]:
    """现在轮到他本人批的，久的在前。"""
    return [row for row in _listed(actor, status="TO_APPROVE", task_number=number) if row["can_decide"]]


def drafts(actor, number: str = "") -> list[dict]:
    """还没交的，和退回来改完了的。"""
    return [row for status in ("RETURNED", "DRAFT") for row in _listed(actor, status=status, task_number=number)] if may_hand_in(actor) else []


def handed_in(actor, number: str = "") -> list[dict]:
    """他本人交上去、还没批完的。"""
    return [row for status in ("PENDING_APPROVAL", "PENDING_FINAL") for row in _listed(actor, status=status, task_number=number) if row["can_withdraw"]]


@dataclass(frozen=True)
class Kind:
    find: Callable[[object, str], list[dict]]
    none: str  # 一份都没有时怎么说
    what: str  # “有几份……”
    ask: str  # 有几份时问哪一份


KINDS = {
    REVIEW.action: Kind(waiting, "等他批的工价", "等他批", "审哪一份"),
    SUBMIT.action: Kind(drafts, "还没交的工价", "还没交", "交哪一份"),
    WITHDRAW.action: Kind(handed_in, "他交上去、还没批完的工价", "能撤回", "撤回哪一份"),
}


def label(row: dict) -> str:
    return f"{row['product']} · {row['craft']}"


def note(row: dict) -> str:
    return " · ".join((row["workshop"], "改工价" if row["change"] else "新工价", *(["退回来的"] if row["status"] == "RETURNED" else []), f"{row['by']}做的"))


def standing(actor, number: str) -> str:
    """这张单的工价各到哪一步了；没有工价方案、或本人看不到的，返回空的。"""
    return "；".join(f"{row['craft']} {WAITS_FOR.get(row['status'], row['status_label'])}" for row in _listed(actor, task_number=number))


def _none(actor, intent: Intent, number: str) -> ValidationError:
    """这张单没有能办这一步的：说清楚现在各是什么情况。"""
    now = standing(actor, number)
    if now:
        return ValidationError(f"{number} 没有{KINDS[intent.action].none}：{now}。")
    if intent is SUBMIT:
        return GoToPage(f"{number} 还没有做工价，或本人看不到。要做新的，", WAGES)
    return ValidationError(f"{number} 没有工价方案，或本人看不到。")


def _which(actor, intent: Intent, number: str, rows: list[dict], wanted: str) -> dict:
    kind = KINDS[intent.action]
    picked = [row for row in rows if actor.said.picked(intent.action, "scheme", row["id"])]
    if len(picked) == 1:
        return picked[0]
    named = [row for row in rows if plain(wanted) in plain(label(row) + row["workshop"])] if wanted.strip() and knows_material(actor.said, wanted) else rows
    if len(named) == 1:
        return named[0]
    if not named:
        raise ValidationError(f"{number} {kind.what}的里面没有“{wanted}”的，有：{'、'.join(map(label, rows))}。")
    raise Missing("scheme", f"{number} 有 {len(named)} 份{kind.what}：{'；'.join(map(label, named))}。先问他{kind.ask}，一次一份。")


_SUFFIXED = re.compile(r"(?<!\d)\d{5,}-\d{1,2}(?![\d-])")
_ANY_NUMBER = re.compile(r"(?<!\d)\d{5,}")


def _not_another(actor, intent: Intent, row: dict, rows: list[dict]) -> None:
    """他说了是哪一份、那一份没有的，照实说没有：不能拿同一批里别的单、别的车间的顶上。"""
    kind = KINDS[intent.action]
    latest = next((text for text in reversed(actor.said.words) if _ANY_NUMBER.search(text)), "")
    said = _SUFFIXED.findall(latest)
    if said and not any(row["task_number"].endswith(number) for number in said):
        raise ValidationError(f"他说的是 {'、'.join(said)}，{kind.what}的是 {row['task_number']}，不是同一张单，不出卡。照实告诉他那张单没有{kind.none}，也不要问他是不是要办这一张。")
    named = _workshops_named(actor.said.words[-1])
    if named and not any(name in row["workshop"] + row["craft"] for name in named):
        raise ValidationError(f"他说的是{'、'.join(named)}的，{row['task_number']} {kind.what}的里面没有，不出卡。有的是：{'、'.join(f'{label(other)}（{other["workshop"]}）' for other in rows)}。照实告诉他。")


def _workshops_named(text: str) -> list[str]:
    """他说的是哪个车间的工价：“装配的工价”“车缝那份”。只提到车间、说的不是工价的不算。"""
    from apps.workshop_config.models import Workshop

    names = {name.removesuffix("车间") for name in Workshop.objects.values_list("name", flat=True)}
    return sorted(name for name in names if len(name) > 1 and re.search(f"{re.escape(name)}(车间)?(的?(工价|单价|价格?|方案)|(的|那|这)(份|张|道|个)|的(?=[，。,]|$))", text))


def _card(actor, intent: Intent, args, parameters: dict) -> Found:
    number, kind = args.get("task_number", "").strip().upper(), KINDS[intent.action]
    rows = kind.find(actor, number)
    if not number:
        if not rows:
            raise ValidationError(f"现在没有{kind.none}。")
        if len(rows) > 1:
            raise Missing("task_number", "还缺是哪张单，先问他。")
        number = rows[0]["task_number"]  # 只有一份，不用再问
    elif not knows_task(actor.said, number) and not actor.said.picked(intent.action, "task_number", number):
        raise Missing("task_number", f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    if not rows:
        raise _none(actor, intent, number)
    row = _which(actor, intent, number, rows, args.get("scheme", ""))
    if not actor.said.picked(intent.action, "scheme", row["id"]):
        _not_another(actor, intent, row, rows)
    return offer(actor, intent, [(row["id"], row["task_number"])], parameters)


def review_wage(actor, args) -> Found:
    check(actor, REVIEW)
    reason = as_he_said(actor.said, " ".join(args.get("reason", "").split()))  # 不是他说的就空着，他在卡上自己写
    return _card(actor, REVIEW, args, {"reason": reason} if reason else {})


def hand_in_wage(actor, args) -> Found:
    intent = CHANGES[args["change"]]
    check(actor, intent)
    return _card(actor, intent, args, {})


# ── 卡 ──


def run_wage(actor, name, target_id, form, key, credential) -> dict:
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    parameters = {key: value for key, value in form["parameters"].items() if key in ("decision", "comment", "seen")}
    page, denied = {REVIEW.action: ("approve", "本人没有审批工价的权限。"), SUBMIT.action: ("submit", "本人没有提交工价的权限。"), WITHDRAW.action: ("withdraw", "本人没有撤回工价的权限。")}[name]
    with as_page(actor, WageSchemeViewSet, page, denied):
        return perform(actor, name, target_id, {**form, "parameters": parameters}, key, credential)


def wage_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    def row(name, text):
        return {"name": name, "before": "", "after": text}

    several = f"（{before['lines']} 款一起）" if before["lines"] > 1 else ""
    return [row("产品", "、".join(before["products"]) + several), row("工艺", f"{before['craft']}（{before['workshop']}）"),
            row("制单" if before["status"] == "DRAFT" else "提交", f"{before['by']}，{'改工价' if before['change'] else '新工价'}"),
            *([row(RETURNED, before["returned"])] if before.get("returned") else [])]


def wage_path(pk, result: dict) -> str:
    return f"/workshop/wage-schemes/{pk}" + ("/change" if result.get("status") == "DRAFT" else "")


def wage_told(result: dict) -> str:
    """办完告诉他：到谁了，哪天起生效。"""
    told = {"RETURNED": "已退回，车间会收到通知。", "PENDING_APPROVAL": "已交上去，等厂长批。", "DRAFT": "已撤回，点单号去改，改完再交。"}
    if result["status"] in told:
        return told[result["status"]]
    if result.get("next_approver"):
        return f"已批准，接下来等总经理（{result['next_approver']}）批准，批准后才生效。"
    return f"已批准，{result['effective_from']} 起生效。"
