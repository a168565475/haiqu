"""业务助手的场景。前 10 个沿用旧 CRM「全球猎手」的分析项目和要求，后面按 129 项方法的类别补齐。

task：决定挑哪几项方法（library.ROUTES）；source：全球猎手的分析方法；web：可以联网查。
deal：带上八大模型的哪几个阶段（原文）；methods=False：不带 129 项方法，只按八大模型做（成交诊断）。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    group: str
    task: str
    prompt: str
    source: str = ""
    web: bool = False
    company: bool = False  # 通常要关联一家公司
    deal: tuple[int, ...] = ()
    methods: bool = True
    phrases: tuple[str, ...] = ()  # 带第八阶段时默认挑哪些场合的句子；空 = 全部场合


SCENARIOS = [
    # ── 客户开发（全球猎手） ──
    Scenario("research", "深度背调这家公司", "客户开发", "customer_development",
             "调查公司官网、产品、渠道、采购动机、竞对及风险；给出来源、日期和证据缺口。判断是否值得开发、从哪个产品切入。",
             "local-buyer-deep-research", web=True, company=True),
    Scenario("contacts", "找采购负责人和决策链", "客户开发", "search",
             "依据公开职业信息梳理老板、采购经理、产品经理和决策链。只列有来源的联系方式；没有查到则标为待补充。",
             web=True, company=True),
    Scenario("alignment", "客户匹配度评估", "客户开发", "scoring",
             "对照嗨趣真实产品、服务能力和客户画像，按客户评分标准评估这家客户的匹配度、价值和风险，给出分级建议和缺口。",
             "local-target-lead-screening", company=True),
    Scenario("intelligence", "买家搜索商业情报", "客户开发", "search",
             "根据地区、产品与买家角色设计检索，核验采购信号、供应链与竞争情报；列出可追溯来源及未知项。",
             "local-buyer-deep-research", web=True),
    Scenario("market", "海外市场与行业机会", "客户开发", "market",
             "比较目标市场需求、渠道、竞争与采购信号。区分当前证据、历史资料和推断，不将搜索数量当需求规模。",
             "local-competitor-intelligence-analysis", web=True),
    Scenario("vip", "大单客户开发方案", "客户开发", "deals",
             "以大客户决策链、采购规模证据、产品匹配、准入条件和里程碑设计推进方案。采购额达到 100 万美元必须注明证据或推断。",
             "local-target-lead-screening", company=True),
    Scenario("prepare", "客户开发准备", "客户开发", "customer_development",
             "整理目标国家、产品、买家画像、排除条件、证据标准、现有资料和当天可执行的准备清单。"),
    Scenario("newcomer", "新人开发计划", "客户开发", "followup",
             "按新业务员能力制定每天可执行的开发、核验、沟通和复盘计划，列出阶段验收标准。"),
    # ── 邮件与跟进 ──
    Scenario("outreach", "写开发信和跟进计划", "邮件与跟进", "cold_email",
             "依据客户官网、产品与市场特征写个性化开发信和跟进计划。先判断客户性质和语言。正式群发仍用系统里审定的五封模板，这里用于特殊客户的单独沟通。",
             company=True),
    Scenario("inquiry", "询盘 / 来信回复", "邮件与跟进", "inquiry_reply",
             "先诊断询盘或来信：客户类型、真实需求、缺失条件、风险；再结合企业资料给出回复策略和客户语言的回复草稿。",
             "local-email-message-assistant", deal=(1, 2)),
    Scenario("followup", "客户不回复怎么跟进", "邮件与跟进", "followup",
             "根据已发内容和客户情况，判断沉默原因，给出下一次跟进的时机、角度和草稿，避免重复和施压。", company=True,
             deal=(3, 6, 8), phrases=("已读不回", "报价后跟进", "考虑一下", "节日季节", "问候开场", "老客户维护")),
    Scenario("linkedin", "LinkedIn 开发", "邮件与跟进", "linkedin",
             "规划在 LinkedIn 上找到并接触决策人：画像、搜索方式、加好友话术、后续跟进节奏。"),
    Scenario("whatsapp", "WhatsApp 沟通", "邮件与跟进", "whatsapp",
             "根据客户情况和对话记录，给出 WhatsApp 沟通策略和下一条消息草稿，注意礼貌和频率。", deal=(3, 4)),
    Scenario("exhibition", "展会客户开发", "邮件与跟进", "exhibition",
             "展前邀约、展中记录、展后跟进的计划和邮件草稿；区分已见面和只拿到名片的客户。"),
    # ── 报价与成交 ──
    Scenario("deal", "成交诊断（八大模型）", "报价与成交", "deals",
             "按八大模型处理业务员给的询盘、聊天记录（文字或截图）或跟进卡点：先判断客户阶段，再诊断真正卡住的点，"
             "从八大模型里选最合适的一个模型（简短说明理由），只给一个最优方案，写一条可以直接发的回复"
             "（跟客户来信的形式一致：邮件 / WhatsApp / 阿里国际站聊天），再用中文拆解。信息不够时，用多选题列出要业务员补充的信息。",
             deal=(1, 2, 3, 4, 5, 6, 7, 8), methods=False),
    Scenario("quote", "报价准备", "报价与成交", "quote",
             "整理报价所需条件（规格、数量、包装、贸易条款、测试要求），列出缺口，给出报价结构和说明草稿。不得编造价格。",
             "local-quotation-proposal-generator", deal=(2, 5)),
    Scenario("negotiation", "谈判及异议处理", "报价与成交", "negotiation",
             "分析客户异议、真实诉求、可确认边界、分步策略和回复草稿。不得虚构价格、交期、认证或让步承诺。",
             "local-email-message-assistant", deal=(4, 5, 7)),
    Scenario("sample", "样品推进", "报价与成交", "sample",
             "判断样品要不要寄、寄什么、费用怎么谈、寄出后怎么跟进到下单。", deal=(7,)),
    Scenario("deals", "推进成交", "报价与成交", "deals",
             "根据客户当前阶段和下单触发信号，给出推进到下单的步骤、需要双方确认的事项和沟通草稿。", company=True,
             deal=(6, 7, 8), phrases=("促成下单", "考虑一下", "被拒丢单", "嫌贵砍价", "催款付款", "成交感谢")),
    # ── 订单与回款 ──
    Scenario("orders", "订单交付与售后", "订单与回款", "orders",
             "处理交付节点、运输异常、质量投诉或退货：先隔离风险、取证，再给出处理方案和对客户的说明草稿。"),
    Scenario("collection", "回款与信用风险", "订单与回款", "collection",
             "评估账期和信用风险，规划催款步骤和沟通草稿，语气专业、不伤关系。"),
]
BY_ID = {item.id: item for item in SCENARIOS}
GROUP_ORDER = ["客户开发", "邮件与跟进", "报价与成交", "订单与回款"]
