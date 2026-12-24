"""邮箱检查（M5-T5）：格式、一次性邮箱、域名能不能收信（MX 记录）；info@ 这类通用邮箱单独标出，不算无效。

不连对方的邮件服务器做「探测」（容易被拉黑）。没有装 DNS 库，这里用标准库发一个最简单的 DNS 查询。
"""
import random
import socket
import struct
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.mailer.safety import outreach_environment

from .models import EmailStatus, LeadContact
from .normalization import normalize_email

GENERIC_LOCAL_PARTS = {
    "info", "sales", "contact", "office", "hello", "hi", "admin", "support", "service", "services", "enquiries", "enquiry",
    "inquiry", "inquiries", "mail", "email", "team", "marketing", "orders", "order", "shop", "store", "help", "general",
    "kontakt", "vertrieb", "verkauf", "einkauf", "buero", "büro", "post", "info-de", "commerciale", "vendite", "ventas",
    "contacto", "comercial", "compras", "acquisti", "achats", "bonjour", "purchasing", "procurement", "buying", "export",
    "import", "reception", "customerservice", "noreply", "no-reply",
}
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "temp-mail.org", "yopmail.com",
    "trashmail.com", "sharklasers.com", "getnada.com", "dispostable.com", "maildrop.cc", "throwawaymail.com", "fakeinbox.com",
}
DOMAIN_ONLY = "域名能收信，邮箱没验过"
TEST_SUFFIXES = (".test", ".example", ".invalid", ".localhost")


@dataclass(frozen=True)
class EmailCheck:
    status: str
    detail: str
    generic: bool


# ── DNS ──

def _nameservers() -> list[str]:
    servers = []
    try:
        with open("/etc/resolv.conf", encoding="utf-8") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) >= 2 and parts[0] == "nameserver":
                    servers.append(parts[1])
    except OSError:
        pass
    return servers[:2]


def _query(domain: str, qtype: int, server: str, timeout: float = 3.0) -> tuple[int, int, bytes]:
    """返回（rcode，回答条数，原始回包）。"""
    ident = random.randint(0, 0xFFFF)
    question = b"".join(bytes([len(label)]) + label.encode("ascii") for label in domain.split(".")) + b"\x00"
    packet = struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + question + struct.pack(">HH", qtype, 1)
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(packet, (server, 53))
        data, _ = sock.recvfrom(4096)
    reply_id, flags, _, ancount, _, _ = struct.unpack(">HHHHHH", data[:12])
    if reply_id != ident:
        raise OSError("DNS reply id mismatch")
    return flags & 0x000F, ancount, data


def _skip_name(data: bytes, offset: int) -> int:
    while True:
        length = data[offset]
        if length == 0:
            return offset + 1
        if length & 0xC0 == 0xC0:  # 压缩指针
            return offset + 2
        offset += 1 + length


def _null_mx(data: bytes) -> bool:
    """只有一条 MX 且指向「.」= 明确声明不收邮件（RFC 7505）。"""
    offset = _skip_name(data, 12) + 4  # 问题部分：名字 + 类型 + 类别
    offset = _skip_name(data, offset)
    _, _, _, rdlength = struct.unpack(">HHIH", data[offset:offset + 10])
    rdata = data[offset + 10:offset + 10 + rdlength]
    return rdlength == 3 and rdata[2] == 0


def lookup_mail_domain(domain: str) -> str:
    """返回 MX / A_ONLY / NONE / NXDOMAIN / UNKNOWN。"""
    servers = _nameservers()
    for server in servers:
        try:
            rcode, answers, data = _query(domain, 15, server)
            if rcode == 3:
                return "NXDOMAIN"
            if rcode == 0 and answers:
                return "NONE" if answers == 1 and _null_mx(data) else "MX"
            if rcode == 0:
                rcode, answers, _ = _query(domain, 1, server)
                return "A_ONLY" if rcode == 0 and answers else "NONE"
        except (OSError, struct.error, UnicodeError):
            continue
    return "UNKNOWN"


# ── 检查 ──

def check_email(email: str, *, lookup=lookup_mail_domain) -> EmailCheck:
    normalized = normalize_email(email)
    if not normalized:
        return EmailCheck(EmailStatus.INVALID, "邮箱格式不对", False)
    local, domain = normalized.rsplit("@", 1)
    generic = local.split("+", 1)[0] in GENERIC_LOCAL_PARTS
    if domain in DISPOSABLE_DOMAINS:
        return EmailCheck(EmailStatus.INVALID, "一次性邮箱", generic)
    if domain.endswith(TEST_SUFFIXES) and outreach_environment() != "production":
        return EmailCheck(EmailStatus.VALID, "测试域名，不查", generic)
    result = lookup(domain)
    if result == "MX":
        return EmailCheck(EmailStatus.UNVERIFIED, DOMAIN_ONLY, generic)
    if result == "A_ONLY":
        return EmailCheck(EmailStatus.RISKY, "域名没有邮件服务器记录（MX），可能收不到", generic)
    if result == "NXDOMAIN":
        return EmailCheck(EmailStatus.INVALID, "域名不存在", generic)
    if result == "NONE":
        return EmailCheck(EmailStatus.INVALID, "域名不收邮件", generic)
    return EmailCheck(EmailStatus.UNVERIFIED, "暂时查不了（DNS 没响应），下次再查", generic)


def check_contacts(contacts, *, lookup=lookup_mail_domain, now=None) -> int:
    """检查并保存一批联系人的邮箱；同一个域名只查一次。返回检查了几个。
    XFindly 这类渠道逐个验过的，保留它的结果；只有域名根本收不了信时才改成无效。"""
    now = now or timezone.now()
    cache: dict[str, str] = {}

    def cached(domain):
        if domain not in cache:
            cache[domain] = lookup(domain)
        return cache[domain]

    count = 0
    for contact in contacts:
        if not contact.email:
            continue
        result = check_email(contact.email, lookup=cached)
        with transaction.atomic():
            rows = LeadContact.objects.filter(pk=contact.pk)
            if result.status != EmailStatus.INVALID:
                rows = rows.filter(email_verified_by="")
            rows.update(email_status=result.status, email_check_detail=result.detail[:200], is_generic_email=result.generic,
                        email_checked_at=now, email_verified_by="")
        count += 1
    return count
