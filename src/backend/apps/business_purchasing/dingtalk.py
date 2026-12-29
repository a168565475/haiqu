"""钉钉群自定义机器人：只能往群里发，收不到群里的回复。这里只管把一条消息送出去。"""
import base64
import hashlib
import hmac
import json
import re
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.views.decorators.debug import sensitive_variables

WEBHOOK = re.compile(r"https://oapi\.dingtalk\.com/robot/send\?access_token=[0-9A-Za-z]{20,200}")
SECRET = re.compile(r"SEC[0-9A-Za-z]{10,200}")
TIMEOUT = 5
BUSY = {-1: "钉钉忙，稍后再试", 130101: "发得太快，钉钉让等一会", 130102: "发得太快，钉钉让等一会"}
REFUSED = {300001: "机器人地址不对或已经被删了", 300005: "机器人地址不对或已经被删了", 310000: "加签密钥不对，或安全设置没选“加签”",
           400101: "机器人地址不对或已经被删了", 400102: "机器人在群里被停用了", 400013: "群已经解散", 400106: "机器人不存在"}


class RobotError(Exception):
    """retry：肯定没发出去，过会儿可以自动再发；不确定发没发出去的不自动再发，免得群里看到两遍。"""

    def __init__(self, message, *, retry=False):
        self.message, self.retry = message, retry
        super().__init__(message)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 地址里带着凭证，不跟着跳走


_opener = build_opener(_NoRedirect)


def _post(url, payload):
    """唯一碰外网的地方，测试里换掉。"""
    request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode(), headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    with _opener.open(request, timeout=TIMEOUT) as response:
        return json.loads(response.read(65536))


@sensitive_variables()
def sign(secret, timestamp):
    digest = hmac.new(secret.encode(), f"{timestamp}\n{secret}".encode(), hashlib.sha256).digest()
    return quote_plus(base64.b64encode(digest))


@sensitive_variables()
def send(webhook, secret, *, title, text, link="", link_text=""):
    if not WEBHOOK.fullmatch(webhook) or not SECRET.fullmatch(secret):
        raise RobotError("机器人地址或密钥不对，请重新填")
    timestamp = round(time.time() * 1000)
    payload = {"msgtype": "actionCard", "actionCard": {"title": title, "text": text, "singleTitle": link_text, "singleURL": link}} if link else {
        "msgtype": "markdown", "markdown": {"title": title, "text": text}}
    try:
        result = _post(f"{webhook}&timestamp={timestamp}&sign={sign(secret, timestamp)}", payload)
    except HTTPError as error:
        raise RobotError(f"钉钉没有接收（{error.code}）") from None
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise RobotError("钉钉没有回应，不确定发没发出去，请到群里看一眼") from None
        raise RobotError("连不上钉钉", retry=True) from None
    except (OSError, HTTPException, ValueError):
        raise RobotError("钉钉没有回应，不确定发没发出去，请到群里看一眼") from None
    code = result.get("errcode") if isinstance(result, dict) else None
    if code == 0:
        return
    # 对方返回的原文可能带着凭证，只用自己的说法
    raise RobotError(BUSY.get(code) or REFUSED.get(code) or f"钉钉没有接收（{code}）", retry=code in BUSY)
