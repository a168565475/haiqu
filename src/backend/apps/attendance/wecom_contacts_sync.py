"""企业微信通讯录写接口客户端（仅用于 ERP 办理离职/复职时同步禁用或启用企微成员）。"""
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache
from django.views.decorators.debug import sensitive_variables

from apps.wecom.credentials import CredentialError, decrypt_secret
from .models import AttendanceWorkbenchConfig

WECOM_API_BASE = "https://qyapi.weixin.qq.com"
TOKEN_EXPIRED_CODES = {40014, 42001}


def _http_json(url, payload=None, timeout=10):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@sensitive_variables()
def _get_contacts_token(corp_id, contacts_secret, *, force_refresh=False):
    digest = hashlib.sha256(f"{corp_id}:{contacts_secret}".encode("utf-8")).hexdigest()[:16]
    cache_key = f"wecom:contacts_token:{corp_id}:{digest}"
    if not force_refresh:
        cached = cache.get(cache_key)
        if cached:
            return cached
    qs = urllib.parse.urlencode({"corpid": corp_id, "corpsecret": contacts_secret})
    result = _http_json(f"{WECOM_API_BASE}/cgi-bin/gettoken?{qs}")
    if result.get("errcode") != 0 or not result.get("access_token"):
        code = result.get("errcode")
        if code == 60020:
            raise ValueError("服务器公网 IP 未加入企业微信「通讯录同步」可信 IP 白名单。")
        if code in (40001, 40013):
            raise ValueError("通讯录同步 Secret 或 CorpID 无效，请核对后重新保存。")
        raise ValueError(f"获取企业微信通讯录 Token 失败（错误码 {code}）。")
    token = result["access_token"]
    ttl = max(60, int(result.get("expires_in") or 7200) - 300)
    cache.set(cache_key, token, ttl)
    return token


@sensitive_variables()
def set_wecom_member_enabled(corp_id, user_id, *, enable: bool):
    """调用企业微信 user/update 禁用(enable=0)或启用(enable=1)成员；未配置 Secret 时安全跳过。"""
    wb_cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    if wb_cfg is None or not wb_cfg.contacts_secret_ciphertext:
        return {
            "synced": False,
            "skipped": True,
            "message": "尚未配置企微「通讯录同步 Secret」，已完成 ERP 本地操作；填好 Secret 后将自动同步企业微信。",
        }
    try:
        secret = decrypt_secret(wb_cfg.contacts_secret_ciphertext)
    except CredentialError:
        return {
            "synced": False,
            "skipped": False,
            "message": "通讯录同步 Secret 解密失败，请重新保存凭据。",
        }

    action_label = "启用" if enable else "禁用"
    for attempt in range(2):
        try:
            token = _get_contacts_token(corp_id, secret, force_refresh=(attempt == 1))
            url = f"{WECOM_API_BASE}/cgi-bin/user/update?{urllib.parse.urlencode({'access_token': token})}"
            res = _http_json(url, {"userid": user_id, "enable": 1 if enable else 0})
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            return {
                "synced": False,
                "skipped": False,
                "message": f"企业微信同步{action_label}失败：{exc}",
            }

        errcode = res.get("errcode")
        if errcode == 0:
            return {
                "synced": True,
                "skipped": False,
                "message": f"已同步在企业微信中{action_label}该成员账号。",
            }
        if errcode in TOKEN_EXPIRED_CODES and attempt == 0:
            continue
        if errcode == 60111:
            return {
                "synced": True,
                "skipped": False,
                "message": "企业微信中已不存在该成员（可能已在企微删除）。",
            }
        if errcode == 60020:
            return {
                "synced": False,
                "skipped": False,
                "message": "服务器 IP 未加入企业微信「通讯录同步」可信 IP 白名单。",
            }
        if errcode in (48002, 60011):
            return {
                "synced": False,
                "skipped": False,
                "message": "通讯录同步权限不足，请确认企业微信已开启「API 同步编辑通讯录」权限。",
            }
        return {
            "synced": False,
            "skipped": False,
            "message": f"企业微信返回错误（错误码 {errcode}），未能同步{action_label}。",
        }

    return {"synced": False, "skipped": False, "message": f"企业微信同步{action_label}失败，请稍后重试。"}
