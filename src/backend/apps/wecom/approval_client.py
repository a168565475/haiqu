"""读取企业微信审批单，只读。存下来的事在 approval_services.py。

https://developer.work.weixin.qq.com/document/path/91816
https://developer.work.weixin.qq.com/document/path/91983
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request

from django.views.decorators.debug import sensitive_variables

from .client import WeComClient, WeComError, _check_result, _valid_text
from .journal_client import SHANGHAI, field_value, journal_text, label

PROCESSING, PASSED, REVOKED, PAID = 1, 2, 6, 10
SLIP_STATUSES = {PROCESSING: "审批中", PASSED: "已通过", 3: "已驳回", 4: "已撤销", REVOKED: "通过后撤销", 7: "已删除", PAID: "已支付"}
PAGE_SIZE = 100
TYPES = ("报销", "付款", "零星采购", "采购", "借款")
ELSEWHERE = "请在企业微信中查看此项"
NODE_KINDS = {1: "审批", 3: "办理"}
COPY_NODE = 2
STATUSES = {1: "审批中", 2: "已同意", 3: "已驳回", 4: "已转审", 11: "已退回", 12: "已加签",
            13: "已同意并加签", 14: "已办理", 15: "已转交"}
BANK_HEADS = ["账户类型", "账户名称", "卡号", "开户银行", "开户地区", "开户支行", "备注"]


def invalid_source():
    return WeComError("APPROVAL_INVALID", "企业微信返回的审批数据不完整，请重新读取。")


def moment(stamp):
    return datetime.fromtimestamp(int(stamp), SHANGHAI)


def day_text(value):
    return f"{value.year}/{value.month}/{value.day}"


def amount_of(field):
    """金额控件的数。没填或不是数字时返回 None。"""
    if field.get("control") != "Money":
        return None
    try:
        amount = Decimal(str((field.get("value") or {}).get("new_money")))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def money_text(amount):
    from apps.finance.payable_workbooks import rmb_upper
    if amount <= 0:
        return f"{amount:.2f}元"
    return f"{amount:.2f}元（{rmb_upper(amount).replace('元', '圆').removesuffix('整')}）"


def attachment_text(count):
    return f"{count}个附件" if count else ""


def _text(field):
    control, value = field.get("control"), field.get("value") or {}
    if control == "Money":
        amount = amount_of(field)
        return money_text(amount) if amount is not None else str(value.get("new_money") or "")
    if control == "Date":
        date = value.get("date") or value
        if not date.get("s_timestamp"):
            return ""
        at = moment(date["s_timestamp"])
        return day_text(at) if date.get("type") == "day" else f"{day_text(at)} {at:%H:%M}"
    if control == "File":
        return attachment_text(len(value.get("files") or []))
    if control == "Contact":
        people = [*(value.get("members") or []), *(value.get("departments") or [])]
        return "、".join(row["name"] for row in people if row.get("name"))
    if control == "RelatedApproval":
        return "、".join(row["sp_no"] for row in value.get("related_approval") or [])
    return str(field_value(control, value))


def field_text(field):
    """某一栏的结构和文档不一样时只影响这一栏，不拖累整张单。"""
    try:
        return _text(field)
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, OSError, WeComError):
        return ELSEWHERE


def visible(contents):
    if not isinstance(contents, list) or not all(isinstance(row, dict) for row in contents):
        raise invalid_source()
    return [row for row in contents if row.get("control") != "Tips" and row.get("hidden") != 1]


def title_of(field):
    return label(field.get("title") or []) or "未命名"


def table_blocks(field):
    children = [visible(row.get("list") or []) for row in (field.get("value") or {}).get("children") or []]
    if not children:
        return [{"kind": "field", "title": title_of(field), "text": "", "control": "Table"}]
    heads = {}
    for row in children:
        for cell in row:
            heads.setdefault(cell.get("id") or title_of(cell), title_of(cell))
    cells = [{cell.get("id") or title_of(cell): cell for cell in row} for row in children]
    table = {"kind": "table", "title": title_of(field), "heads": list(heads.values()),
             "rows": [[field_text(row[key]) if key in row else "" for key in heads] for row in cells]}
    blocks = [table]
    value = field.get("value") or {}
    counted = value.get("stat_field") or value.get("sum_field")
    for key, name in heads.items():
        amounts = [amount for row in cells if key in row and (amount := amount_of(row[key])) is not None]
        if not amounts:
            continue
        if counted:
            total = sum(amounts, Decimal(0))
            blocks.append({"kind": "field", "title": f"总{name}", "text": money_text(total),
                           "control": "Total", "amount": total})
        elif len(cells) == 1:
            # 模板没设合计的，不知道填的是单价还是总价，几行的不替他加
            table.setdefault("amount", amounts[0])
    return blocks


def attached(contents):
    """表单里的附件，按填写的顺序。"""
    found = []
    for field in visible(contents):
        value = field.get("value") or {}
        found += [row["file_id"] for row in value.get("files") or [] if row.get("file_id")]
        for row in value.get("children") or []:
            found += attached(row.get("list") or [])
    return found


def bank_block(field):
    account = (field.get("value") or {}).get("bank_account")
    if not account or not isinstance(account, dict):  # 选填，没填时整项都不给
        return {"kind": "field", "title": title_of(field), "text": ELSEWHERE if account else "", "control": "BankAccount"}
    bank = account.get("bank") or {}
    number = "".join(str(account.get("account_number") or "").split())
    row = [{1: "对公账户", 2: "个人账户"}.get(account.get("account_type"), ""), account.get("account_name"),
           " ".join(number[at:at + 4] for at in range(0, len(number), 4)), bank.get("bank_alias"),
           "/".join(part for part in (bank.get("province"), bank.get("city")) if part),
           bank.get("bank_branch_name"), account.get("remark")]
    return {"kind": "table", "title": title_of(field), "heads": BANK_HEADS, "rows": [[str(cell or "") for cell in row]]}


def form_blocks(contents):
    blocks = []
    for field in visible(contents):
        if field.get("control") == "Table":
            blocks += table_blocks(field)
        elif field.get("control") == "BankAccount":
            blocks.append(bank_block(field))
        else:
            blocks.append({"kind": "field", "title": title_of(field), "text": field_text(field),
                           "control": field.get("control"), "amount": amount_of(field)})
    return blocks


def remark_files(info):
    """审批意见和备注里的附件，比如出纳贴的付款截图。"""
    nodes = (info.get("process_list") or {}).get("node_list") or []
    opinions = [row.get("media_ids") for node in nodes for row in node.get("sub_node_list") or []] or [
        row.get("media_id") for node in info.get("sp_record") or [] for row in node.get("details") or []]
    return [media for ids in [*opinions, *(row.get("media_id") for row in info.get("comments") or [])] for media in ids or []]


def _step(user_id, status, stamp, speech, files):
    return {"user_id": user_id or "", "status": STATUSES.get(status, ""), "at": int(stamp or 0),
            "speech": journal_text(speech or ""), "attachments": len(files or [])}


def process(info):
    """审批和办理的每一步，加上抄送的人。旧单子没有 process_list，用 sp_record。"""
    steps, copied = [], []
    for node in (info.get("process_list") or {}).get("node_list") or []:
        people = node.get("sub_node_list") or []
        if node.get("node_type") == COPY_NODE:
            copied += [{"user_id": row.get("userid") or "", "at": int(row.get("sptime") or 0)} for row in people]
            continue
        steps.append({"kind": NODE_KINDS.get(node.get("node_type"), "审批"), "status": STATUSES.get(node.get("sp_status"), ""),
                      "people": [_step(row.get("userid"), row.get("sp_yj"), row.get("sptime"), row.get("speech"),
                                       row.get("media_ids")) for row in people]})
    if not steps:
        steps = [{"kind": "审批", "status": STATUSES.get(node.get("sp_status"), ""),
                  "people": [_step((row.get("approver") or {}).get("userid"), row.get("sp_status"), row.get("sptime"),
                                   row.get("speech"), row.get("media_id")) for row in node.get("details") or []]}
                 for node in info.get("sp_record") or []]
    for step in steps:
        # 几个人里一个人批了就算的，没动手的不印
        step["people"] = [row for row in step["people"] if row["at"]] or step["people"]
    copied = copied or [{"user_id": row.get("userid") or "", "at": 0} for row in info.get("notifyer") or []]
    return steps, copied


class ApprovalClient(WeComClient):
    WORKERS = 8
    MAX_FILE_BYTES = 30 * 1024 * 1024

    @sensitive_variables()
    def read(self, endpoint, payload):
        result = self._post_read("oa/" + endpoint, payload)
        if result["errcode"] == 301055:
            raise WeComError("APPROVAL_PERMISSION",
                             "企业微信没有允许 ERP 读取审批，请管理员检查「审批 → API → 可调用接口的应用」。")
        if result["errcode"] in (45009, 45033):
            raise WeComError("APPROVAL_BUSY", "企业微信限制了读取次数，请过一分钟再试。")
        _check_result(result)
        return result

    @sensitive_variables()
    def numbers(self, start, end, cursor, status=None):
        """这段时间提交的审批单号，可以只要某个状态的。只有单号，不分类型。"""
        filters = {"filters": [{"key": "sp_status", "value": str(status)}]} if status else {}
        page = self.read("getapprovalinfo", {
            "starttime": str(start), "endtime": str(end), "new_cursor": cursor, "size": PAGE_SIZE, **filters})
        found, following = page.get("sp_no_list") or [], page.get("new_next_cursor") or ""
        if (not isinstance(found, list) or len(found) > PAGE_SIZE or not all(_valid_text(row, 64) for row in found)
                or not isinstance(following, str) or (following and following == cursor)):
            raise invalid_source()
        return list(dict.fromkeys(found)), following

    def every_number(self, start, end, status=None):
        found, cursor = {}, ""
        while True:
            page, cursor = self.numbers(start, end, cursor, status)
            found.update(dict.fromkeys(page))
            if not cursor:
                return list(found)

    @sensitive_variables()
    def detail(self, number):
        """不在 TYPES 里的只返回单号，内容不往外传。"""
        info = self.read("getapprovaldetail", {"sp_no": number}).get("info")
        if (not isinstance(info, dict) or str(info.get("sp_no")) != number or not isinstance(info.get("sp_name"), str)
                or type(info.get("sp_status")) is not int):
            raise invalid_source()
        if info["sp_name"].strip() not in TYPES:
            return {"number": number, "type": ""}
        try:
            applicant = info.get("applyer") or (info.get("batch_applyer") or [{}])[0]
            steps, copied = process(info)
            contents = (info.get("apply_data") or {}).get("contents")
            files = [*attached(contents), *remark_files(info)]
            return {
                "number": number, "type": info["sp_name"].strip(), "status": info["sp_status"],
                "submitted_at": int(info["apply_time"]), "user_id": applicant.get("userid") or "",
                "department_id": int(applicant.get("partyid") or 0),
                "blocks": form_blocks(contents), "files": list(dict.fromkeys(files)),
                "steps": steps, "copied": copied,
                "comments": [{"user_id": (row.get("commentUserInfo") or {}).get("userid") or "",
                              "at": int(row.get("commenttime") or 0), "text": journal_text(row.get("commentcontent") or ""),
                              "attachments": len(row.get("media_id") or [])} for row in info.get("comments") or []],
            }
        except (KeyError, IndexError, TypeError, AttributeError, ValueError, OverflowError):
            raise invalid_source() from None

    @sensitive_variables()
    def details(self, numbers):
        if not numbers:
            return []
        self._access_token()  # 先取好凭据，免得几条线同时去取
        with ThreadPoolExecutor(max_workers=self.WORKERS) as pool:
            return list(pool.map(self.detail, numbers))

    @sensitive_variables()
    def media(self, media_id):
        """下载一个附件，返回（文件名，内容）。https://developer.work.weixin.qq.com/document/path/90390"""
        token = self._access_token()
        for attempt in range(2):
            request = Request(self.API_BASE_URL + "media/get?" + urlencode({"access_token": token, "media_id": media_id}))
            try:
                with self.opener.open(request, timeout=20) as response:
                    name, content = response.headers.get_filename() or "", response.read(self.MAX_FILE_BYTES + 1)
                    refused = not name and content.startswith(b"{")
            except (URLError, OSError, HTTPException):
                raise WeComError("APPROVAL_FILE_FAILED", "附件没有下载下来，请重试，或者先不带附件打印。") from None
            if not refused:
                break
            try:
                code = json.loads(content).get("errcode")
            except (ValueError, AttributeError):
                code = None
            if attempt == 0 and code in (40014, 42001):
                token = self._access_token(rejected_token=token)
                continue
            if code in (45009, 45033):
                raise WeComError("APPROVAL_BUSY", "企业微信限制了读取次数，请过一分钟再试。")
            raise WeComError("APPROVAL_FILE_GONE", "企业微信里已经没有这个附件。")
        if len(content) > self.MAX_FILE_BYTES:
            return name, b""
        try:
            name = name.encode("latin-1").decode("utf-8")  # 中文名按字节放在响应头里
        except UnicodeError:
            pass
        return name, content
