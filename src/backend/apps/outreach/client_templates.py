"""客户 2026-12-16 给的五封中英双语开发信（Hitree_五封中英双语客户开发信.docx），录成系统模板。

导入后是草稿：客户确认、在「开发信模板」里审定并启用后才会用来生成开发信。
和客户原文不同的地方（写在模板备注里，审定前给客户确认）：
- [Name]、[Brand]、[xx]、[verified product category or specific SKU]、[specific concept and verified buyer need]
  换成系统的空 {{contact_name}}、{{brand}}、{{sender_name}}、{{product_category}}、{{buyer_need}}。
- 落款统一为「Best regards, / 业务员英文名 / 公司名」（原文第 2 封写死 Jason Cheng，其余没有名字）。
- 第 1 封「看 3 款折叠椅概念」按客户文档里的审核规则改成「按贵司产品线推荐 3 款方向」（群发时不可能逐家先选好 3 款）。
- 第 1、2 封各多一封询问版：找不到对方品类、需求时发，只去掉用到品类、需求的那半句。
- AI 定制段落放在第 1 封第二段后面；AI 差评段落（按网上背调查到的对方产品差评写）放在第 3 封第一段后面，没查到就整段不出现。
- 中文对照用客户原文（标题客户没给，按英文译）；不发出去，只给业务员审核时看。
"""

CLIENT_VERSION = "hitree-five-20261216"
CLIENT_NAME = "嗨趣五封中英双语（客户 2026-12-16 版）"
CLIENT_DAY_OFFSETS = [0, 3, 8, 14, 22]  # 文档建议：第 1、4–5、9–11、15–18、23–27 天，取每段第一天
CLIENT_NOTES = (
    "按客户 2026-12-16 文档录入。和原文不同：方括号换成系统的空；落款统一为业务员英文名 + 公司名（原第 2 封写死 Jason Cheng）；"
    "第 1 封「看 3 款概念」按文档审核规则改为「推荐 3 款方向」；第 1、2 封各加询问版（找不到品类、需求时发）；"
    "定制段落在第 1 封第二段后；差评段落（按网上背调查到的对方产品差评写，没有就不出现）在第 3 封第一段后。"
    "发送间隔按文档取第 1、4、9、15、23 天。"
)

SIGN = "Best regards,\n{{sender_name}}\n{{sender_company}}"
SIGN_ZH = "此致\n{{sender_name}}\n{{sender_company}}"

E1_INTRO = "This is {{sender_name}} from Zhejiang Hitree Leisure Products, a manufacturer of folding chairs, camping beds and folding tables."
E1_TAIL = f"""Our team develops 10+ new product designs annually, including patented structures, and can discuss exclusive ODM projects based on your market needs.

Would it be helpful if I recommended 3 folding-chair directions based on your product line? I can send a short overview with key features and preliminary specifications.

{SIGN}"""
E1_TAIL_ZH = f"""我们每年开发10款以上新品设计，其中包括专利结构，也可根据贵司市场需求探讨独家ODM合作。

您是否需要我根据贵司产品线推荐3款折叠椅方向？我可以发一份简短方案，包含核心卖点及初步规格。

{SIGN_ZH}"""

E2_HEAD = """Hi {{contact_name}},

Following up on my previous note. For outdoor furniture sellers, a new SKU needs to do more than look different: it should solve a customer problem and fit the target price point.

At Hitree, we assess new concepts around user needs, structure, folded dimensions, packaging volume and the reason a buyer would switch from an existing product. We develop 10+ new designs each year, including patented structures."""
E2_TAIL = f"""Which is more relevant to your next season: compact packing, comfort, weight capacity or a differentiated feature? I’ll tailor the concepts accordingly.

{SIGN}"""
E2_HEAD_ZH = """您好，{{contact_name}}：

接着上次的邮件。对户外家具卖家而言，新SKU不能只靠外观差异，更需要解决真实用户问题，并符合目标价格带。

嗨趣新品开发会同时评估用户需求、结构、折叠尺寸、包装体积以及客户替换现有产品的理由。我们每年开发10款以上新设计，包括专利结构。"""
E2_TAIL_ZH = f"""贵司下一季更关注小包装体积、舒适性、承重能力，还是差异化功能？我们可据此调整方案。

{SIGN_ZH}"""

# (第几封, 版本, 标题, 正文, 中文标题, 中文正文)
CLIENT_LETTERS = [
    (1, "STANDARD", "3 folding furniture ideas for {{brand}}", f"""Hi {{{{contact_name}}}},

{E1_INTRO}

I’m reaching out because {{{{brand}}}} offers {{{{product_category}}}}. We see an opportunity to support your range in three practical areas: new product development, consistent quality, and lower landed cost.

{{{{custom_paragraph}}}}

{E1_TAIL}""",
     "给{{brand}}的3个折叠家具创意", f"""您好，{{{{contact_name}}}}：

我是浙江嗨趣休闲用品有限公司{{{{sender_name}}}}。我们主要生产折叠椅、露营床和折叠桌。

关注到贵品牌经营{{{{product_category}}}}。我们希望从新品开发、稳定品质和降低到岸综合成本三个方面，为贵公司创造价值。

{{{{custom_paragraph}}}}

{E1_TAIL_ZH}"""),
    (1, "EXPLORATORY", "3 folding furniture ideas for {{brand}}", f"""Hi {{{{contact_name}}}},

{E1_INTRO}

I’m reaching out because we see an opportunity to support {{{{brand}}}} in three practical areas: new product development, consistent quality, and lower landed cost.

{{{{custom_paragraph}}}}

{E1_TAIL}""",
     "给{{brand}}的3个折叠家具创意", f"""您好，{{{{contact_name}}}}：

我是浙江嗨趣休闲用品有限公司{{{{sender_name}}}}。我们主要生产折叠椅、露营床和折叠桌。

我们希望从新品开发、稳定品质和降低到岸综合成本三个方面，为贵公司创造价值。

{{{{custom_paragraph}}}}

{E1_TAIL_ZH}"""),
    (2, "STANDARD", "A product gap worth exploring for {{brand}}", f"""{E2_HEAD}

For {{{{brand}}}}, one direction worth exploring is {{{{buyer_need}}}}. We can discuss an exclusive ODM design, subject to agreed development scope and commercial terms.

{E2_TAIL}""",
     "{{brand}}值得探索的产品空白", f"""{E2_HEAD_ZH}

针对贵品牌，我们建议探索{{{{buyer_need}}}}。双方可在明确开发范围和商务条件后探讨独家ODM。

{E2_TAIL_ZH}"""),
    (2, "EXPLORATORY", "A product gap worth exploring for {{brand}}", f"""{E2_HEAD}

For {{{{brand}}}}, we can discuss an exclusive ODM design, subject to agreed development scope and commercial terms.

{E2_TAIL}""",
     "{{brand}}值得探索的产品空白", f"""{E2_HEAD_ZH}

针对贵品牌，双方可在明确开发范围和商务条件后探讨独家ODM。

{E2_TAIL_ZH}"""),
    (3, "STANDARD", "How we approach quality risks in folding furniture", f"""Hi {{{{contact_name}}}},

A folding chair can look good in a product photo, yet still generate costly complaints if a tube breaks, fabric tears, a plastic component cracks or the carton is damaged.

{{{{review_paragraph}}}}

At Hitree, our production control focuses on these failure points. Outside the metalworking workshop, where we use sampling and patrol inspections, each production process is subject to 100% inspection.

The aim is to detect defects earlier and help customers reduce the risk of returns, negative reviews and after-sales claims. Actual results depend on product specifications and agreed acceptance criteria.

If you share the top 1–2 quality issues you see in your current range, we can suggest relevant control points and discuss suitable testing requirements.

{SIGN}""",
     "我们如何管控折叠家具的质量风险", f"""您好，{{{{contact_name}}}}：

折叠椅即使产品图片漂亮，如果发生管件折断、面料撕裂、塑料件开裂或纸箱破损，仍可能带来昂贵的售后投诉。

{{{{review_paragraph}}}}

嗨趣重点管控这些失效风险：金工车间实行抽检与巡检，其余生产工序执行全检。

我们的目标是在出货前尽早发现问题，帮助客户降低退货、差评和索赔风险；实际效果需结合产品规格与双方约定的验收标准评估。

如果您愿意分享现有产品最常见的1—2项质量问题，我们可以提供相应控制建议，并讨论适用的测试要求。

{SIGN_ZH}"""),
    (4, "STANDARD", "Could a smaller carton improve your landed cost?", f"""Hi {{{{contact_name}}}},

For e-commerce folding furniture, the lowest FOB price does not always mean the lowest total cost. Carton dimensions can affect ocean freight, warehouse space and last-mile delivery.

Our engineering team pays close attention to structural design, folded dimensions and container-loading efficiency. For suitable SKUs, we can evaluate whether a packaging-volume reduction of around 10% is feasible without compromising function or protection.

This is an optimization target, not a guaranteed saving; the actual benefit depends on the SKU, packing method and freight rates.

If you send one existing product’s folded dimensions, carton size and target quantity, we can review potential improvements and discuss a comparable quotation.

{SIGN}""",
     "更小的纸箱能否降低您的到岸成本？", f"""您好，{{{{contact_name}}}}：

对于电商折叠家具，最低FOB单价不一定意味着最低综合成本。纸箱尺寸还会影响海运费、仓储空间和尾程配送费用。

我们的工程团队重视结构设计、折叠尺寸和装柜效率。针对适合的SKU，我们可以评估是否有机会在不牺牲功能和包装保护的前提下，将包装体积优化约10%。

这属于优化目标，并非保证节省；实际收益取决于产品、包装方式和物流价格。

您可以提供一款现有产品的折叠尺寸、外箱尺寸和预计数量，我们可以评估优化空间并讨论可比报价。

{SIGN_ZH}"""),
    (5, "STANDARD", "May we quote one SKU for your next sourcing review?", f"""Hi {{{{contact_name}}}},

I’ll keep this final note brief. If {{{{brand}}}} is reviewing folding chairs, camping beds or folding tables for an upcoming sourcing cycle, we would welcome the opportunity to quote.

We can work from an existing specification or discuss an ODM concept. Our focus is practical: product differentiation, process-level quality checks and packaging efficiency.

You can simply reply with a product photo/link, specifications, estimated order quantity, target market and any testing requirements. We’ll review feasibility and prepare a quotation based on the information available.

If now is not the right time, when is your next supplier review or new-product planning window?

Thank you for considering Hitree.

{SIGN}""",
     "能否为贵司下次采购评估报价一款SKU？", f"""您好，{{{{contact_name}}}}：

最后简短跟进一次。如果贵品牌近期计划采购折叠椅、露营床或折叠桌，我们非常希望获得一次报价机会。

我们既可以根据现有产品规格报价，也可以讨论ODM新品。重点关注产品差异化、工序品质管控和包装效率。

您只需回复产品图片或链接、规格、预计采购数量、目标市场及测试要求。我们会先评估可行性，再依据已有信息准备报价。

如果目前不是合适时机，方便告知贵司下一次供应商评估或新品规划大概在什么时候吗？

感谢考虑嗨趣！

{SIGN_ZH}"""),
]
