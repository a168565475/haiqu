"""从旧 CRM 搬发件邮箱（含授权码），业务员不用在新系统里再填一遍（D26）。

- 旧库（SQLite）只读打开；授权码用旧 CRM 服务器上的密钥文件解开，马上用 ERP 自己的密钥重新加密入库。
- 授权码不打印、不写日志、不进报告；报告里只有「能解开 / 解不开」。
- 归属：旧邮箱绑定的旧账号 → 按邮箱、姓名对上 ERP 员工；对不上的不导入，用 --map 指定。
- 导进来的邮箱发信、收信都关着：等旧 CRM 停掉这个邮箱的自动发信那天再打开，避免两边同时发。
- 已经在新系统里的邮箱地址不动。
"""
import base64
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from apps.mailer.credentials import encrypt_password
from apps.mailer.models import Mailbox, SecurityMode, SendSettings
from apps.organizations.models import Employee, EmployeeStatus

from .normalization import normalize_email

SOURCE = "legacy_crm"
FERNET_PREFIX = "fernet:v1:"
DPAPI_PREFIX = "dpapi:v1:"
START_DAILY_LIMIT = 20  # 试运行第 1 周每天 20 封（M6-Q2）


@dataclass
class Row:
    old_id: int
    email: str
    name: str
    old_owner: str
    employee: Employee | None = None
    secret: str = field(default="", repr=False)
    smtp_host: str = ""
    smtp_port: int = 465
    imap_host: str = ""
    imap_port: int = 993
    username: str = ""
    status: str = ""  # 空 = 可以导入
    login: str = ""

    @property
    def ok(self) -> bool:
        return not self.status


def _security(port: int) -> str:
    return SecurityMode.STARTTLS if port in (25, 587) else SecurityMode.SSL


@sensitive_variables()
def reveal(value: str, fernet) -> tuple[str, str]:
    """返回 (明文, 解不开的原因)。旧 CRM 三种存法：fernet:v1:（Linux 服务器）、dpapi:v1:（Windows）、无前缀（老版本原文）。"""
    value = str(value or "")
    if not value:
        return "", "旧系统没存授权码"
    if value.startswith(DPAPI_PREFIX):
        return "", "Windows 加密，只能在原来那台电脑上解开"
    if value.startswith(FERNET_PREFIX):
        if fernet is None:
            return "", "没给密钥文件"
        from cryptography.fernet import InvalidToken

        try:
            return fernet.decrypt(value[len(FERNET_PREFIX):].encode("ascii")).decode("utf-8"), ""
        except (InvalidToken, ValueError, UnicodeError):
            return "", "密钥文件对不上，解不开"
    return value, ""


def load_fernet(key_file: Path | None):
    if key_file is None:
        return None
    from cryptography.fernet import Fernet

    key = key_file.read_bytes().strip()
    base64.urlsafe_b64decode(key)  # 格式不对直接报错
    return Fernet(key)


def _employees() -> tuple[dict, dict, dict]:
    by_email, by_name, by_code = {}, {}, {}
    for employee in Employee.objects.filter(status=EmployeeStatus.ACTIVE).select_related("user"):
        for email in {normalize_email(employee.email or ""), normalize_email(getattr(employee.user, "email", "") or "")}:
            if email:
                by_email.setdefault(email, employee)
        by_name.setdefault(employee.display_name.strip(), employee)
        by_code[employee.employee_code] = employee
    return by_email, by_name, by_code


@sensitive_variables()
def read_rows(source: Path, key_file: Path | None, mapping: dict[str, str]) -> list[Row]:
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        accounts = conn.execute(
            "SELECT a.*, u.name AS user_name, u.email AS user_email FROM email_accounts a "
            "LEFT JOIN users u ON u.id = a.bound_user_id ORDER BY a.sort_order, a.id").fetchall()
    finally:
        conn.close()
    fernet = load_fernet(key_file)
    by_email, by_name, by_code = _employees()
    existing = set(Mailbox.objects.values_list("email_address", flat=True))
    rows, seen = [], set()
    for account in accounts:
        account = dict(account)
        email = normalize_email(account.get("smtp_user") or "")
        row = Row(old_id=account["id"], email=email or str(account.get("smtp_user") or ""),
                  name=(account.get("smtp_name") or account.get("user_name") or account.get("name") or "").strip(),
                  old_owner=(account.get("user_name") or "").strip(),
                  smtp_host=(account.get("smtp_host") or "").strip(), smtp_port=int(account.get("smtp_port") or 465),
                  imap_host=(account.get("imap_host") or "").strip(), imap_port=int(account.get("imap_port") or 993),
                  username=(account.get("smtp_user") or "").strip())
        rows.append(row)
        if not email or not row.smtp_host:
            row.status = "旧系统里没填完整（邮箱或发信服务器）"
            continue
        if email in seen:
            row.status = "重复"
            continue
        seen.add(email)
        if not int(account.get("is_active") or 0):
            row.status = "旧系统里已停用"
            continue
        if email in existing:
            row.status = "新系统里已有，不动"
            continue
        code = mapping.get(email)
        if code:
            row.employee = by_code.get(code)
            if row.employee is None:
                row.status = f"--map 给的员工编号 {code} 找不到"
                continue
        else:
            row.employee = (by_email.get(email) or by_email.get(normalize_email(account.get("user_email") or ""))
                            or by_name.get(row.old_owner))
            if row.employee is None:
                row.status = "对不上 ERP 员工，用 --map 指定"
                continue
        secret, problem = reveal(account.get("smtp_pass"), fernet)
        if problem:
            row.status = problem
            continue
        row.secret = secret
        imap_user = (account.get("imap_user") or "").strip()
        if imap_user and imap_user.lower() != row.username.lower():
            row.imap_host = ""  # 收信账号和发信账号不一样：新系统一个邮箱只存一套账号，先不导收信
    return rows


@sensitive_variables()
def check_logins(rows: list[Row], smtp_login, imap_login) -> None:
    """只登录不发信，把结果写进 row.login。"""
    for row in rows:
        if not row.ok:
            continue
        box = Mailbox(email_address=row.email, username=row.username, smtp_host=row.smtp_host, smtp_port=row.smtp_port,
                      smtp_security=_security(row.smtp_port), imap_host=row.imap_host, imap_port=row.imap_port,
                      imap_security=_security(row.imap_port))
        smtp = smtp_login(box, row.secret)
        imap = imap_login(box, row.secret) if row.imap_host else ""
        row.login = "能登录" if not smtp and not imap else "；".join(
            part for part in (f"发信登录失败 {smtp}" if smtp else "", f"收信登录失败 {imap}" if imap else "") if part)


@sensitive_variables()
def save(rows: list[Row]) -> int:
    cap = SendSettings.load().mailbox_daily_cap
    created = 0
    with transaction.atomic():
        for row in rows:
            if not row.ok or Mailbox.objects.filter(email_address=row.email).exists():
                continue
            Mailbox.objects.create(
                owner_employee=row.employee, email_address=row.email, display_name=(row.name or row.employee.display_name)[:150],
                username=row.username, password_ciphertext=encrypt_password(row.secret),
                smtp_host=row.smtp_host, smtp_port=row.smtp_port, smtp_security=_security(row.smtp_port),
                imap_host=row.imap_host, imap_port=row.imap_port, imap_security=_security(row.imap_port),
                imap_enabled=False, is_active=False, daily_limit=min(START_DAILY_LIMIT, cap or START_DAILY_LIMIT),
                source_system=SOURCE, external_id=f"email_account:{row.old_id}",
            )
            created += 1
    for row in rows:
        row.secret = ""
    return created


def report(rows: list[Row]) -> list[str]:
    lines = []
    for row in rows:
        owner = f"{row.employee.display_name}（{row.employee.employee_code}）" if row.employee else "—"
        result = row.status or ("可以导入" + (f"，{row.login}" if row.login else ""))
        lines.append(f"{row.email} | 旧系统归 {row.old_owner or '—'} → {owner} | {result}")
    ready = sum(1 for row in rows if row.ok)
    lines.append(f"共 {len(rows)} 个邮箱，可以导入 {ready} 个")
    return lines
