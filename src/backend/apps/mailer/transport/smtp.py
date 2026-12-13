"""真实 SMTP 发送器。只负责「把一封已组好的信交给 SMTP 服务器」，排队、上限、名单检查在 queue.py。"""
import smtplib
import socket
import ssl
from email import policy
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from .base import OutboundEmail, SendResult, SmtpEndpoint

TIMEOUT_SECONDS = 30
# 默认 78 字符折行会把较长的 List-Unsubscribe 链接编码成邮件客户端不认的格式；RFC 5322 允许单行 998 字符。
MAIL_POLICY = policy.SMTP.clone(max_line_length=998)


def build_mime(message: OutboundEmail) -> EmailMessage:
    mime = EmailMessage(policy=MAIL_POLICY)
    mime["From"] = formataddr((message.from_name, message.from_address)) if message.from_name else message.from_address
    mime["To"] = message.to_address
    mime["Subject"] = message.subject
    domain = message.from_address.rsplit("@", 1)[-1]
    mime["Message-ID"] = message.message_id or make_msgid(domain=domain)
    if message.in_reply_to:
        mime["In-Reply-To"] = message.in_reply_to
    if message.references:
        mime["References"] = " ".join(message.references)
    for name, value in message.headers.items():
        mime[name] = value
    mime.set_content(message.text_body or "")
    if message.html_body:
        mime.add_alternative(message.html_body, subtype="html")
    return mime


def _failure(code: str, exc: Exception, *, temporary: bool) -> SendResult:
    return SendResult(accepted=False, message_id="", error_code=code, temporary=temporary, error_detail=str(exc)[:1000])


class SmtpMailSender:
    def send(self, endpoint: SmtpEndpoint, message: OutboundEmail) -> SendResult:
        mime = build_mime(message)
        try:
            if endpoint.security == "SSL":
                client = smtplib.SMTP_SSL(endpoint.host, endpoint.port, timeout=TIMEOUT_SECONDS,
                                          context=ssl.create_default_context())
            else:
                client = smtplib.SMTP(endpoint.host, endpoint.port, timeout=TIMEOUT_SECONDS)
            with client:
                client.ehlo()
                if endpoint.security == "STARTTLS":
                    client.starttls(context=ssl.create_default_context())
                    client.ehlo()
                if endpoint.username and endpoint.password:
                    client.login(endpoint.username, endpoint.password)
                client.send_message(mime)
        except smtplib.SMTPAuthenticationError as exc:
            return _failure("AUTH_FAILED", exc, temporary=False)
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _ in exc.recipients.values()]
            return _failure("RECIPIENT_REJECTED", exc, temporary=all(400 <= code < 500 for code in codes))
        except smtplib.SMTPSenderRefused as exc:
            return _failure("SENDER_REJECTED", exc, temporary=400 <= exc.smtp_code < 500)
        except smtplib.SMTPResponseException as exc:
            return _failure(f"SMTP_{exc.smtp_code}", exc, temporary=400 <= exc.smtp_code < 500)
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, socket.timeout, ConnectionError, OSError) as exc:
            return _failure("CONNECTION_FAILED", exc, temporary=True)
        except smtplib.SMTPException as exc:
            return _failure("SMTP_ERROR", exc, temporary=True)
        return SendResult(accepted=True, message_id=mime["Message-ID"])
