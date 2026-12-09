"""把收到的原始邮件解析成需要的几项：发件人、标题、纯文本正文、引用的原邮件、附件名、退信报告。"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from html import unescape

MAX_BODY = 20000
MESSAGE_ID_RE = re.compile(r"<[^<>\s]+>")


@dataclass
class DeliveryReport:
    """退信报告（RFC 3464 delivery-status）里的一个收件人。"""

    recipient: str
    action: str  # failed / delayed / delivered …
    status: str  # 5.1.1
    diagnostic: str


@dataclass
class ParsedEmail:
    message_id: str
    in_reply_to: str
    references: list[str]
    from_address: str
    from_name: str
    to_addresses: list[str]
    subject: str
    text: str
    date: datetime | None
    headers: dict[str, str]
    attachment_names: list[str] = field(default_factory=list)
    content_type: str = ""
    report_type: str = ""
    reports: list[DeliveryReport] = field(default_factory=list)
    # 退信 / 投诉里附带的原邮件头：用来对上我们发的是哪封
    original_message_id: str = ""
    original_to: str = ""
    feedback_type: str = ""


def _ids(value: str) -> list[str]:
    return MESSAGE_ID_RE.findall(value or "")


def _text_from_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style).*?</\1>", "", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", html)
    return re.sub(r"\n{3,}", "\n\n", unescape(re.sub(r"<[^>]+>", "", html))).strip()


def _decode(part) -> str:
    try:
        return part.get_content()
    except (LookupError, UnicodeDecodeError, AssertionError):
        payload = part.get_payload(decode=True) or b""
        return payload.decode("utf-8", errors="replace")


def _parse_fields(block: str) -> list[dict[str, str]]:
    """delivery-status 正文是几组「字段: 值」，组之间空行隔开。"""
    groups, current, last = [], {}, ""
    for line in (block or "").splitlines():
        if not line.strip():
            if current:
                groups.append(current)
            current, last = {}, ""
            continue
        if line[:1] in " \t" and last:
            current[last] += " " + line.strip()
            continue
        name, _, value = line.partition(":")
        last = name.strip().lower()
        current[last] = value.strip()
    if current:
        groups.append(current)
    return groups


def _address_field(value: str) -> str:
    # 「rfc822; anna@example.com」
    return value.split(";", 1)[-1].strip().strip("<>").lower()


def parse_email(raw: bytes) -> ParsedEmail:
    message: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)
    headers = {key.lower(): str(value) for key, value in message.items()}
    name, address = parseaddr(headers.get("from", ""))
    try:
        date = parsedate_to_datetime(headers["date"]) if headers.get("date") else None
    except (TypeError, ValueError):
        date = None
    parsed = ParsedEmail(
        message_id=(_ids(headers.get("message-id", "")) or [""])[0],
        in_reply_to=(_ids(headers.get("in-reply-to", "")) or [""])[0],
        references=_ids(headers.get("references", "")),
        from_address=address.strip().lower(),
        from_name=name.strip()[:200],
        to_addresses=[addr.lower() for _, addr in getaddresses([headers.get("to", "")]) if addr],
        subject=" ".join(headers.get("subject", "").split())[:500],
        text="",
        date=date,
        headers=headers,
        content_type=message.get_content_type(),
        report_type=(message.get_param("report-type") or "").lower() if message.get_content_type() == "multipart/report" else "",
    )
    plain, html = [], []
    for part in message.walk():
        ctype = part.get_content_type()
        if ctype == "message/delivery-status":
            payload = part.get_payload()
            blocks = payload if isinstance(payload, list) else []
            groups = [{k.lower(): " ".join(str(v).split()) for k, v in block.items()} for block in blocks] \
                if blocks else _parse_fields(payload if isinstance(payload, str) else "")
            for group in groups:
                recipient = group.get("final-recipient") or group.get("original-recipient")
                if recipient:
                    parsed.reports.append(DeliveryReport(
                        recipient=_address_field(recipient), action=group.get("action", "").lower(),
                        status=group.get("status", "").split()[0] if group.get("status") else "",
                        diagnostic=group.get("diagnostic-code", "")[:500]))
            continue
        if part.is_multipart() and ctype != "message/rfc822":
            continue
        filename = part.get_filename()
        disposition = (part.get_content_disposition() or "").lower()
        if ctype == "message/feedback-report":
            for group in _parse_fields(_decode(part) if isinstance(part.get_payload(), str) else str(part.get_payload()[0])):
                parsed.feedback_type = parsed.feedback_type or group.get("feedback-type", "").lower()
            continue
        if ctype in ("text/rfc822-headers", "message/rfc822", "message/rfc822-headers"):
            original = part.get_payload()[0] if ctype == "message/rfc822" and isinstance(part.get_payload(), list) else None
            text = str(original) if original is not None else _decode(part)
            original_headers = BytesParser(policy=policy.default).parsebytes(text.encode("utf-8", "replace"), headersonly=True)
            parsed.original_message_id = (_ids(str(original_headers.get("message-id", ""))) or [""])[0]
            parsed.original_to = parseaddr(str(original_headers.get("to", "")))[1].lower()
            continue
        if filename or disposition == "attachment":
            if filename:
                parsed.attachment_names.append(filename[:200])
            continue
        if ctype == "text/plain":
            plain.append(_decode(part))
        elif ctype == "text/html":
            html.append(_decode(part))
    text = "\n".join(plain).strip() or _text_from_html("\n".join(html))
    parsed.text = text.replace("\r\n", "\n")[:MAX_BODY]
    return parsed
