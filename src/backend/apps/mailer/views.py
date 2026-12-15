"""收件人点的退订页面。对外公开（收件人没有 ERP 账号），只凭不可猜测的令牌操作。"""
import json
from html import escape

from django.http import HttpResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .changyou import CALLBACK_KINDS, store_callbacks
from .models import ChangyouSettings
from .queue import record_open, unsubscribe

# 1×1 透明 GIF
PIXEL = bytes.fromhex("47494638396101000100800000ffffff00000021f90401000000002c00000000010001000002024401003b")

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:480px;margin:80px auto;padding:0 20px;color:#222}}
button{{font-size:16px;padding:10px 20px;cursor:pointer}}</style></head>
<body><h1>{title}</h1>{body}</body></html>"""


def _page(title: str, body: str, status: int = 200) -> HttpResponse:
    response = HttpResponse(PAGE.format(title=escape(title), body=body), status=status)
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    return response


# 邮件客户端的「一键退订」（RFC 8058）直接 POST，不带 CSRF 令牌，所以这里豁免 CSRF；令牌本身就是凭证。
@csrf_exempt
@require_http_methods(["GET", "POST"])
def unsubscribe_view(request, token):
    if request.method == "GET":
        # GET 只显示确认按钮，不直接退订：防止邮件安全扫描器预读链接时误退订。
        return _page("Unsubscribe", '<p>Click the button below and we will not email you again.</p>'
                     '<form method="post"><button type="submit">Unsubscribe</button></form>')
    if unsubscribe(token) is None:
        return _page("Link not valid", "<p>This unsubscribe link is not valid.</p>", status=404)
    return _page("You are unsubscribed", "<p>You will not receive further emails from us. Sorry for the bother.</p>")


@require_http_methods(["GET"])
def open_pixel_view(request, token):
    """打开追踪小图：对外公开、不返回任何信息，令牌无效也同样返回小图。"""
    record_open(token)
    response = HttpResponse(PIXEL, content_type="image/gif")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response["X-Robots-Tag"] = "noindex"
    return response


# 畅邮回调：对外公开，畅邮不签名，只凭地址里的随机串。畅邮后台保存地址前会先 GET 一次，要返回 200。
@csrf_exempt
@require_http_methods(["GET", "POST"])
def changyou_callback_view(request, token, kind):
    expected = ChangyouSettings.load().callback_token
    if kind not in CALLBACK_KINDS or not expected or not constant_time_compare(token, expected):
        return HttpResponse(status=404)
    if request.method == "POST":
        try:
            data = json.loads(request.body or b"[]")
        except ValueError:
            return HttpResponse("bad json", status=400, content_type="text/plain")
        store_callbacks(kind, data)
    return HttpResponse("ok", content_type="text/plain")
