"""上线检查（M6-T2）：上线前、试运行每天开工前跑一次。只读检查，不发信、不改数据。

每项输出「通过 / 提醒 / 不通过」；有不通过时命令以非零状态退出。
"""
import imaplib
import smtplib
import socket
import ssl
import struct
import urllib.error
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Max
from django.utils import timezone

from apps.ai_gateway.registry import get_kb_client
from apps.mailer.credentials import CredentialError, decrypt_password
from apps.mailer.models import Mailbox, SecurityMode, Suppression
from apps.mailer.safety import outreach_environment
from apps.mailer.transport.imap import send_client_id
from apps.outreach.emailcheck import _nameservers, _query, _skip_name
from apps.outreach.models import TemplateSet
from apps.outreach.net import DIRECT

PASS, WARN, FAIL = "通过", "提醒", "不通过"
TIMEOUT = 20


def txt_records(name: str) -> list[str] | None:
    """返回 TXT 记录；查不到返回 []，DNS 不通返回 None。"""
    for server in _nameservers():
        try:
            rcode, answers, data = _query(name, 16, server)
        except (OSError, struct.error, UnicodeError):
            continue
        if rcode == 3:
            return []
        if rcode != 0:
            continue
        return parse_txt(data, answers)
    return None


def parse_txt(data: bytes, answers: int) -> list[str]:
    offset = _skip_name(data, 12) + 4
    records = []
    for _ in range(answers):
        offset = _skip_name(data, offset)
        rtype, _, _, rdlength = struct.unpack(">HHIH", data[offset:offset + 10])
        rdata, offset = data[offset + 10:offset + 10 + rdlength], offset + 10 + rdlength
        if rtype != 16:  # CNAME 等跳过
            continue
        parts, i = [], 0
        while i < len(rdata):
            parts.append(rdata[i + 1:i + 1 + rdata[i]].decode("utf-8", "replace"))
            i += 1 + rdata[i]
        records.append("".join(parts))
    return records


def smtp_login(mailbox: Mailbox, password: str) -> str:
    """只登录不发信；返回空串表示成功，否则返回错误说明。"""
    try:
        if mailbox.smtp_security == SecurityMode.SSL:
            client = smtplib.SMTP_SSL(mailbox.smtp_host, mailbox.smtp_port, timeout=TIMEOUT, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(mailbox.smtp_host, mailbox.smtp_port, timeout=TIMEOUT)
        with client:
            client.ehlo()
            if mailbox.smtp_security == SecurityMode.STARTTLS:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if mailbox.username and password:
                client.login(mailbox.username, password)
        return ""
    except (smtplib.SMTPException, OSError, socket.timeout) as exc:
        return f"{type(exc).__name__}: {str(exc)[:200]}"


def imap_login(mailbox: Mailbox, password: str) -> str:
    try:
        if mailbox.imap_security == SecurityMode.SSL:
            conn = imaplib.IMAP4_SSL(mailbox.imap_host, mailbox.imap_port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
        else:
            conn = imaplib.IMAP4(mailbox.imap_host, mailbox.imap_port, timeout=TIMEOUT)
            if mailbox.imap_security == SecurityMode.STARTTLS:
                conn.starttls(ssl_context=ssl.create_default_context())
        try:
            conn.login(mailbox.username, password)
            send_client_id(conn)
            typ, data = conn.select("INBOX", readonly=True)  # 163 等邮箱登录能过、打开收件箱才报错
            if typ != "OK":
                return f"打不开收件箱：{b' '.join(x for x in data if isinstance(x, bytes)).decode('utf-8', 'replace')[:200]}"
        finally:
            try:
                conn.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
        return ""
    except (imaplib.IMAP4.error, OSError, socket.timeout) as exc:
        return f"{type(exc).__name__}: {str(exc)[:200]}"


class Command(BaseCommand):
    help = "上线检查：发信开关、加密密钥、AI、模板、邮箱登录、发信域名 DNS、退订链接、后台任务、知识库、旧 CRM 名单。只读，不发信。"

    def add_arguments(self, parser):
        parser.add_argument("--skip-network", action="store_true", help="不连邮箱服务器、不查 DNS、不调用 AI（离线自查用）")
        parser.add_argument("--dkim-selector", action="append", default=[],
                            help="DKIM 选择器（邮箱服务商给的，例如 腾讯企业邮 默认没有固定值，要到域名管理后台看）；可写多个")

    def handle(self, *args, **options):
        self.results = []
        network = not options["skip_network"]
        env = outreach_environment()
        self.report("运行环境", PASS if env == "production" else WARN, env)
        if env == "production":
            self.report("发信总开关", PASS if settings.OUTREACH_SEND_ENABLED else WARN,
                        "已打开" if settings.OUTREACH_SEND_ENABLED else "关着（部署后先关着，试运行当天再打开）")
        base = settings.OUTREACH_PUBLIC_BASE_URL or ""
        ok = base.startswith("https://") and "localhost" not in base and "127.0.0.1" not in base
        self.report("退订链接地址", PASS if ok else (FAIL if env == "production" else WARN), base or "没设置")
        if network and ok:
            self.check_unsubscribe_page(base)

        mailboxes = list(Mailbox.objects.filter(is_active=True, use_for_sending=True).order_by("email_address"))
        self.report("发件地址", PASS if mailboxes else FAIL, f"启用 {len(mailboxes)} 个")
        passwords = {}
        for mailbox in Mailbox.objects.filter(is_active=True).order_by("email_address"):
            try:
                passwords[mailbox.pk] = decrypt_password(mailbox.password_ciphertext) if mailbox.password_ciphertext else ""
            except CredentialError as exc:
                self.report(f"密码解密 {mailbox.email_address}", FAIL, f"{exc}（加密密钥和保存密码时不一致？）")
                continue
            if mailbox.paused_at:
                self.report(f"自动暂停 {mailbox.email_address}", WARN, mailbox.pause_reason)
            if not network:
                continue
            error = smtp_login(mailbox, passwords[mailbox.pk])
            self.report(f"发信登录 {mailbox.email_address}", FAIL if error else PASS, error or f"{mailbox.smtp_host}:{mailbox.smtp_port}")
            if mailbox.imap_enabled:
                error = imap_login(mailbox, passwords[mailbox.pk])
                self.report(f"收信登录 {mailbox.email_address}", FAIL if error else PASS, error or f"{mailbox.imap_host}:{mailbox.imap_port}")
            else:
                self.report(f"收信 {mailbox.email_address}", FAIL if env == "production" else WARN, "没打开收信：退信、回信、退订都收不到")

        if network:
            for domain in sorted({m.email_address.rsplit("@", 1)[-1].lower() for m in mailboxes}):
                self.check_dns(domain, options["dkim_selector"])

        template = TemplateSet.objects.filter(is_active=True).first()
        self.report("开发信模板", PASS if template and template.approved_by_employee_id else FAIL,
                    f"{template.name}（{template.version}）" + ("" if template.approved_by_employee_id else "，未审核")
                    if template else "没有启用的模板")

        if network:
            from apps.ai_gateway.services import test_connection
            result = test_connection()
            self.report("AI 连接", PASS if result["ok"] else FAIL,
                        f"模型 {result.get('model')}，{result.get('latency_ms')} 毫秒" if result["ok"] else f"[{result['error_code']}] {result['error']}")

        try:
            items = get_kb_client().list_items([])
            self.report("知识库", PASS if items else FAIL, f"读到 {len(items)} 页（{settings.OUTREACH_KB_PROVIDER}）")
        except Exception as exc:  # noqa: BLE001 — 任何原因读不了都要报出来
            self.report("知识库", FAIL, f"{type(exc).__name__}: {str(exc)[:200]}")

        last_check = Mailbox.objects.filter(is_active=True, imap_enabled=True).aggregate(m=Max("imap_checked_at"))["m"]
        fresh = last_check and timezone.now() - last_check < timedelta(minutes=15)
        self.report("后台任务", PASS if fresh else FAIL,
                    f"最近一次读信 {timezone.localtime(last_check):%Y-%m-%d %H:%M}" if last_check else "从没读过信：后台任务没跑，或没有邮箱打开收信")

        last_import = Suppression.objects.filter(source_system="legacy_crm").aggregate(m=Max("updated_at"))["m"]
        stale = not last_import or timezone.now() - last_import > timedelta(days=7)
        self.report("旧 CRM 名单", WARN if stale else PASS,
                    (f"最后导入 {timezone.localtime(last_import):%Y-%m-%d}" if last_import else "没导入过")
                    + ("；旧 CRM 还在发信时，超过 7 天要用最新旧库重导（import_legacy_blocklist）" if stale else ""))

        failed = [name for name, level, _ in self.results if level == FAIL]
        warned = sum(1 for _, level, _ in self.results if level == WARN)
        self.stdout.write(f"\n共 {len(self.results)} 项：不通过 {len(failed)}，提醒 {warned}")
        if failed:
            raise CommandError("不通过：" + "、".join(failed))

    def check_unsubscribe_page(self, base: str):
        """用一个随机令牌 GET 退订页：GET 只显示确认按钮，不会退订任何人。"""
        url = f"{base.rstrip('/')}/api/v1/outreach/unsubscribe/{uuid.uuid4()}/"
        try:
            with DIRECT.open(url, timeout=TIMEOUT) as response:
                body = response.read(4096).decode("utf-8", "replace")
            ok = response.status == 200 and "Unsubscribe" in body
            self.report("退订页能打开", PASS if ok else FAIL, f"HTTP {response.status}" + ("" if ok else "，内容不是退订页"))
        except (urllib.error.URLError, OSError) as exc:
            self.report("退订页能打开", FAIL, f"{url}：{str(exc)[:200]}")

    def check_dns(self, domain: str, selectors: list[str]):
        spf = txt_records(domain)
        if spf is None:
            self.report(f"DNS {domain}", WARN, "DNS 查不了，跳过 SPF / DMARC / DKIM")
            return
        spf = [r for r in spf if r.lower().startswith("v=spf1")]
        self.report(f"SPF {domain}", PASS if len(spf) == 1 else FAIL,
                    spf[0][:200] if len(spf) == 1 else ("没有 SPF 记录" if not spf else "有多条 SPF 记录（只能有一条）"))
        dmarc = [r for r in (txt_records(f"_dmarc.{domain}") or []) if r.lower().startswith("v=dmarc1")]
        self.report(f"DMARC {domain}", PASS if dmarc else FAIL, dmarc[0][:200] if dmarc else "没有 DMARC 记录")
        if not selectors:
            self.report(f"DKIM {domain}", WARN, "没给 --dkim-selector，没查；到邮箱服务商后台确认 DKIM 已开")
        for selector in selectors:
            found = [r for r in (txt_records(f"{selector}._domainkey.{domain}") or []) if "p=" in r]
            self.report(f"DKIM {domain}（{selector}）", PASS if found else FAIL, "有" if found else "没有这个选择器的 DKIM 记录")

    def report(self, name: str, level: str, detail: str):
        self.results.append((name, level, detail))
        style = {PASS: self.style.SUCCESS, WARN: self.style.WARNING, FAIL: self.style.ERROR}[level]
        self.stdout.write(f"{style(f'[{level}]')} {name}：{detail}")
