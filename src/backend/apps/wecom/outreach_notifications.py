"""收信事务提交后的通知入口。只登记事件，企微联网投递留给通知进程。"""

from uuid import UUID

EVENT_CODE = "OUTREACH_CUSTOMER_REPLIED"
OWNER_SCOPE = "INBOUND_OWNER"
OBJECT_TYPE = "outreach.InboundLink"


def _line(value, byte_limit, fallback=""):
    # 外部邮件头或 AI 摘要不能插入额外的卡片行，超长内容保留在收件箱。
    text = " ".join("".join(c if c.isprintable() else " " for c in str(value or "")).split())
    data = text.encode("utf-8")
    if len(data) > byte_limit:
        return data[:byte_limit - 3].decode("utf-8", errors="ignore") + "…"
    return text or fallback


def without_missing_ai_fields(template, context):
    """无判断结果时省略对应行，混排时保留同一行的其他字段。"""
    from .notification_catalog import VARIABLE

    omitted = {key for key in ("intent", "summary_zh") if not context.get(key)}
    if not omitted:
        return template
    lines = []
    for line in template.split("\n"):
        fields = set(VARIABLE.findall(line))
        if fields and fields <= omitted:
            continue
        lines.append(VARIABLE.sub(lambda match: "" if match[1] in omitted else match[0], line))
    return "\n".join(lines)


def register_customer_reply(*, link_id, owner_employee_id, notice, **kwargs):
    from .notification_services import register_business_event

    if not owner_employee_id:
        return
    link_id = UUID(str(link_id))
    return register_business_event(
        event_code=EVENT_CODE,
        idempotency_key=f"outreach-reply:{link_id}",
        object_type=OBJECT_TYPE,
        object_id=link_id,
        context={
            "owner_employee_id": str(owner_employee_id),
            "company_name": _line(notice.get("company_name"), 190, "未填写公司"),
            "contact_name": _line(notice.get("contact_name"), 150, "未填写"),
            "contact_email": _line(notice.get("contact_email"), 254, "未填写"),
            "subject": _line(notice.get("subject"), 480, "（无主题）"),
            "received_at": _line(notice.get("received_at"), 50, "未知"),
            "intent": _line(notice.get("intent"), 72),
            "summary_zh": _line(notice.get("summary_zh"), 530),
        },
    )
