"""示例开发信模板（开发测试用，非客户审定内容，不能用于正式发信）。

内容为本项目自行撰写的通用英文示例；不含价格、交期承诺、认证等需要客户确认的说法。
客户审定的五封原文到位后，在「获客 → 开发信模板」里新建版本录入，替换本示例。
"""

SAMPLE_VERSION = "sample-1"
SAMPLE_NAME = "示例模板（不能用于正式发信）"
SAMPLE_DAY_OFFSETS = [0, 3, 8, 14, 22]
SAMPLE_NOTES = "开发测试用示例，内容不是客户审定版。正式环境不能审定和启用。"

SIGNATURE = "Best regards,\n{{sender_name}}\n{{sender_company}}"

SAMPLE_LETTERS = [
    # (第几封, 版本, 标题, 正文)
    (1, "STANDARD", "{{product_category}} for {{brand}}", f"""Hi {{{{contact_name}}}},

I'm {{{{sender_name}}}} from {{{{sender_company}}}}, an outdoor furniture manufacturer.

I came across {{{{company_name}}}} and saw that you carry {{{{product_category}}}}. We make ranges in the same area, with a focus on {{{{buyer_need}}}}.

{{{{custom_paragraph}}}}

Would it be useful if I sent a short selection of designs that could sit alongside your current range?

{SIGNATURE}"""),
    (1, "EXPLORATORY", "Outdoor furniture supplier for {{company_name}}", f"""Hi {{{{contact_name}}}},

I'm {{{{sender_name}}}} from {{{{sender_company}}}}, an outdoor furniture manufacturer.

I came across {{{{company_name}}}} and wanted to ask: which outdoor furniture categories are you sourcing at the moment? If you tell me what you focus on, I can send a few designs that are actually relevant instead of a full catalogue.

{{{{custom_paragraph}}}}

{SIGNATURE}"""),
    (2, "STANDARD", "Re: outdoor furniture for {{brand}}", f"""Hi {{{{contact_name}}}},

Just following up on my note from a few days ago, in case it got buried.

If outdoor furniture is something {{{{company_name}}}} is reviewing for the coming season, I'm happy to share a handful of options so you can see whether our style and build quality fit {{{{brand}}}}.

{SIGNATURE}"""),
    (3, "STANDARD", "A few {{product_category}} ideas", f"""Hi {{{{contact_name}}}},

I put together a few ideas around {{{{product_category}}}} that I think could work for {{{{brand}}}}, especially for {{{{buyer_need}}}}.

If any of them look interesting, I can send detailed photos and specifications for that design.

{SIGNATURE}"""),
    (3, "EXPLORATORY", "Quick question about your outdoor range", f"""Hi {{{{contact_name}}}},

A quick question: is {{{{company_name}}}} adding new outdoor furniture this year, or is the range already set?

Either answer helps me know whether to stay in touch now or check back later.

{SIGNATURE}"""),
    (4, "STANDARD", "Still relevant for {{brand}}?", f"""Hi {{{{contact_name}}}},

I don't want to fill your inbox, so just one short reminder: if new outdoor furniture suppliers are on your list this year, I'd be glad to help.

If the timing isn't right, no problem at all.

{SIGNATURE}"""),
    (5, "STANDARD", "Send us your next outdoor furniture request", f"""Hi {{{{contact_name}}}},

This is my last note for now.

Whenever {{{{company_name}}}} has an upcoming outdoor furniture project, feel free to send us the request (designs, sizes, materials and quantities). We'll review it and come back with a proposal for {{{{brand}}}}.

{SIGNATURE}"""),
]

# 重点句（审核页面高亮）：第 1 封标准版的提问句。
SAMPLE_EMPHASIS = {
    (1, "STANDARD"): ["Would it be useful if I sent a short selection of designs that could sit alongside your current range?"],
}
