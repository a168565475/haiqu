"""智能体能打开的列表页，照新前端的菜单登记：名字、地址、谁能打开都和菜单一致。

菜单在 ``frontend-next/src/config/sidebarMenu.ts``。两边由 ``assistant-pages.spec.ts`` 逐项核对：菜单加了页面而这里没有，测试会报错。
"""
from dataclasses import dataclass

from django.conf import settings
from django.db.models import Q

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
        about="今天要协调的任务：过了交期的、待排产的、外发没回来的，每张单各工序做到哪"),
    "生产总览": _list("production-overview", "/workbench/production-overview", TASK,
        about="没做完的单压在哪道工序、最急的几张，待确认的打样、待审批的工价，今日入库"),
    "车间主管工作台": _list("workshop-workbench", "/workbench/workshop", SCHEDULE, "workshop_reporting.view_workreport", FINISHED,
        about="本车间排产超期、今天到期、还没开工的，七天内要完工的，装配入库汇总"),
    "采购工作台": _list("purchase-workbench", "/workbench/purchase", PURCHASE,
        about="还没下单的、快到期和逾期没到齐的料，先催哪几家，采购额走势"),
    "车缝外协工作台": _list("sewing-outsourcing-workbench", "/workbench/sewing-outsourcing", OUTSOURCING, own_only=True,
        about="车缝外协单：该开没开、待发料、在外、应回和逾期的，外发回货汇总"),
    "跟单工作台": _list("merchandiser-workbench", "/workbench/merchandiser", TASK, role="MERCHANDISER",
        about="自己跟的任务的交期，包材和丝印走到哪一步，包材采购汇总"),
    "仓库工作台": _list("warehouse-workbench", "/workbench/warehouse", role="WAREHOUSE_KEEPER",
        about="仓库今天要办的：待收货、待发料、外发待发和待收，收发笔数汇总"),
    # 产品、生产
    "产品管理": _list("product-catalog", "/product-catalog", "product_catalog.view_productcatalog",
        about="成品资料：主品类、品名、产品编码、货号、规格、颜色、单位。能新增、修改、删除"),
    "原料管理": _list("material-catalog", "/material-catalog", "material_catalog.view_materialcatalog", says=("原料档案", "新建原料"),
        about="原料资料：管材、面料、五金、塑料件、包材、辅料、裁片有哪些品名，每种能选哪些规格、材质。能新增、修改、删除"),
    "生产订单": _list("production-tasks", "/production-tasks", TASK, search="search",
        about="生产任务单：新建、修改、取消、完结，查交期、状态、业务员和跟单员，导出"),
    "BOM 管理": _list("boms", "/boms", "boms.view_bom", search="task_number", says=("用料清单", "用料表", "物料清单"),
        about="每张生产单的用料：新建、编辑、确认、预览"),
    # 采购
    "采购单": _list("purchase-orders", "/purchase-orders", PURCHASE, search="search", says=("开采购单", "下采购单", "采购需求"),
        about="生产单要买的料：看哪几张单还没买料，填好下单，不用新建；看下给了哪几家、谁没到齐，导出采购表"),
    "打样采购": _list("purchase-orders", "/purchase-orders", PURCHASE, search="q", extra=(("view", "orders"),), says=("打样单买料",),
        about="只给打样单买料：新建、查找、修改、完成采购。生产单买料去采购单"),
    "供应商": _list("suppliers", "/suppliers", "procurement.view_supplier",
        about="材料、成品供应商的资料：名称、类型、付款周期、联系电话。能新建、修改、禁用"),
    "包材采购": _list("packaging-purchases", "/packaging-purchases", PACKAGING,
        about="给包装材料下单，包材的退货"),
    "采购计划表": _list("purchase-plans", "/purchase-plans", PURCHASE,
        about="只看管材、布面各单要买多少、已买多少、回厂多少、还差多少"),
    "采购跟踪": _list("purchase-tracking", "/purchase-tracking", PURCHASE, PACKAGING,
        about="只看已下单还没到齐的料：到了多少、合格多少、欠多少、过没过交期。收货去采购入库，下单去采购单"),
    "采购提醒": _list("purchase-alerts", "/purchase-alerts", PURCHASE, PACKAGING,
        about="按一种种料看最晚哪天要买、有没有过期，提前几天提醒也在这里设。看哪几张单没买、去下单，到采购单"),
    "退货记录": _list("purchase-return-records", "/purchase-return-records", "access_control.confirm_purchasereturn", "procurement.submit_purchaseorder", PURCHASE, PACKAGING,
        about="退给供应商的退货单：采购在这里确认退货、完成退货，也查以前的"),
    # 车间
    "计划排产": _list("workshop-scheduling", "/workshop/scheduling", SCHEDULE, search="search", says=("排产",),
        about="排产单：给生产单排各工序的日期，看总进度、总工价，完成订单"),
    "金工作业计划": _list("workshop-internal-plan", "/workshop/plans/metalworking", SCHEDULE, search="search",
        about="金工车间的单：定工价、领料、报工、交半成品入库、给员工派工，看做到哪"),
    "裁剪作业计划": _list("workshop-internal-plan", "/workshop/plans/cutting", SCHEDULE, search="search",
        about="裁剪车间的单：定工价、领料、报工、交半成品入库、给员工派工，看做到哪"),
    "车缝作业计划": _list("workshop-internal-plan", "/workshop/plans/sewing", SCHEDULE, search="search",
        about="车缝车间的单：定工价、领料、报工、交半成品入库、给员工派工，看做到哪"),
    "装配作业计划": _list("workshop-internal-plan", "/workshop/plans/assembly", SCHEDULE, search="search",
        about="装配车间的单：定工价、领料、报工、交成品入库、给员工派工，看做到哪"),
    "材料跟踪": _list("workshop-material-tracking", "/workshop/material-tracking", SCHEDULE, search="task_number",
        about="只看每张单的管材、喷塑、布料、五金、包材、装配各在哪天下单、到齐、出库、完成"),
    "生产配置": _list("workshop-configuration", "/workshop/configuration", "workshop_config.view_workshop", "workshop_config.view_workshopemployee", "workshop_config.view_operation",
        about="车间的基础设置：各车间的员工名单、岗位和主管，工艺，工序"),
    "委外加工": _list("workshop-outsourcing", "/workshop/outsourcing", OUTSOURCING, PRINTING, search="search", own_only=True, says=("开外发单", "查外发单"),
        about="外发单：新建管材、车缝、丝印外发单，打印、取消，看进度和金额；加工厂资料。登记发出和收回在委外管理"),
    "喷塑收发": _list("workshop-powder-coating", "/workshop/powder-coating", OUTSOURCING, "material_issues.view_metalprocessingsource", own_only=True,
        about="只看管件每次喷塑发出、收入的数量，约定哪天回、逾期没有"),
    "外协收发": _list("workshop-outsourcing-movements", "/workshop/outsourcing-movements", OUTSOURCING, PRINTING, *DISPATCH, own_only=True,
        about="只看丝印、车缝等外协每次发出、入库的数量"),
    "布面跟踪单": _list("workshop-sewing-tracking", "/workshop/sewing-tracking", OUTSOURCING, PRINTING, own_only=True,
        about="只看车缝外发的布面：发出多少、回厂多少、还欠多少、单价"),
    "报工记录": _list("work-report-days", "/workshop/work-reports", "workshop_reporting.view_workreport", says=("报工",),
        about="每天谁报了哪道工序、多少数量、多少钱：新增、修改报工，今天还没提交的"),
    "车间日报": _list("workshop-daily-report", "/workshop/daily-report", "material_issues.view_metalprocessingsource", "workshop_reporting.view_workreport",
        about="只看金工、缝纫、装配每张单当日做了多少、累计多少、还差多少"),
    "工价方案": _list("wage-schemes", "/workshop/wage-schemes", "workshop_reporting.view_wagescheme", search="search",
        about="计件工价：新增、变更、审批，看工价合计。说了单号的，填在 search：有等他批的那一份就直接打开它"),
    "半成品入库记录": _list("workshop-semi-receipt-records", "/workshop/receipts/semi-finished", SCHEDULE, "inventory.view_internalsemifinishedreceipt", every=True, own_only=True,
        about="车间查自己交的半成品：数量、仓库收了没有"),
    "车间成品入库记录": _list("workshop-finished-receipt-records", "/workshop/receipts/finished", SCHEDULE, FINISHED, every=True, own_only=True,
        about="车间查自己交的成品：数量、放在哪、仓库收了没有"),
    # 仓库
    "采购入库": _list("purchase-inbounds", "/purchase-inbound", RECEIVE, QUALITY, search="q", says=("收货", "到货入库", "来料入库", "采购到货入库", "供应商送货来了"),
        about="供应商送来的生产材料在这里收货入库，看哪些单还没到齐。耗材的入库在耗材管理"),
    "品质检验": _list("purchase-receipt-records", "/purchase-inbound/records", RECEIVE, QUALITY, RECEIPTS, "outsourcing.view_outsourcingqualityreceipt",
                    "outsourcing.confirm_outsourcingqualityreceipt", own_only=True, says=("到货质检", "来料检验", "到货记录"),
        about="供应商到货、加工厂回货的检验：登记合格、不良和退货的数量，查检验过的"),
    "退货明细": _list("purchase-returns", "/purchase-returns", RECEIVE, QUALITY,
        about="仓库只看退给供应商的退货单走到哪一步。退多少在品质检验里登记"),
    "登记退料": _list("material-returns", "/inventory/material-returns", "material_issues.review_materialissue", says=("退料入库", "车间退料"),
        about="车间领出去没用完、退回仓库的料：登记退料，查退料单"),
    "车间入库": _list("semi-receipt-records", "/inventory/semi-finished/receipts", "inventory.view_internalsemifinishedreceipt", own_only=True, says=("半成品入库", "确认半成品入库"),
        about="车间交来的半成品：仓库确认入库、直接入库，查入库单。加工厂送回来的货在委外管理登记"),
    "成品汇总": _list("finished-goods-inventory", "/inventory/finished-goods", FINISHED, own_only=True, says=("成品入库", "成品出库", "出货", "成品库存"),
        about="成品仓：查库存和箱位，确认车间交来的成品入库，办成品出库，仓库和库区配置"),
    "成品入库记录": _list("finished-goods-inbound-records", "/inventory/finished-goods/inbounds", FINISHED, own_only=True,
        about="只查以前入库的成品：哪天、多少、放在哪"),
    "成品出库记录": _list("finished-goods-outbounds", "/inventory/finished-goods/outbounds", "inventory.view_finishedgoodsoutbound", own_only=True,
        about="只查以前的出货单：哪天、多少、谁负责、装卸费用"),
    "委外管理": _list("warehouse-outsourcing", "/warehouse/outsourcing", *DISPATCH, says=("委外收回", "外发收货", "委外发出", "喷塑回来登记"),
        about="仓库这边的外发单：登记材料发给加工厂、加工厂送回来的货入库"),
    "车间领料": _list("material-issues", "/workshop/material-issues", "material_issues.view_materialissue", search="search", own_only=True, says=("领料", "审核领料", "发料"),
        about="领料单：仓库审核、发料、直接领料，查谁领了什么"),
    "原料库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "RAW"),), own_only=True,
        about="查管材、五金、塑料、面料、辅料、包材还有多少、放在哪"),
    "半成品库存": _list("material-inventory", "/inventory/materials", "inventory.view_materialinbound", search="q", extra=(("stock_kind", "SEMI"),), own_only=True,
        about="查切好的管材、裁片、部位半成品还有多少、放在哪、喷塑没有"),
    "材料入库记录": _list("material-receipt-records", "/inventory/materials/inbounds", RECEIVE, QUALITY, RECEIPTS, own_only=True,
        about="只查以前入库的材料：哪天、多少、哪家送的、谁收的"),
    "材料出库记录": _list("material-outbound-records", "/inventory/materials/outbounds", RECEIPTS, own_only=True,
        about="只查以前发出去的材料：哪天、多少、哪个车间、谁领的"),
    "材料收发": _list("material-transfers", "/inventory/material-transfers", RECEIVE, own_only=True, says=("手工入库", "手工出库"),
        about="采购收货、生产领料之外的材料进出库，例如盘点和调整"),
    "耗材管理": _list("consumable-management", "/inventory/consumables", "inventory.view_consumable", says=("耗材入库", "耗材出库"),
        about="不走采购单和领料单的耗材：自己登记入库和领用，查现存数量和收发明细"),
    # 财务
    "公司账户信息": _list("finance-accounts", "/finance/accounts", "finance.view_financeaccount",
        about="本公司的收付款账户：新增、修改、停用"),
    "会计科目": _list("finance-subjects", "/finance/subjects", "finance.view_accountingsubject",
        about="记账用的费用类型、一级和二级科目：新增、修改、停用"),
    "应收对账单": _list("finance-statements", "/finance/statements", "finance.view_receivablestatement",
        about="给客户的对账单：新增、修改，看核销了多少、还欠多少"),
    "收款确认": _list("finance-receipts", "/finance/receipts", "finance.view_receipt",
        about="客户付来的钱：登记订金、登记货款，查收款单、作废"),
    "采购应付": _list("finance-purchase-payables", "/finance/purchase-payables", "finance.view_purchasepayable",
        about="欠材料供应商的货款：核对收货、确认应付，补录、期初、调账和扣款"),
    "外发应付": _list("finance-outsource-payables", "/finance/outsource-payables", "finance.view_outsourcepayable",
        about="欠加工厂的加工费：核价、确认应付，补录、期初、调账和扣款"),
    "供应商往来明细": _list("finance-supplier-ledger", "/finance/supplier-ledger", "finance.view_supplierledger", extra=(("view", "monthly"),),
        about="跟每家材料商、加工厂每月的往来账：应付、实付、欠票、余额；登记收票、抵账"),
    "供应商付款": _list("finance-supplier-payments", "/finance/supplier-payments", "finance.view_supplierpayment",
        about="付给供应商的钱：申请付款、登记付款，看哪些货款到期了"),
    "审批单打印": _list("finance-approval-print", "/finance/approval-print", "wecom.print_approval",
        about="企业微信里的报销、付款、采购、借款审批单：看批到哪了，已通过的勾选后一次打印一批，附件也能一起打。不在这里审批"),
    # 行政
    "员工管理": _list("employee-list", "/employees", *DIRECTORY,
        about="员工的 ERP 账号：从企业微信读取员工，开账号、重置密码、分配角色、调整部门、停用。车间名单在生产配置"),
    "考勤月表": _list("attendance-workbench", "/attendance/workbench", "attendance.view_attendance",
        about="每人每天的打卡、工时、请假和异常：修改考勤，排班和节假日，办理离职，导出"),
    "薪资档案": _list("payroll-profiles", "/payroll/profiles", "attendance.view_payroll",
        about="每个人怎么发工资：计薪方式、基础工资、全勤奖、社保和个税，办理离职"),
    "工资管理": _list("factory-payroll", "/payroll", "attendance.view_payroll",
        about="每月工资表：从考勤生成，核对锁定、标记发放、导出"),
    "工作日志": _list("work-journals", "/work-journals", "wecom.view_workjournal",
        about="只看员工在企业微信里写的每日日志、谁没交"),
    # 获客
    "获客工作台": _list("outreach-workbench", "/outreach/workbench", "outreach.view_leadcompany",
        about="今天要回的客户信、要审的开发信、要开发的客户，今日发信数，每周简报"),
    "获客业务助手": _list("outreach-assistant", "/outreach/assistant", "outreach.view_assistantthread",
        about="外贸业务员的 AI 助手：客户来信怎么回、客户没动静怎么跟、报价和样品怎么谈，查方法库"),
    "全球猎手": _list("outreach-search", "/outreach/search", "outreach.view_searchsettings",
        about="搜国外买家：按品类和市场搜、找同类公司，看搜索记录和自动搜索"),
    "获客客户列表": _list("outreach-companies", "/outreach/companies", "outreach.view_leadcompany",
        about="搜到和导入的客户公司：等级、核验、联系人、负责人，导入名单、新建客户、生成开发信"),
    "开发信审核": _list("outreach-sequences", "/outreach/sequences", "outreach.view_sequence",
        about="给每家客户写好的开发信：逐封审核，看发送到哪、有没有回信。模板的文字不在这里改"),
    "开发信模板": _list("outreach-templates", "/outreach/templates", "outreach.view_templateset",
        about="开发信的模板文字：新建版本、编辑、审定"),
    "开发信发送记录": _list("outreach-outbound", "/outreach/outbound", "mailer.view_outboundmessage",
        about="已经发和排着要发的邮件：发没发成、打没打开、失败原因，取消发送"),
    "收到的邮件": _list("outreach-inbound", "/outreach/inbound", "outreach.view_inboundlink",
        about="客户回来的邮件：看内容，改分类，写回复"),
    "禁止发送名单": _list("outreach-suppressions", "/outreach/suppressions", "mailer.view_suppression",
        about="不能再发信的邮箱和域名：加入、查原因"),
    "发信设置": _list("outreach-send-settings", "/outreach/send-settings", "mailer.view_sendsettings",
        about="业务员发邮件用的邮箱：新增、启用、每天上限、测试收发"),
    "回信和分级": _list("outreach-ai-settings", "/outreach/ai-settings", "ai_gateway.view_aisettings",
        about="AI 怎么读客户回信、按什么标准给客户分级"),
    # 看板、配置
    "产线大屏": _list("production-line-board", "/boards/production-line",
        about="投屏：工单数、报工数、外发不良、人员产量"),
    "仓库大屏": _list("warehouse-board", "/boards/warehouse",
        about="投屏：出入库统计、库存、呆滞料"),
    "生产进度看板": _list("production-progress-board", "/boards/production-progress",
        about="投屏：每张工单做到哪道工序"),
    "生产大屏": _list("production-board", "/boards/production",
        about="投屏：员工报工排行、实时报工、工单进度"),
    "系统配置": _list("settings", "/settings",
        about="各种设置的入口：国家币种单位、字典、编号规则、通知规则和接收人、企业微信接入、企业微信通知的发送记录、角色权限、界面主题"),
    "AI 模型": _list("settings", "/settings/ai-models", "ai_gateway.view_aisettings", "assistant.manage_assistant", says=("AI 模型设置", "API Key"),
        about="获客和企业智能体用的 AI：Key、型号、余额、用量"),
    "企业智能体设置": _list("settings", "/settings/assistant", "assistant.manage_assistant",
        about="你自己的设置：开关、花费上限、开放哪些功能、错题、公司叫法、岗位知识"),
}
# 不在侧边菜单里、从消息那里进的页面。前端 ``assistant-pages.spec.ts`` 只核对地址在不在
ELSEWHERE = {
    "我的工作": ListPage("factory-work", "/factory-work", says=("已交的活", "派出去的活", "厂长交代的活"),
        about="厂长交代的活：员工看派给自己的、接单、填进展、交结果；厂长看派出去的。新安排活不在这页，直接跟你说"),
}
LIST_PAGES |= ELSEWHERE
# 工人常问、可是 ERP 里没有的：（最近的是哪一页，怎么跟他说）。以后做了，要从这里拿掉
NOT_IN_ERP: dict[str, tuple[tuple[str, ...], str]] = {
    "盘点单": (("材料收发",), "没有盘点单，盘多盘少在「材料收发」里登记"),
    "抽检明细、检验原始数": (("品质检验",), "没有逐件的数，「品质检验」看得到合格、不良和退货各多少"),
    "签收页": (("喷塑收发", "外协收发"), "没有单独的签收页，仓库收回多少在「喷塑收发」「外协收发」看"),
    "返工记录、废料登记、首件检查、图纸、装配图": ((), "没有这一页，也没有相近的"),
    "询盘、报价单、历史报价、客户管理、销售订单、打样申请": ((), "新版 ERP 里没有这一页"),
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
MISSING = "ERP 里没有的，不要选名字相近的页面顶上，照这样跟他说：" + "；".join(f"{name}：{words}" for name, (_, words) in NOT_IN_ERP.items())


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
    if page.menu == "factory-work":  # 人人能开，跟着“安排工作”这个模块走
        return settings.FACTORY_WORK_ENABLED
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


BOSSES = ("FACTORY_MANAGER", "GENERAL_MANAGER")
MOST_DOERS = 3  # 有权限的岗位再多，就不是“归谁办”的事了


def whose_job(codes) -> str:
    """有这些权限的是哪几个岗位，说给模型听：不归他办的事要说归谁办。厂长、总经理、管理员什么都能办，不算；岗位太多的不说。

    只按动手办的权限认：能看工价方案的是车间主任，批工价的却是厂长，照“能看的岗位”说会指错人。
    """
    from apps.access_control.models import RoleActionGrant

    wanted = Q()
    for code in codes:
        app, codename = code.split(".")
        if codename.startswith("view_"):
            continue
        wanted |= Q(permission__content_type__app_label=app, permission__codename=codename)
    if not wanted:
        return ""
    names = list(RoleActionGrant.objects.filter(wanted, role__archived_at=None).exclude(role__role_code__in=(*BOSSES, settings.CONFIRMED_ADMIN_ROLE_CODE)).exclude(
        role__display_name="管理员").order_by("role__display_name").values_list("role__display_name", flat=True).distinct()[:MOST_DOERS + 1])
    return "、".join(names) if 0 < len(names) <= MOST_DOERS else ""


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
