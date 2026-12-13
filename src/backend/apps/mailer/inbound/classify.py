"""规则分类（不调 AI）。顺序：退信 → 投诉 → 自动回复 → 退订 → 其余算真人回信。

规则宁可保守：拿不准的退信不进禁止发送名单（只记录），拿不准的自动回复按真人回信处理（会停发，最坏是少发几封）。
"""
import re
from dataclasses import dataclass

from .parse import ParsedEmail

BOUNCE_SENDERS = re.compile(r"^(mailer-daemon|postmaster|mail-daemon|bounces?|mailerdaemon)@", re.I)
BOUNCE_SUBJECTS = re.compile(
    r"undeliver|delivery status notification|delivery (has )?failed|failure notice|returned mail|"
    r"mail delivery (failed|system)|could not be delivered|unzustellbar|non remis|non recapitabile|"
    r"no se pudo entregar|系统退信|退信", re.I)
# 永久失败的典型说法（没有标准报告时用）
PERMANENT_TEXT = re.compile(
    r"user unknown|no such user|unknown user|mailbox (unavailable|not found|does not exist)|recipient (address )?rejected|"
    r"address (not found|rejected)|does not exist|account (has been )?disabled|invalid recipient|"
    r"\b5\.1\.[0-9]\b|\b550\b|\b551\b|\b553\b", re.I)
TEMPORARY_TEXT = re.compile(r"mailbox (is )?full|quota|over quota|temporar|try again later|\b4\.\d\.\d\b|\b45[0-2]\b", re.I)
# 5.2.2 邮箱满了：虽然是 5 开头，按临时处理
TEMPORARY_STATUSES = {"5.2.2", "5.2.1"}

AUTO_SUBJECTS = re.compile(
    r"^(auto(matic)?[ -]?(reply|response|antwort)|out of (the )?office|abwesen|away from|on (annual )?leave|on vacation|"
    r"r[ée]ponse automatique|absence|risposta automatica|fuori ufficio|respuesta autom[aá]tica|fuera de la oficina|"
    r"automatisch|autoreply|自动回复|休假)", re.I)
AUTO_BODY = re.compile(
    r"\b(i am|i'm) (currently )?(out of (the )?office|away|on (annual )?leave|on vacation)|"
    r"\bwill be back on\b|\bwith limited access to (my )?e-?mail\b|\bbin (bis|ab) .{0,40}(nicht|abwesend)", re.I)

UNSUBSCRIBE_TEXT = re.compile(
    r"\b(unsubscribe|remove me|take me off|stop (sending|emailing)|do not (contact|email) (me|us)|"
    r"don'?t (contact|email) (me|us)|opt[ -]?out|no more emails|abmelden|keine (weiteren )?(e-?mails|werbung)|"
    r"d[ée]sinscri|désabonner|cancella(mi)?|disiscrivi|darme de baja|no me (env[ií]en|escriban))\b", re.I)


@dataclass
class Classification:
    category: str
    reason: str
    counterpart: str
    bounce_status: str = ""
    bounce_permanent: bool | None = None
    bounce_diagnostic: str = ""


def _reply_part(text: str) -> str:
    """只看对方新写的部分，去掉引用的我们原信（不然我们信尾的 unsubscribe 链接会被当成退订）。"""
    lines = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith(">"):
            continue
        if re.match(r"^(on .{5,200} wrote:|am .{5,200} schrieb|le .{5,200} a écrit|-{2,} ?original message|from: .+@)", stripped, re.I):
            break
        lines.append(line)
    return "\n".join(lines)


def _bounce(parsed: ParsedEmail) -> Classification | None:
    is_report = parsed.report_type == "delivery-status" or bool(parsed.reports)
    looks_like = bool(BOUNCE_SENDERS.match(parsed.from_address) and BOUNCE_SUBJECTS.search(parsed.subject))
    if not (is_report or looks_like):
        return None
    failed = [r for r in parsed.reports if r.action in ("failed", "")] or parsed.reports
    if failed:
        report = failed[0]
        status = report.status
        if report.action == "delayed" or status.startswith("4") or status in TEMPORARY_STATUSES:
            permanent = False
        elif status.startswith("5"):
            permanent = True
        else:
            permanent = None
        return Classification("BOUNCE", f"退信报告：{report.action or '失败'} {status}".strip(), report.recipient or parsed.original_to,
                              status, permanent, report.diagnostic)
    # 没有标准报告：从正文猜
    text = parsed.text[:5000]
    recipient = parsed.original_to
    if not recipient:
        match = re.search(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", text)
        recipient = match.group(0).lower() if match else ""
    temporary, hard = TEMPORARY_TEXT.search(text), PERMANENT_TEXT.search(text)
    permanent = False if temporary else (True if hard else None)
    hint = (temporary or hard).group(0) if (temporary or hard) else ""
    return Classification("BOUNCE", "退信（邮件服务器发来的投递失败通知）", recipient, "", permanent, hint[:200])


def classify(parsed: ParsedEmail) -> Classification:
    bounce = _bounce(parsed)
    if bounce:
        return bounce
    if parsed.report_type == "feedback-report" or parsed.feedback_type:
        return Classification("COMPLAINT", f"投诉报告（{parsed.feedback_type or 'abuse'}）", parsed.original_to)

    headers = parsed.headers
    auto_submitted = headers.get("auto-submitted", "").lower()
    if (auto_submitted and auto_submitted != "no") or "x-autoreply" in headers or "x-autorespond" in headers \
            or headers.get("precedence", "").lower() == "auto_reply":
        return Classification("AUTO_REPLY", "邮件头标明是自动回复", parsed.from_address)
    if AUTO_SUBJECTS.search(parsed.subject) or AUTO_BODY.search(parsed.text[:1500]):
        return Classification("AUTO_REPLY", "标题或正文是休假 / 自动回复的说法", parsed.from_address)

    own = _reply_part(parsed.text)
    if UNSUBSCRIBE_TEXT.search(parsed.subject) or (len(own) < 600 and UNSUBSCRIBE_TEXT.search(own)):
        return Classification("UNSUBSCRIBE", "对方要求不再发信", parsed.from_address)
    return Classification("REPLY", "真人回信", parsed.from_address)
