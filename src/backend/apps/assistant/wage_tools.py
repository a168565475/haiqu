"""审核工价的卡：找出现在等他本人批的那一份。

工序、计件方式、单价由页面直接从工价方案的接口取来放在卡上，不经过这里，模型一个数都看不到。批准、退回由他在卡上点，见 ``proposals.decide``。
"""
import re

from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.assistant_api.write_actions import perform
from apps.assistant_api.write_wages import DECIDE

from .action_tools import Intent, can_any, check, offer
from .memory import plain
from .pages import Missing, as_page
from .reasons import as_he_said
from .spoken import knows_material, knows_task
from .tool_queries import Found

ACTION = "wage-decide"
REVIEW = Intent(ACTION, "审核工价", re.compile("审|批|同意|通过|放行|退回|退掉|退给|打回|驳回|不同意|给.{0,6}过了?$"),
                re.compile("(不要|不用|先不|先别|别|暂不)(急着)?(审|批|退|通过)|几级|流程"))
READ = 100  # 等他批的最多列这么多
WAITS_FOR = {"PENDING_APPROVAL": "等厂长批", "PENDING_FINAL": "等总经理批"}


def may_decide(actor) -> bool:
    return has_permission(actor, DECIDE)


def can_review(actor) -> bool:
    return can_any(actor, [REVIEW])


def _listed(actor, **query) -> list[dict]:
    """和工价方案页同一份清单；只留说得出口的几样，单价、合计都不带出来。"""
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    with as_page(actor, WageSchemeViewSet, "list", "本人没有查看工价方案的权限。") as view:
        actor.query_params = {"page_size": str(READ), "ordering": "updated_at", **query}
        try:
            rows = view.list(actor).data["data"]
        finally:
            actor.query_params = {}
    return [{"id": row["id"], "task_number": row["production_task"]["task_number"], "product": row["product"]["name"], "workshop": row["workshop"]["name"],
             "craft": row["scope_craft"]["name"], "change": bool(row["parent_scheme"]), "by": row["created_by"], "status": row["status"], "status_label": row["status_display"],
             "mine": row["can_decide"]} for row in rows]


def waiting(actor, number: str = "") -> list[dict]:
    """现在轮到他本人批的，久的在前。"""
    return [row for row in _listed(actor, status="TO_APPROVE", **({"task_number": number} if number else {})) if row["mine"]]


def label(row: dict) -> str:
    return f"{row['product']} · {row['craft']}"


def note(row: dict) -> str:
    return " · ".join((row["workshop"], "改工价" if row["change"] else "新工价", f"{row['by']}提交"))


def standing(actor, number: str) -> str:
    """这张单的工价各到哪一步了；没有工价方案、或本人看不到的，返回空的。"""
    return "；".join(f"{row['craft']} {WAITS_FOR.get(row['status'], row['status_label'])}" for row in _listed(actor, task_number=number))


def _none(actor, number: str) -> str:
    """这张单没有等他批的：说清楚现在各是什么情况。"""
    now = standing(actor, number)
    return f"{number} 没有等他批的工价：{now}。" if now else f"{number} 没有工价方案，或本人看不到。"


def _which(actor, number: str, rows: list[dict], wanted: str) -> dict:
    picked = [row for row in rows if actor.said.picked(ACTION, "scheme", row["id"])]
    if len(picked) == 1:
        return picked[0]
    named = [row for row in rows if plain(wanted) in plain(label(row) + row["workshop"])] if wanted.strip() and knows_material(actor.said, wanted) else rows
    if len(named) == 1:
        return named[0]
    if not named:
        raise ValidationError(f"{number} 等他批的里面没有“{wanted}”的，有：{'、'.join(map(label, rows))}。")
    raise Missing("scheme", f"{number} 有 {len(named)} 份等他批：{'；'.join(map(label, named))}。先问他审哪一份，一次一份。")


def review_wage(actor, args) -> Found:
    check(actor, REVIEW)
    number = args.get("task_number", "").strip().upper()
    rows = waiting(actor, number)
    if not number:
        if not rows:
            raise ValidationError("现在没有等他批的工价。")
        if len(rows) > 1:
            raise Missing("task_number", "还缺是哪张单，先问他。")
        number = rows[0]["task_number"]  # 只有一份等着，不用再问
    elif not knows_task(actor.said, number) and not actor.said.picked(ACTION, "task_number", number):
        raise Missing("task_number", f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    if not rows:
        raise ValidationError(_none(actor, number))
    row = _which(actor, number, rows, args.get("scheme", ""))
    reason = as_he_said(actor.said, " ".join(args.get("reason", "").split()))  # 不是他说的就空着，他在卡上自己写
    return offer(actor, REVIEW, [(row["id"], row["task_number"])], {"reason": reason} if reason else {})


# ── 卡 ──


def run_wage(actor, name, target_id, form, key, credential) -> dict:
    from apps.workshop_reporting.api.views import WageSchemeViewSet

    parameters = {key: value for key, value in form["parameters"].items() if key in ("decision", "comment", "revision")}
    if form["phase"] == "execute" and not parameters:
        raise PermissionDenied("请在卡上点“批准”或“退回”。")
    with as_page(actor, WageSchemeViewSet, "approve", "本人没有审批工价的权限。"):
        return perform(actor, name, target_id, {**form, "parameters": parameters}, key, credential)


def wage_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    def row(name, text):
        return {"name": name, "before": "", "after": text}

    several = f"（{before['lines']} 款一起批）" if before["lines"] > 1 else ""
    return [row("产品", "、".join(before["products"]) + several), row("工艺", f"{before['craft']}（{before['workshop']}）"),
            row("提交", f"{before['submitted_by']}，{'改工价' if before['change'] else '新工价'}")]


def wage_path(pk, result: dict) -> str:
    return f"/workshop/wage-schemes/{pk}"


def wage_told(result: dict) -> str:
    """办完告诉他：到谁了，哪天起生效。"""
    if result["status"] == "RETURNED":
        return "已退回，车间会收到通知。"
    if result.get("next_approver"):
        return f"已批准，接下来等总经理（{result['next_approver']}）批准，批准后才生效。"
    return f"已批准，{result['effective_from']} 起生效。"
