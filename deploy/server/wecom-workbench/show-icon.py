"""把企业微信工作台里的岗位数字卡片换回普通应用图标。

不带参数只查看现在是什么样子；带 --apply 才改。
要先停掉每半小时一次的同步，否则下一次同步会把卡片又装回来，步骤见同目录 README.md。
"""
import json
import sys
from urllib.parse import urlencode
from urllib.request import Request

import django

django.setup()
from apps.wecom.client import WeComClient, _check_result
from apps.wecom.models import WeComConfig


def post(client, endpoint, **payload):
    url = client.API_BASE_URL + "agent/" + endpoint + "?" + urlencode({"access_token": client._access_token()})
    request = Request(url, data=json.dumps({"agentid": client.agent_id, **payload}).encode(),
                      headers={"Content-Type": "application/json"})
    with client.opener.open(request, timeout=client.TIMEOUT_SECONDS) as response:
        result = json.load(response)
    _check_result(result)
    return result


def main(apply):
    client = WeComClient(WeComConfig.objects.get(enabled=True))
    print("现在：" + post(client, "get_workbench_template").get("type", "normal"), flush=True)
    if not apply:
        return
    # normal 就是企业微信自带的图标样式；同时清掉各人身上的数字
    post(client, "set_workbench_template", type="normal", replace_user_data=True)
    after = post(client, "get_workbench_template").get("type", "normal")
    if after != "normal":
        raise SystemExit(f"没有改成功，读回来是 {after}")
    print("已改成普通图标")


main("--apply" in sys.argv)
