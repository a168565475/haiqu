"""智能体能打开的列表页，照新前端的菜单登记：名字、地址、谁能打开都和菜单一致。

菜单在 ``frontend-next/src/config/sidebarMenu.ts``。两边由 ``assistant-pages.spec.ts`` 逐项核对：菜单加了页面而这里没有，测试会报错。
"""
from dataclasses import dataclass

from apps.access_control import sales_policy
from apps.access_control.module_policy import enabled, has_permission

TASK = "production_tasks.view_productiontask"
SCHEDULE = "production_scheduling.view_productionschedule"
PURCHASE = "procurement.view_purchaseorder"
PACKAGING = "procurement.manage_packagingpurchase"
OUTSOURCING = "outsourcing.view_outsourcingorder"
PRINTING = "outsourcing.manage_cutpieceprinting"
RECEIVE = "inventory.receive_material"
QUALITY = "inventory.quality_confirm_material"
RECEIPTS = "inventory.view_material_receipt"
FINISHED = "inventory.view_finishedgoodsreceipt"
DISPATCH = ("outsourcing.confirm_dispatch_outsourcingorder", "outsourcing.confirm_return_outsourcingorder")
DIRECTORY = ("organizations.manage_organization", "access_control.manage_access", "access_control.manage_accounts", "access_control.manage_wecom")


@dataclass(frozen=True)
class ListPage:
    menu: str  # 菜单里的 key
    path: str
    permissions: tuple[str, ...] = ()  # 有其中一项就能打开；空表示谁都能开
    search: str = ""  # 页面地址里搜索框对应的参数名；空表示不支持
    extra: tuple[tuple[str, str], ...] = ()
    says: tuple[str, ...] = ()  # 员工常用的说法，给模型对名字用
    every: bool = False  # 要每一项权限都有
    own_only: bool = False  # 只因跟单才看得到自己那几张的人，菜单里没有这一页
    role: str = ""  # 只给这个岗位


def _list(menu, path, *permissions, **more) -> ListPage:
    return ListPage(menu, path, permissions, **more)


# 名字和菜单一致；重名的加上模块。只登记地址参数确实能带进筛选的搜索。
LIST_PAGES = {
    # 工作台
    "生产负责人工作台": _list("production-workbench", "/workbench/production", TASK),
    "生产总览": _list("production-overview", "/workbench/production-overview", TASK),
    "车间主管工作台": _list("workshop-workbench", "/workbench/workshop", SCHEDULE, "workshop_reporting.view_workreport", FINISHED),
    "采购工作台": _list("purchase-workbench", "/workbench/purchase", PURCHASE),
    "车缝外协工作台": _list("sewing-outsourcing-workbench", "/workbench/sewing-outsourcing", OUTSOURCING, own_only=True),
    "跟单工作台": _list("merchandiser-workbench", "/workbench/merchandiser", TASK, role="MERCHANDISER"),
    "仓库工作台": _list("warehouse-workbench", "/workbench/warehouse", role="WAREHOUSE_KEEPER"),
    # 产品、生产
    "产品管理": _list("product-catalog", "/product-catalog", "product_catalog.view_productcatalog"),
    "原料管理": _list("material-catalog", "/material-catalog", "material_catalog.view_materialcatalog", says=("原料档案", "新建原料")),
    "生产订单": _list("production-tasks", "/production-tasks", TASK, search="search"),
    "BOM 管理": _list("boms", "/boms", "boms.view_bom", search="task_number"),
    # 采购
    "采购需求": _list("purchase-orders", "/purchase-orders", PURCHASE, says=("开采购单", "下采购单")),
    "采购批次": _list("purchase-orders", "/purchase-orders", PURCHASE, search="q", extra=(("view", "orders"),)),
    "供应商": _list("suppliers", "/suppliers", "procurement.view_supplier"),
    "包材采购": _list("packaging-purchases", "/packaging-purchases", PACKAGING),
    "采购计划表": _list("purchase-plans", "/purchase-plans", PURCHASE),
    "采购跟踪": _list("purchase-tracking", "/purchase-tracking", PURCHASE, PACKAGING, says=("看采购到没到、催货，不是收货的地方",)),
    "采购提醒": _list("purchase-alerts", "/purchase-alerts", PURCHASE, PACKAGING),
    "退货记录": _list("purchase-return-records", "/purchase-return-records", "access_control.confirm_purchasereturn", "procurement.submit_purchaseorder", PURCHASE, PACKAGING, says=("采购查退货",)),
    # 车间
    "计划排产": _list("workshop-scheduling", "/workshop/scheduling", SCHEDULE, search="search", says=("排产",)),
    "金工作业计划": _list("workshop-internal-plan", "/workshop/plans/metalworking", SCHEDULE, search="search"),
    "裁剪作业计划": _list("workshop-internal-plan", "/workshop/plans/cutting", SCHEDULE, search="search"),
    "车缝作业计划": _list("workshop-internal-plan", "/workshop/plans/sewing", SCHEDULE, search="search"),
    "装配作业计划": _list("workshop-internal-plan", "/workshop/plans/assembly", SCHEDULE, search="search"),
    "材料跟踪": _list("workshop-material-tracking", "/workshop/material-tracking", SCHEDULE, search="task_number"),
    "生产配置": _list("workshop-configuration", "/workshop/configuration", "workshop_config.view_workshop", "workshop_config.view_workshopemployee", "workshop_config.view_operation"),
    "委外加工": _list("workshop-outsourcing", "/workshop/outsourcing", OUTSOURCING, PRINTING, search="search", own_only=True, says=("开外发单", "查外发单")),
    "喷塑收发": _list("workshop-powder-coating", "/workshop/powder-coating", OUTSOURCING, "material_issues.view_metalprocessingsource", own_only=True),
    "外协收发": _list("workshop-outsourcing-movements", "/workshop/outsourcing-movements", OUTSOURCING, PRINTING, *DISPATCH, own_only=True),
    "布面跟踪单": _list("workshop-sewing-tracking", "/workshop/sewing-tracking", OUTSOURCING, PRINTING, own_only=True),
    "报工记录": _list("work-report-days", "/workshop/work-reports", "workshop_reporting.view_workreport", says=("报工",)),
    "车间日报": _list("workshop-daily-report", "/workshop/daily-report", "material_issues.view_metalprocessingsource", "workshop_reporting.view_workreport"),
    "工价方案": _list("wage-schemes", "/workshop/wage-schemes", "workshop_reporting.view_wagescheme"),
    "半成品入库记录": _list("workshop-semi-receipt-records", "/workshop/receipts/semi-finished", SCHEDULE, "inventory.view_internalsemifinishedreceipt", every=True, own_only=True, says=("车间查交了多少半成品",)),
    "车间成品入库记录": _list("workshop-finished-receipt-records", "/workshop/receipts/finished", SCHEDULE, FINISHED, every=True, own_only=True, says=("车间查交了多少成品",)),
    # 仓库
    "采购入库": _list("purchase-inbounds", "/purchase-inbound", RECEIVE, QUALITY, search="q", says=("收货", "到货入库", "来料入库", "采购到货入库", "供应商送货来了")),
    "品质检验": _list("purchase-receipt-records", "/purchase-inbound/records", RECEIVE, QUALITY, RECEIPTS, "outsourcing.view_outsourcingqualityreceipt",
                    "outsourcing.confirm_outsourcingqualityreceipt", own_only=True, says=("到货质检", "来料检验", "到货记录")),
    "退货明细": _list("purchase-returns", "/purchase-returns", RECEIVE, QUALITY, says=("仓库退货给供应商",)),
    "登记退料": _list("material-returns", "/inventory/material-returns", "material_issues.review_materialissue", says=("退料入库", "车间退料")),
    "车间入库": _list("semi-receipt-records", "/inventory/semi-finished/receipts", "inventory.view_internalsemifinishedreceipt", own_only=True, says=("半成品入库", "确认半成品入库")),
    "成品汇总": _list("finished-goods-inventory", "/inventory/finished-goods", FINISHED, own_only=True, says=("成品入库", "成品出库", "出货", "成品库存")),
    "成品入库记录": _list("finished-goods-inbound-records", "/inventory/finished-goods/inbounds", FINISHED, own_only=True, says=("查以前入了哪些成品",)),
    "成品出库记录": _list("finished-goods-outbounds", "/inventory/finished-goods/outbounds", "inventory.view_finishedgoodsoutbound", own_only=True, says=("查以前出了哪些货",)),
    "委外管理": _list("warehouse-outsourcing", "/warehouse/outsourcing", *DISPATCH, says=("委外收回", "外发收货", "委外发出", "喷塑回来登记")),
    "车间领料": _list("material-issues", "/workshop/material-issues", "material_issues.view_materialissue", search="search", own_only=True, says=("领料", "审核领料", "发料")),
    "原料库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "RAW"),), own_only=True),
    "半成品库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "SEMI"),), own_only=True),
    "材料入库记录": _list("material-receipt-records", "/inventory/materials/inbounds", RECEIVE, QUALITY, RECEIPTS, own_only=True, says=("查以前入了哪些料",)),
    "材料出库记录": _list("material-outbound-records", "/inventory/materials/outbounds", RECEIPTS, own_only=True, says=("查以前出了哪些料",)),
    "材料收发": _list("material-transfers", "/inventory/material-transfers", RECEIVE, own_only=True, says=("手工入库", "手工出库", "没有采购单的材料入库")),
    "耗材管理": _list("consumable-management", "/inventory/consumables", "inventory.view_consumable", says=("耗材入库", "耗材出库")),
    # 财务
    "公司账户信息": _list("finance-accounts", "/finance/accounts", "finance.view_financeaccount"),
    "会计科目": _list("finance-subjects", "/finance/subjects", "finance.view_accountingsubject"),
    "应收对账单": _list("finance-statements", "/finance/statements", "finance.view_receivablestatement"),
    "收款确认": _list("finance-receipts", "/finance/receipts", "finance.view_receipt"),
    "采购应付": _list("finance-purchase-payables", "/finance/purchase-payables", "finance.view_purchasepayable"),
    "外发应付": _list("finance-outsource-payables", "/finance/outsource-payables", "finance.view_outsourcepayable"),
    "供应商往来明细": _list("finance-supplier-ledger", "/finance/supplier-ledger", "finance.view_supplierledger", extra=(("view", "monthly"),)),
    "供应商付款": _list("finance-supplier-payments", "/finance/supplier-payments", "finance.view_supplierpayment"),
    # 行政
    "员工管理": _list("employee-list", "/employees", *DIRECTORY),
    "考勤月表": _list("attendance-workbench", "/attendance/workbench", "attendance.view_attendance"),
    "薪资档案": _list("payroll-profiles", "/payroll/profiles", "attendance.view_payroll"),
    "工资管理": _list("factory-payroll", "/payroll", "attendance.view_payroll"),
    "工作日志": _list("work-journals", "/work-journals", "wecom.view_workjournal"),
    # 获客
    "获客工作台": _list("outreach-workbench", "/outreach/workbench", "outreach.view_leadcompany"),
    "获客业务助手": _list("outreach-assistant", "/outreach/assistant", "outreach.view_assistantthread"),
    "全球猎手": _list("outreach-search", "/outreach/search", "outreach.view_searchsettings"),
    "获客客户列表": _list("outreach-companies", "/outreach/companies", "outreach.view_leadcompany"),
    "开发信审核": _list("outreach-sequences", "/outreach/sequences", "outreach.view_sequence"),
    "开发信模板": _list("outreach-templates", "/outreach/templates", "outreach.view_templateset"),
    "开发信发送记录": _list("outreach-outbound", "/outreach/outbound", "mailer.view_outboundmessage"),
    "收到的邮件": _list("outreach-inbound", "/outreach/inbound", "outreach.view_inboundlink"),
    "禁止发送名单": _list("outreach-suppressions", "/outreach/suppressions", "mailer.view_suppression"),
    "发信设置": _list("outreach-send-settings", "/outreach/send-settings", "mailer.view_sendsettings"),
    "回信和分级": _list("outreach-ai-settings", "/outreach/ai-settings", "ai_gateway.view_aisettings"),
    # 看板、配置
    "产线大屏": _list("production-line-board", "/boards/production-line"),
    "仓库大屏": _list("warehouse-board", "/boards/warehouse"),
    "生产进度看板": _list("production-progress-board", "/boards/production-progress"),
    "生产大屏": _list("production-board", "/boards/production"),
    "系统配置": _list("settings", "/settings"),
    "AI 模型": _list("settings", "/settings/ai-models", "ai_gateway.view_aisettings", "assistant.manage_assistant", says=("AI 模型设置", "API Key")),
    "企业智能体设置": _list("settings", "/settings/assistant", "assistant.manage_assistant"),
}
WAREHOUSE = frozenset(("finished-goods-inventory", "finished-goods-inbound-records", "finished-goods-outbounds", "material-inventory", "material-receipt-records",
                       "material-outbound-records", "material-transfers", "consumable-management", "purchase-inbounds", "purchase-receipt-records",
                       "purchase-returns", "material-issues", "material-returns", "semi-receipt-records", "warehouse-outsourcing"))
PLANS = {"METAL": "金工作业计划", "CUTTING": "裁剪作业计划", "SEWING": "车缝作业计划", "ASSEMBLY": "装配作业计划"}
# 仓库的页面车间的人打不开，但里面有一件事车间在作业计划里办：（哪件事，在哪几页，这一页里别的事）
WORKSHOP_JOBS = {
    "车间入库": ("要把做好的半成品交给仓库", tuple(PLANS.values()), "点收、确认入库"),
    "成品汇总": ("要交成品入库", (PLANS["ASSEMBLY"],), "成品出库、出货"),
    "车间领料": ("要领料", tuple(PLANS.values()), "审核领料单、发料"),
}
SAYINGS = "；".join(f"{'、'.join(page.says)}→{name}" for name, page in LIST_PAGES.items() if page.says)


def _legacy(access, code) -> bool:
    return any(row["permission"] == code for row in access["legacy_sources"])


def _granted(actor, access, page: ListPage, code: str) -> bool:
    if not has_permission(actor, code):
        return False
    scopes = set(access["actions"].get(code, {}).get("scopes") or ()) if enabled() else set()
    if not page.own_only or code == PRINTING or not scopes or _legacy(access, code):
        return True
    return scopes != {"FOLLOWED"} and not (scopes == {"WORKSHOP"} and page.menu in {"finished-goods-inventory", "finished-goods-inbound-records"})


def can_open(actor, page: ListPage) -> bool:
    """和菜单显示不显示这一项同一个规则（``canOpenMenu`` 和 ``visibleModules``）。"""
    access = sales_policy.access_for(actor)
    if access["is_superuser"]:
        return True
    if page.role and page.role not in {role["code"] for role in access["roles"]}:
        return False
    if page.menu == "employee-list":  # 只认岗位给的整个模块的管理权
        return any(source["type"] == "ROLE" and source.get("scope") == "MODULE"
                   for code in page.permissions for source in access["actions"].get(code, {}).get("sources", ()))
    if (page.menu == "workshop-scheduling" or (page.menu in WAREHOUSE and not has_permission(actor, RECEIVE))) and _workshop_only(actor, access):
        return False
    return not page.permissions or (all if page.every else any)(_granted(actor, access, page, code) for code in page.permissions)


def _workshop_only(actor, access) -> bool:
    """只看本车间排产的人：菜单里没有“计划排产”；不能收料的，整个仓库也没有。"""
    return (set(access["actions"].get(SCHEDULE, {}).get("scopes") or ()) == {"WORKSHOP"} and not _legacy(access, SCHEDULE)
            and not has_permission(actor, "production_scheduling.view_all_productionschedule"))


def denied_hint(actor, name: str) -> str:
    """打不开时多说的一句，只说给模型。"""
    if name == "委外管理" and can_open(actor, LIST_PAGES["外协收发"]):  # 外协看得到收发记录，登记归仓库
        return "登记委外发出、收回由仓库办，他没有这项权限，直说；他要是想看收发了多少，再开“外协收发”。"
    return workshop_hint(actor, name)


def workshop_hint(actor, name: str) -> str:
    """只看本车间的人打不开仓库这一页时，说清楚哪件事他在自己的作业计划里办、哪些他没有权限，由模型对照他说的话决定。

    看得到全部排产的人（例如行政）不是来交货、领料的，不提示，照旧只说没有权限。
    """
    from apps.production_scheduling.selectors import schedule_plan_categories

    if name not in WORKSHOP_JOBS or not _workshop_only(actor, sales_policy.access_for(actor)):
        return ""
    job, pages, rest = WORKSHOP_JOBS[name]
    mine = {PLANS[category] for category in schedule_plan_categories(actor) if category in PLANS}
    pages = [page for page in pages if page in mine and can_open(actor, LIST_PAGES[page])]
    if not pages:
        return ""
    return f"如果他是{job}，在“{'、'.join(pages)}”里办，改开那一页；如果是{rest}，他没有权限，直说，不要开别的页面。"
