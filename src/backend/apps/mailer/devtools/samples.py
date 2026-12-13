"""模拟收到的邮件（测试和本机演示用）：客户回信、标准退信报告、非标准退信、休假自动回复、要求退订、投诉报告。"""
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from datetime import datetime, timezone

ORIGINAL_QUOTE = ("\n\nOn Mon, 7 Dec 2026 at 10:00, Lily Chen wrote:\n> Hi Anna,\n> I'm Lily from Hitree ...\n"
                  "> If you would rather not hear from us again, unsubscribe here: https://erp.example.com/u/x\n")


def _base(*, sender: str, to: str, subject: str, domain: str = "example.net") -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["Message-ID"] = make_msgid(domain=domain)
    return message


def reply(*, sender: str, to: str, original_id: str, subject: str = "Re: Outdoor furniture",
          text: str = "Hi Lily,\n\nThanks for reaching out. Could you send me your catalogue and a few photos of the bistro sets?\n\nBest,\nAnna",
          quote: bool = True) -> bytes:
    message = _base(sender=sender, to=to, subject=subject)
    if original_id:
        message["In-Reply-To"] = original_id
        message["References"] = original_id
    message.set_content(text + (ORIGINAL_QUOTE if quote else ""))
    return message.as_bytes()


def auto_reply(*, sender: str, to: str, original_id: str = "", headers: bool = True) -> bytes:
    message = _base(sender=sender, to=to, subject="Automatic reply: Outdoor furniture")
    if headers:
        message["Auto-Submitted"] = "auto-replied"
        message["X-Autoreply"] = "yes"
    if original_id:
        message["In-Reply-To"] = original_id
    message.set_content("Thank you for your email. I am currently out of the office and will be back on 4 January 2027.\n"
                        "For urgent matters please contact our office.")
    return message.as_bytes()


def unsubscribe_request(*, sender: str, to: str, original_id: str) -> bytes:
    return reply(sender=sender, to=to, original_id=original_id, subject="Re: Outdoor furniture",
                 text="Please remove me from your mailing list. Not interested.")


def _report(*, sender: str, to: str, subject: str, report_type: str, human: str, report_ctype: str, report: str,
            headers: str) -> bytes:
    boundary = make_msgid(domain="boundary")[1:-1].replace("@", "-")
    text = (f"From: {sender}\r\nTo: {to}\r\nSubject: {subject}\r\nDate: {format_datetime(datetime.now(timezone.utc))}\r\n"
            f"Message-ID: {make_msgid(domain='mx.example.net')}\r\nMIME-Version: 1.0\r\n"
            f'Content-Type: multipart/report; report-type={report_type}; boundary="{boundary}"\r\n\r\n'
            f"--{boundary}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{human}\r\n"
            f"--{boundary}\r\nContent-Type: {report_ctype}\r\n\r\n{report}\r\n"
            f"--{boundary}\r\nContent-Type: text/rfc822-headers\r\n\r\n{headers}\r\n--{boundary}--\r\n")
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode()


def dsn_bounce(*, mailbox: str, failed: str, original_id: str, status: str = "5.1.1",
               diagnostic: str = "smtp; 550 5.1.1 <{rcpt}>: Recipient address rejected: User unknown") -> bytes:
    action = "delayed" if status.startswith("4") else "failed"
    return _report(
        sender="MAILER-DAEMON@mx.example.net", to=mailbox, subject="Undelivered Mail Returned to Sender",
        report_type="delivery-status",
        human=f"I'm sorry to have to inform you that your message could not be delivered to one or more recipients.\n\n<{failed}>: {status}",
        report_ctype="message/delivery-status",
        report=(f"Reporting-MTA: dns; mx.example.net\n\nFinal-Recipient: rfc822; {failed}\nOriginal-Recipient: rfc822;{failed}\n"
                f"Action: {action}\nStatus: {status}\nDiagnostic-Code: {diagnostic.format(rcpt=failed)}\n"),
        headers=f"From: Lily Chen <{mailbox}>\nTo: {failed}\nSubject: Outdoor furniture\nMessage-ID: {original_id}\n",
    )


def plain_bounce(*, mailbox: str, failed: str, text: str = "") -> bytes:
    """有些邮件服务器的退信没有标准报告，只有一段文字。"""
    message = _base(sender="postmaster@mail.example.org", to=mailbox, subject="Delivery Status Notification (Failure)")
    message.set_content(text or f"Delivery to the following recipient failed permanently:\n\n     {failed}\n\n"
                                 "Technical details of permanent failure:\nThe email account that you tried to reach does not exist.")
    return message.as_bytes()


def complaint(*, mailbox: str, complainer: str, original_id: str) -> bytes:
    return _report(
        sender="fbl@isp.example.com", to=mailbox, subject="Complaint about message", report_type="feedback-report",
        human="This is an email abuse report.", report_ctype="message/feedback-report",
        report="Feedback-Type: abuse\nUser-Agent: ISP-FBL/1.0\nVersion: 1\n",
        headers=f"From: <{mailbox}>\nTo: {complainer}\nMessage-ID: {original_id}\n",
    )
