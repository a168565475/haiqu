"""带路时能接上的操作引导：列表页上“教我……”的那些入口。打开页面后由前端开始，引导本身不在这里。

``key`` 要和前端引导的名字一致，权限和页面上“教我……”按钮显示的条件一致；``assistant-pages.spec.ts`` 会核对。
"""
from collections.abc import Callable
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from apps.access_control.module_policy import has_permission

from .menu_pages import PLANS, QUALITY, RECEIVE

CONSUMABLE = "inventory.add_consumablemovement"
REPORT_FIX = ("workshop_reporting.add_workreport", "workshop_reporting.view_workreport")
WAGE_FIX = ("workshop_reporting.view_wagescheme", "workshop_reporting.change_wagescheme", "workshop_reporting.submit_wagescheme")
SEMI_PLANS = tuple(PLANS[category] for category in ("METAL", "CUTTING", "SEWING"))


@dataclass(frozen=True)
class Guide:
    key: str
    pages: tuple[str, ...]
    permissions: tuple[str, ...] = ()  # 每一项都要有
    any_of: tuple[str, ...] = ()  # 有其中一项就行
    picks: bool = True  # 先弹出窗口选一张单；没有的直接开始填
    also: str = ""  # 名字里看不出来、但也在这项里办的事，给模型对
    finished: Callable[[object, str], bool] = lambda actor, number: False  # 这张单的这件事是不是已经办完了，办完的不带着再办一次


def _sprayed(actor, number: str) -> bool:
    """这张单要喷塑的产品都开过总单了。"""
    from apps.outsourcing.models import TubeOutsourcingOrder
    from apps.outsourcing.tube_selectors import visible_products

    lines = set(visible_products(actor, "outsourcing.view_outsourcingorder").filter(schedule__production_task__task_number=number).values_list("product_line_id", flat=True))
    planned = TubeOutsourcingOrder.objects.filter(is_plan=True, craft__outsourcing_code="POWDER_COATING", product_line_id__in=lines).exclude(status="CANCELLED")
    return bool(lines) and lines == set(planned.values_list("product_line_id", flat=True))


GUIDES = {
    # 仓库
    "收货": Guide("receiving", ("采购入库",), (RECEIVE,)),
    "检验供应商的货": Guide("quality", ("品质检验",), (QUALITY,), also="退给供应商多少也在这里登记"),
    "检验加工厂的货": Guide("outsourcing-quality", ("品质检验",), any_of=("outsourcing.view_outsourcingqualityreceipt", "outsourcing.confirm_outsourcingqualityreceipt")),
    "登记退料": Guide("material-return", ("登记退料",), ("material_issues.review_materialissue",), picks=False, also="领出去没用完、拿回仓库的料"),
    "确认半成品入库": Guide("semi-confirm", ("车间入库",), ("inventory.confirm_internalsemifinishedreceipt",)),
    "确认成品入库": Guide("finished-confirm", ("成品汇总",), ("inventory.confirm_finishedgoodsreceipt",)),
    "成品出库": Guide("finished-outbound", ("成品汇总",), ("inventory.add_finishedgoodsoutbound",)),
    "发给加工厂": Guide("dispatch", ("委外管理",), ("outsourcing.confirm_dispatch_outsourcingorder",)),
    "收加工厂的货": Guide("return", ("委外管理",), ("outsourcing.confirm_return_outsourcingorder",)),
    "给车间发料": Guide("review", ("车间领料",), ("material_issues.review_materialissue",)),
    "登记材料收发": Guide("material-transfer", ("材料收发",), (RECEIVE,), picks=False),
    "耗材入库": Guide("consumable-in", ("耗材管理",), (CONSUMABLE,), picks=False),
    "耗材出库": Guide("consumable-out", ("耗材管理",), (CONSUMABLE,), picks=False),
    # 车间
    "领料": Guide("issue", (*PLANS.values(), "车间领料"), ("material_issues.add_materialissue", "material_issues.view_materialissue")),
    "报工": Guide("report", ("报工记录", *PLANS.values()), ("workshop_reporting.add_workreport", "workshop_reporting.view_workreport")),
    "定工价": Guide("wage", ("工价方案", *PLANS.values()),
                 ("workshop_reporting.add_wagescheme", "workshop_reporting.view_wagescheme", "workshop_reporting.submit_wagescheme")),
    "车间交半成品": Guide("semi", (*SEMI_PLANS, "半成品入库记录"), ("inventory.add_internalsemifinishedreceipt", "inventory.view_internalsemifinishedreceipt")),
    "车间交成品": Guide("finished", (PLANS["ASSEMBLY"], "车间成品入库记录"), ("inventory.add_finishedgoodsreceipt",)),
    # 车间：派工、名单，和填错了怎么改
    "派工": Guide("assign", tuple(PLANS.values()), ("workshop_reporting.view_workreport",), picks=False, also="把工序分给车间里的人做"),
    "加车间员工": Guide("roster", ("生产配置",), ("workshop_config.view_workshopemployee", "workshop_config.change_workshopemployee"), picks=False, also="给车间里的人设岗位"),
    "核实打卡报工": Guide("pending", ("报工记录",), ("workshop_reporting.add_workreport", "workshop_reporting.view_workreport"), picks=False, also="员工自己报的做了多少，主管核对后提交，数不对的也在这里改；上下班打卡、考勤不在这里"),
    "改报工": Guide("edit", ("报工记录",), REPORT_FIX + ("workshop_reporting.change_workreport",), picks=False, also="已经提交的报工；员工打卡报上来还没核实的，在“核实打卡报工”里改"),
    "删报工": Guide("delete", ("报工记录",), REPORT_FIX + ("workshop_reporting.delete_workreport",), picks=False),
    "改退回的工价": Guide("wage-returned", ("工价方案",), WAGE_FIX),
    "改已批准的工价": Guide("wage-change", ("工价方案",), WAGE_FIX, also="改完要重新审批，批准以后才按新工价算，以前报过的工不变"),
    "改领料单": Guide("issue-fix", ("车间领料",), ("material_issues.view_materialissue", "material_issues.change_materialissue"), also="仓库还没发料的"),
    "删填错的半成品入库": Guide("semi-remove", ("半成品入库记录",), ("inventory.view_internalsemifinishedreceipt", "inventory.delete_internalsemifinishedreceipt"), picks=False),
    "删填错的成品入库": Guide("finished-remove", ("车间成品入库记录",), ("inventory.delete_finishedgoodsreceipt",), picks=False),
    # 外发
    "新建喷塑外发单": Guide("powder-order", ("委外加工",), ("outsourcing.add_outsourcingorder", "outsourcing.view_outsourcingorder"), also="管材部位要送去外面喷塑、喷粉，单子还没开的；单子开好了、货要交出去的是“发给加工厂”", finished=_sprayed),
    "新建车缝外发单": Guide("sewing-order", ("委外加工",), ("outsourcing.add_outsourcingorder", "outsourcing.view_outsourcingorder"), also="裁片送去外面车缝，开单"),
    "新建丝印外发单": Guide("printing-order", ("委外加工",), ("outsourcing.manage_cutpieceprinting",), also="裁片送去外面印花、印标，开单"),
}


def _where(guide: Guide) -> str:
    pages = "、".join(page for page in guide.pages if page not in PLANS.values())
    if set(guide.pages) >= set(PLANS.values()):
        return "、".join(filter(None, (pages, "各车间的作业计划")))
    return "、".join(guide.pages)


HOW = "；".join(f"{name}{f'（{guide.also}）' if guide.also else ''}→{_where(guide)}" for name, guide in GUIDES.items())


def guide_for(actor, page: str, name: str) -> Guide | None:
    """这一页能不能带着他办这件事。没有权限返回空，页面照常打开；页面和事情对不上时报错，让模型重选。"""
    guide = GUIDES[name]
    if page not in guide.pages:
        raise ValidationError({"guide": f"“{page}”里没有“{name}”的引导，它在：{_where(guide)}。页面没选错就不要填 guide。"})
    if not all(has_permission(actor, code) for code in guide.permissions):
        return None
    return guide if not guide.any_of or any(has_permission(actor, code) for code in guide.any_of) else None
