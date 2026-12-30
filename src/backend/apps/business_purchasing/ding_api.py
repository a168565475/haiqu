"""钉钉企业内部应用：按手机号找人、读审批单、发起、查结果、撤销。这里只管跟钉钉说话，不碰数据库。

接口说明：https://open.dingtalk.com/document/development/create-an-approval-instance
"""
import json
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request

from django.views.decorators.debug import sensitive_variables

from .dingtalk import TIMEOUT, _opener

NEW, OLD = "https://api.dingtalk.com/v1.0", "https://oapi.dingtalk.com/topapi/v2"
UNSURE = "钉钉没有回应，不确定发没发到"
SAID = {
    "invalidClientIdOrSecret": "应用的 Client ID 或 Client Secret 不对",
    "formNotExist": "没有这张审批单，核对一下模板编号", "aflowProcessCodeIsError": "没有这张审批单，核对一下模板编号",
    "processCodeError": "没有这张审批单，核对一下模板编号", "processGetFailed": "审批单停用了，或者流程有问题",
    "targetSelectApproverMissing": "审批流程里有一步要申请人自己选审批人，ERP 发不了，请管理员改成固定的人",
    "needAuth": "这个人没有发起这张审批单的权限", "processInstanceInvalidParameter": "申请人或他的部门在钉钉里对不上",
    "userNotExist": "钉钉里没有这个人",
}
PEOPLE = {40104: "钉钉里没有这个手机号", 60121: "钉钉里没有这个手机号", 33012: "钉钉里没有这个人", 60011: "应用没有开通讯录的权限",
          50004: "这个部门不在应用的可见范围里"}
_tokens = {}


class DingError(Exception):
    """retry：肯定没办成，过会儿可以再来；unsure：不知道办没办成，再来之前要先查。"""

    def __init__(self, message, *, retry=False, unsure=False, code=""):
        self.message, self.retry, self.unsure, self.code = message, retry, unsure, code
        super().__init__(message)


def _http(method, url, payload=None, headers=None):
    """唯一碰外网的地方，测试里换掉。返回（状态码，内容）。"""
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/json; charset=utf-8", **(headers or {})}, method=method)
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read(2_000_000))
    except HTTPError as error:
        try:
            return error.code, json.loads(error.read(65536))
        except ValueError:
            return error.code, {}


@sensitive_variables()
def _ask(method, url, payload=None, headers=None):
    try:
        status, data = _http(method, url, payload, headers)
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise DingError(UNSURE, unsure=True) from None
        raise DingError("连不上钉钉", retry=True) from None
    except (OSError, HTTPException, ValueError):
        raise DingError(UNSURE, unsure=True) from None
    if not isinstance(data, dict):
        data = {}
    if 200 <= status < 300:
        return data
    code, said = str(data.get("code") or ""), str(data.get("message") or "")
    if status == 429 or "Throttling" in code or "QpsLimit" in code:
        raise DingError("钉钉忙，稍后再试", retry=True, code=code)
    if "InvalidAuthentication" in code:  # 凭证提前失效，下一次重新要
        _tokens.clear()
        raise DingError("钉钉凭证过期，稍后再试", retry=True, code=code)
    if status >= 500:
        raise DingError(UNSURE, unsure=True, code=code)
    if status == 403 or "AccessDenied" in code or "Forbidden" in code:
        raise DingError(f"应用的权限没开全：{said[:150]}" if said else "应用的权限没开全", code=code)
    raise DingError(SAID.get(code) or f"钉钉不接受：{(said or code or status)}"[:200], code=code)


class DingApp:
    @sensitive_variables()
    def __init__(self, client_id, secret):
        self.client_id, self.secret = client_id, secret

    @sensitive_variables()
    def token(self):
        """凭证两小时有效，记在进程里，不落库。密钥换了就重新要。"""
        key = (self.client_id, hash(self.secret))
        token, until = _tokens.get(key, ("", 0))
        if time.time() >= until:
            try:
                data = _ask("POST", f"{NEW}/oauth2/accessToken", {"appKey": self.client_id, "appSecret": self.secret})
            except DingError as error:  # 只是要凭证，要不到就再要，没有“发没发出去”的问题
                raise DingError("连不上钉钉" if error.unsure else error.message, retry=error.retry or error.unsure, code=error.code) from None
            token = data.get("accessToken") or ""
            if not token:
                raise DingError("钉钉没有给凭证，稍后再试", retry=True)
            _tokens[key] = (token, time.time() + int(data.get("expireIn") or 7200) - 300)
        return token

    @sensitive_variables()
    def _new(self, method, path, payload=None):
        return _ask(method, f"{NEW}{path}", payload, {"x-acs-dingtalk-access-token": self.token()})

    @sensitive_variables()
    def _old(self, path, payload):
        data = _ask("POST", f"{OLD}/{path}?access_token={quote(self.token())}", payload)
        code = data.get("errcode")
        if code == 0:
            return data.get("result") or {}
        if code in (40014, 42001):
            _tokens.clear()
            raise DingError("钉钉凭证过期，稍后再试", retry=True, code=str(code))
        # 老接口的凭证在地址里，对方的原话不往外带
        raise DingError(PEOPLE.get(code) or ("钉钉忙，稍后再试" if code == -1 else f"钉钉不接受（{code}）"), retry=code == -1, code=str(code))

    def find_person(self, mobile):
        """（钉钉里的编号，部门编号）；根部门按接口要求写 -1。"""
        user = self._old("user/getbymobile", {"mobile": mobile}).get("userid") or ""
        if not user:
            raise DingError("钉钉里没有这个手机号")
        departments = self._old("user/get", {"userid": user}).get("dept_id_list") or []
        first = departments[0] if departments else 1
        return user, "-1" if first == 1 else str(first)

    def everyone(self):
        """应用看得到的所有人：[(编号, 部门编号, 姓名)]。接口一次只给一个部门的，一层层往下读。"""
        found, waiting, seen = {}, [1], set()
        while waiting:
            department = waiting.pop(0)
            if department in seen or len(seen) >= 300:
                continue
            seen.add(department)
            waiting += self._old("department/listsubid", {"dept_id": department}).get("dept_id_list") or []
            cursor = 0
            while cursor is not None:
                page = self._members(department, cursor)
                for row in page.get("list") or []:
                    found.setdefault(str(row["userid"]), ("-1" if department == 1 else str(department), str(row.get("name") or "")))
                cursor = page.get("next_cursor") if page.get("has_more") else None
        return [(user, department, name) for user, (department, name) in found.items()]

    def _members(self, department, cursor):
        try:
            return self._old("user/list", {"dept_id": department, "cursor": cursor, "size": 100})
        except DingError as error:
            if error.code == "50004":  # 不给应用看的部门跳过，别的照读
                return {}
            raise

    def read_form(self, process_code):
        result = self._new("GET", f"/workflow/forms/schemas/processCodes?{urlencode({'processCode': process_code})}").get("result") or {}
        content = result.get("schemaContent") or {}
        return str(content.get("title") or result.get("name") or ""), content.get("items") or []

    def start(self, process_code, user, department, values):
        data = self._new("POST", "/workflow/processInstances", {
            "processCode": process_code, "originatorUserId": user, "deptId": int(department), "formComponentValues": values})
        if not data.get("instanceId"):
            raise DingError(UNSURE, unsure=True)
        return data["instanceId"]

    def instance(self, instance_id):
        return self._new("GET", f"/workflow/processInstances?{urlencode({'processInstanceId': instance_id})}").get("result") or {}

    def recent(self, process_code, user, since):
        """这个人从 since 起发的这种审批单，最多看二十张。"""
        data = self._new("POST", "/workflow/processes/instanceIds/query", {
            "processCode": process_code, "startTime": round(since.timestamp() * 1000), "nextToken": 0, "maxResults": 20, "userIds": [user]})
        return (data.get("result") or {}).get("list") or []

    def terminate(self, instance_id, remark):
        try:
            data = self._new("POST", "/workflow/processInstances/terminate", {"processInstanceId": instance_id, "isSystem": True, "remark": remark})
        except DingError as error:
            if error.code == "aflowProcessInstStatusException":
                raise DingError("钉钉里现在撤不了：刚发起 15 秒内不能撤，或者已经批完了", code=error.code) from None
            raise
        if not data.get("result"):
            raise DingError("钉钉里没有撤成，看看审批单的高级设置有没有允许撤销")
