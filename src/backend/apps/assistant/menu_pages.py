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
    says: tuple[str, ...] = ()  # 这一页或这件事的别的叫法，给模型对名字用
    about: str = ""  # 这页办什么：照页面上的按钮和栏目写，名字相近的写明这里不办什么。每页都要有，都会给模型看
    every: bool = False  # 要每一项权限都有
    own_only: bool = False  # 只因跟单才看得到自己那几张的人，菜单里没有这一页
    role: str = ""  # 只给这个岗位


def _list(menu, path, *permissions, **more) -> ListPage:
    return ListPage(menu, path, permissions, **more)


# 名字和菜单一致；重名的加上模块。页面改了能办的事，``about`` 要跟着改。只登记地址参数确实能带进筛选的搜索。
LIST_PAGES = {
    # 工作台
    "生产负责人工作台": _list("production-workbench", "/workbench/production", TASK,
        about="看各工序压了多少单、最急的单、等审批的工价和打样"),
    "生产总览": _list("production-overview", "/workbench/production-overview", TASK,
        about="看没做完的单卡在哪道工序、离交期几天"),
    "车间主管工作台": _list("workshop-workbench", "/workbench/workshop", SCHEDULE, "workshop_reporting.view_workreport", FINISHED,
        about="看本车间先做哪几项、七天内要完工的"),
    "采购工作台": _list("purchase-workbench", "/workbench/purchase", PURCHASE,
        about="看先下哪几张、先催哪几家、采购额汇总"),
    "车缝外协工作台": _list("sewing-outsourcing-workbench", "/workbench/sewing-outsourcing", OUTSOURCING, own_only=True,
        about="看车缝外协单走到哪一步、七天内该回的"),
    "跟单工作台": _list("merchandiser-workbench", "/workbench/merchandiser", TASK, role="MERCHANDISER",
        about="看自己跟的单的交期、包材和丝印进度"),
    "仓库工作台": _list("warehouse-workbench", "/workbench/warehouse", role="WAREHOUSE_KEEPER",
        about="看先办哪几张、收发笔数汇总"),
    # 产品、生产
    "产品管理": _list("product-catalog", "/product-catalog", "product_catalog.view_productcatalog",
        about="新增、修改、删除成品的品名、货号、规格、颜色"),
    "原料管理": _list("material-catalog", "/material-catalog", "material_catalog.view_materialcatalog", says=("原料档案", "新建原料"),
        about="新增、删除原料品名，改它的规格、材质等属性"),
    "生产订单": _list("production-tasks", "/production-tasks", TASK, search="search",
        about="新建、修改、取消生产任务单，查每张单的状态"),
    "BOM 管理": _list("boms", "/boms", "boms.view_bom", search="task_number", says=("用料清单", "用料表", "物料清单"),
        about="新建、编辑、确认每张单要用的料"),
    # 采购
    "采购需求": _list("purchase-orders", "/purchase-orders", PURCHASE, says=("开采购单", "下采购单"),
        about="BOM 确认后还没下单的料，在这里填写并下采购单"),
    "采购批次": _list("purchase-orders", "/purchase-orders", PURCHASE, search="q", extra=(("view", "orders"),),
        about="已经开出的采购单：查找、修改、标记采购完成"),
    "供应商": _list("suppliers", "/suppliers", "procurement.view_supplier",
        about="新增、修改、停用供应商，改电话和付款周期"),
    "包材采购": _list("packaging-purchases", "/packaging-purchases", PACKAGING,
        about="包装材料的采购单：新建、查找"),
    "采购计划表": _list("purchase-plans", "/purchase-plans", PURCHASE,
        about="看各单的管材、布面还要买多少、回来多少"),
    "采购跟踪": _list("purchase-tracking", "/purchase-tracking", PURCHASE, PACKAGING,
        about="只看下了单的料到了多少、欠多少、过没过交期。收货去采购入库，找采购单去采购批次"),
    "采购提醒": _list("purchase-alerts", "/purchase-alerts", PURCHASE, PACKAGING,
        about="只看该买还没买的料和最晚哪天要买"),
    "退货记录": _list("purchase-return-records", "/purchase-return-records", "access_control.confirm_purchasereturn", "procurement.submit_purchaseorder", PURCHASE, PACKAGING,
        about="采购确认、完成退给供应商的货，查以前退过的"),
    # 车间
    "计划排产": _list("workshop-scheduling", "/workshop/scheduling", SCHEDULE, search="search", says=("排产",),
        about="新建、修改排产单，看排产进度"),
    "金工作业计划": _list("workshop-internal-plan", "/workshop/plans/metalworking", SCHEDULE, search="search",
        about="金工车间的单：定工价、领料、报工、半成品入库、派工"),
    "裁剪作业计划": _list("workshop-internal-plan", "/workshop/plans/cutting", SCHEDULE, search="search",
        about="裁剪车间的单：定工价、领料、报工、半成品入库、派工"),
    "车缝作业计划": _list("workshop-internal-plan", "/workshop/plans/sewing", SCHEDULE, search="search",
        about="车缝车间的单：定工价、领料、报工、半成品入库、派工"),
    "装配作业计划": _list("workshop-internal-plan", "/workshop/plans/assembly", SCHEDULE, search="search",
        about="装配车间的单：定工价、领料、报工、成品入库、派工"),
    "材料跟踪": _list("workshop-material-tracking", "/workshop/material-tracking", SCHEDULE, search="task_number",
        about="按单看各种料的下单、到齐、出库日期和各工序完成日期"),
    "生产配置": _list("workshop-configuration", "/workshop/configuration", "workshop_config.view_workshop", "workshop_config.view_workshopemployee", "workshop_config.view_operation",
        about="车间员工名单、岗位和主管，工艺和工序，都在这里加和改"),
    "委外加工": _list("workshop-outsourcing", "/workshop/outsourcing", OUTSOURCING, PRINTING, search="search", own_only=True, says=("开外发单", "查外发单"),
        about="新建、取消、打印外发单，管理加工厂资料。发出和收回的登记在委外管理"),
    "喷塑收发": _list("workshop-powder-coating", "/workshop/powder-coating", OUTSOURCING, "material_issues.view_metalprocessingsource", own_only=True,
        about="只看喷塑发出、回厂的数量和是否逾期"),
    "外协收发": _list("workshop-outsourcing-movements", "/workshop/outsourcing-movements", OUTSOURCING, PRINTING, *DISPATCH, own_only=True,
        about="只看各道外发工序每次收发的数量"),
    "布面跟踪单": _list("workshop-sewing-tracking", "/workshop/sewing-tracking", OUTSOURCING, PRINTING, own_only=True,
        about="只看车缝外发的发出、回厂和还欠多少"),
    "报工记录": _list("work-report-days", "/workshop/work-reports", "workshop_reporting.view_workreport", says=("报工",),
        about="新增、修改报工，查谁做了多少"),
    "车间日报": _list("workshop-daily-report", "/workshop/daily-report", "material_issues.view_metalprocessingsource", "workshop_reporting.view_workreport",
        about="只看金工、缝纫、装配每天做了多少"),
    "工价方案": _list("wage-schemes", "/workshop/wage-schemes", "workshop_reporting.view_wagescheme",
        about="新建、变更、审批计件工价"),
    "半成品入库记录": _list("workshop-semi-receipt-records", "/workshop/receipts/semi-finished", SCHEDULE, "inventory.view_internalsemifinishedreceipt", every=True, own_only=True,
        about="车间查自己交了哪些半成品、仓库收了没有"),
    "车间成品入库记录": _list("workshop-finished-receipt-records", "/workshop/receipts/finished", SCHEDULE, FINISHED, every=True, own_only=True,
        about="车间查自己交了哪些成品、仓库收了没有"),
    # 仓库
    "采购入库": _list("purchase-inbounds", "/purchase-inbound", RECEIVE, QUALITY, search="q", says=("收货", "到货入库", "来料入库", "采购到货入库", "供应商送货来了"),
        about="供应商送来的生产材料，在这里收货入库。消耗品的入库在耗材管理"),
    "品质检验": _list("purchase-receipt-records", "/purchase-inbound/records", RECEIVE, QUALITY, RECEIPTS, "outsourcing.view_outsourcingqualityreceipt",
                    "outsourcing.confirm_outsourcingqualityreceipt", own_only=True, says=("到货质检", "来料检验", "到货记录"),
        about="检验供应商和加工厂送来的货，登记不良数和退货数"),
    "退货明细": _list("purchase-returns", "/purchase-returns", RECEIVE, QUALITY,
        about="仓库只看退给供应商的货走到哪一步。退多少在品质检验里登记"),
    "登记退料": _list("material-returns", "/inventory/material-returns", "material_issues.review_materialissue", says=("退料入库", "车间退料"),
        about="车间退回来的剩料，按原领料单登记、选库区"),
    "车间入库": _list("semi-receipt-records", "/inventory/semi-finished/receipts", "inventory.view_internalsemifinishedreceipt", own_only=True, says=("半成品入库", "确认半成品入库"),
        about="仓库点收车间交来的半成品"),
    "成品汇总": _list("finished-goods-inventory", "/inventory/finished-goods", FINISHED, own_only=True, says=("成品入库", "成品出库", "出货", "成品库存"),
        about="查成品库存，点收车间交来的成品，办成品出库"),
    "成品入库记录": _list("finished-goods-inbound-records", "/inventory/finished-goods/inbounds", FINISHED, own_only=True,
        about="只查以前入库的成品、放在哪"),
    "成品出库记录": _list("finished-goods-outbounds", "/inventory/finished-goods/outbounds", "inventory.view_finishedgoodsoutbound", own_only=True,
        about="只查以前的出货单和装卸费用"),
    "委外管理": _list("warehouse-outsourcing", "/warehouse/outsourcing", *DISPATCH, says=("委外收回", "外发收货", "委外发出", "喷塑回来登记"),
        about="仓库登记发给加工厂的料、加工厂做好送回来的货"),
    "车间领料": _list("material-issues", "/workshop/material-issues", "material_issues.view_materialissue", search="search", own_only=True, says=("领料", "审核领料", "发料"),
        about="仓库审核领料单、发料"),
    "原料库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "RAW"),), own_only=True,
        about="查原料还有多少、放在哪"),
    "半成品库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "SEMI"),), own_only=True,
        about="查半成品还有多少、放在哪"),
    "材料入库记录": _list("material-receipt-records", "/inventory/materials/inbounds", RECEIVE, QUALITY, RECEIPTS, own_only=True,
        about="只查以前入库的材料"),
    "材料出库记录": _list("material-outbound-records", "/inventory/materials/outbounds", RECEIPTS, own_only=True,
        about="只查以前发出去的材料、谁领的"),
    "材料收发": _list("material-transfers", "/inventory/material-transfers", RECEIVE, own_only=True, says=("手工入库", "手工出库"),
        about="采购和领料以外的材料进出，例如盘点多了少了"),
    "耗材管理": _list("consumable-management", "/inventory/consumables", "inventory.view_consumable", says=("耗材入库", "耗材出库"),
        about="劳保、打磨、焊接用的消耗品：入库、领用、查库存"),
    # 财务
    "公司账户信息": _list("finance-accounts", "/finance/accounts", "finance.view_financeaccount",
        about="新增、修改公司自己的银行账户"),
    "会计科目": _list("finance-subjects", "/finance/subjects", "finance.view_accountingsubject",
        about="新增、修改、停用记账科目"),
    "应收对账单": _list("finance-statements", "/finance/statements", "finance.view_receivablestatement",
        about="给客户开对账单，看结清了多少"),
    "收款确认": _list("finance-receipts", "/finance/receipts", "finance.view_receipt",
        about="登记客户付来的订金、货款"),
    "采购应付": _list("finance-purchase-payables", "/finance/purchase-payables", "finance.view_purchasepayable",
        about="核对、确认欠供应商的货款，记调账和扣款"),
    "外发应付": _list("finance-outsource-payables", "/finance/outsource-payables", "finance.view_outsourcepayable",
        about="给外发加工核价，确认欠加工厂的加工费"),
    "供应商往来明细": _list("finance-supplier-ledger", "/finance/supplier-ledger", "finance.view_supplierledger", extra=(("view", "monthly"),),
        about="只查跟每家供应商的货款、付款、开票、余额"),
    "供应商付款": _list("finance-supplier-payments", "/finance/supplier-payments", "finance.view_supplierpayment",
        about="申请付款，登记已经付出去的款"),
    # 行政
    "员工管理": _list("employee-list", "/employees", *DIRECTORY,
        about="从企业微信读入员工，开账号、重置密码、分角色、改部门。车间名单不在这里改，在生产配置"),
    "考勤月表": _list("attendance-workbench", "/attendance/workbench", "attendance.view_attendance",
        about="查、改每天的打卡，排班，办离职，把考勤交给财务"),
    "薪资档案": _list("payroll-profiles", "/payroll/profiles", "attendance.view_payroll",
        about="每个人的底薪、计薪方式、社保和个税"),
    "工资管理": _list("factory-payroll", "/payroll", "attendance.view_payroll",
        about="每月工资：核算、核对锁定、标记发放、导出"),
    "工作日志": _list("work-journals", "/work-journals", "wecom.view_workjournal",
        about="只看员工在企业微信里写的日志"),
    # 获客
    "获客工作台": _list("outreach-workbench", "/outreach/workbench", "outreach.view_leadcompany",
        about="看今天的客户回信、有兴趣的客户、发信和 AI 花费"),
    "获客业务助手": _list("outreach-assistant", "/outreach/assistant", "outreach.view_assistantthread",
        about="和获客的 AI 对话，让它找客户、写消息"),
    "全球猎手": _list("outreach-search", "/outreach/search", "outreach.view_searchsettings",
        about="按品类、国家搜国外买家"),
    "获客客户列表": _list("outreach-companies", "/outreach/companies", "outreach.view_leadcompany",
        about="搜到和导入的客户公司：查找、改负责人、生成开发信"),
    "开发信审核": _list("outreach-sequences", "/outreach/sequences", "outreach.view_sequence",
        about="逐封审核给客户写好的开发信，通过了才发。模板的文字不在这里改"),
    "开发信模板": _list("outreach-templates", "/outreach/templates", "outreach.view_templateset",
        about="开发信的模板文字：新建版本、编辑、审定"),
    "开发信发送记录": _list("outreach-outbound", "/outreach/outbound", "mailer.view_outboundmessage",
        about="查每封信发没发出、打没打开，取消还没发的"),
    "收到的邮件": _list("outreach-inbound", "/outreach/inbound", "outreach.view_inboundlink",
        about="看客户的回信，改分类、写回复"),
    "禁止发送名单": _list("outreach-suppressions", "/outreach/suppressions", "mailer.view_suppression",
        about="加入和查看不再发信的邮箱、公司"),
    "发信设置": _list("outreach-send-settings", "/outreach/send-settings", "mailer.view_sendsettings",
        about="业务员的发件邮箱、每天上限、测试收发"),
    "回信和分级": _list("outreach-ai-settings", "/outreach/ai-settings", "ai_gateway.view_aisettings",
        about="设 AI 怎么读客户回信、客户怎么分级"),
    # 看板、配置
    "产线大屏": _list("production-line-board", "/boards/production-line",
        about="投屏看工序报工、任务进度、外发质检"),
    "仓库大屏": _list("warehouse-board", "/boards/warehouse",
        about="投屏看出入库流水、库存、呆滞料"),
    "生产进度看板": _list("production-progress-board", "/boards/production-progress",
        about="投屏看工单执行进度"),
    "生产大屏": _list("production-board", "/boards/production",
        about="投屏看员工报工排行、实时报工、工单产出"),
    "系统配置": _list("settings", "/settings",
        about="各种设置的总入口：通知规则和接收人、编号规则、权限、企业微信、字典、业务参数"),
    "AI 模型": _list("settings", "/settings/ai-models", "ai_gateway.view_aisettings", "assistant.manage_assistant", says=("AI 模型设置", "API Key"),
        about="换 AI 的 Key 和型号，看余额、用量"),
    "企业智能体设置": _list("settings", "/settings/assistant", "assistant.manage_assistant",
        about="你自己的设置：开关、开放哪些功能、错题、公司叫法、岗位知识"),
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
PAGES = "\n".join(f"{name}：{page.about}" + (f"（也叫{'、'.join(page.says)}）" if page.says else "") for name, page in LIST_PAGES.items())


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
