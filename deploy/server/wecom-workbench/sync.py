"""同步企业微信原生工作台。通过现有 ERP 视图按成员身份读取数字。"""
import json
import os
import sys
from collections import defaultdict
from urllib.parse import urlencode
from urllib.request import Request

import django
django.setup()
from django.test import RequestFactory
from django.urls import resolve
from apps.core.views import user_payload
from apps.wecom.client import WeComClient, _check_result
from apps.wecom.login_selectors import ACTIVE_BINDING, bindings_with_login_permission
from apps.wecom.models import WeComConfig

METRICS = {
    "warehouse": [['purchase', '采购待收货'], ['issue', '生产待发料'], ['inbound', '交仓待入库']],
    "purchase": [['shortage', '待采购物料'], ['due_today', '今天应到'], ['overdue', '逾期未到齐']],
    "merchandising": [['need', '包材待下单'], ['late', '包材逾期未齐'], ['owing', '丝印厂待交']],
    "sewing": [['send', '待发料'], ['today', '今天应回'], ['overdue', '逾期未回齐']],
    "director": [['late', '排产已超期'], ['today', '今天到期'], ['planned', '待确认开工']],
    "production": [['overdue', '逾期任务'], ['due_soon', '近期到期'], ['unscheduled', '待排产']],
    "quality": [['pending', '收货待检'], ['unread', '未读消息']],
    "finance": [['WAITING_PRICE', '待补价格'], ['WAITING_FINANCE_CONFIRM', '待财务确认'], ['WAITING_PAYMENT', '待付款']],
    "receivables": [['UNSETTLED', '未核销对账单'], ['PARTIAL', '部分核销对账单'], ['unread', '未读消息']],
    "sales": [['PENDING', '待处理任务'], ['IN_PROGRESS', '进行中任务'], ['unread', '未读消息']],
    "worker": [['assignments', '今日派工'], ['unread', '未读消息']],
    "technical": [['bom', '待确认 BOM'], ['unread', '未读消息']],
    "metalSample": [['METALWORK_PENDING', '待上传金工参数'], ['unread', '未读消息']],
    "fabricSample": [['CUTTING_PENDING', '待上传裁剪参数'], ['unread', '未读消息']],
    "coating": [['OVERDUE', '回货已逾期'], ['DUE_TODAY', '今天应回'], ['NEAR_DUE', '近期应回']],
    "administration": [['PENDING', '待处理任务'], ['unread', '未读消息']],
    "support": [['PENDING', '待处理任务'], ['unread', '未读消息']],
    "personal": [['unread', '未读消息']],
}
PROFILES = [
    ['warehouse', 'DEPT_WAREHOUSE', ['WAREHOUSE_KEEPER']],
    ['director', 'DEPT_PRODUCTION', ['METAL_DIRECTOR', 'SEWING_DIRECTOR', 'ASSEMBLY_DIRECTOR']],
    ['sewing', 'DEPT_OUTSOURCING', ['OUTSOURCING']],
    ['merchandising', 'DEPT_ADMIN', ['MERCHANDISER']],
    ['purchase', 'DEPT_PURCHASE', ['PURCHASING']],
    ['finance', 'DEPT_FINANCE', ['FINANCE', 'CASHIER']],
    ['quality', 'DEPT_QUALITY', ['QUALITY']],
    ['metalSample', 'DEPT_PRODUCTION', ['METAL_SAMPLING']],
    ['fabricSample', 'DEPT_PRODUCTION', ['FABRIC_SAMPLING']],
    ['coating', 'DEPT_PRODUCTION', ['COATING_MATERIALS']],
    ['production', 'DEPT_PRODUCTION', ['FACTORY_MANAGER']],
    ['production', 'DEPT_GENERAL', ['GENERAL_MANAGER']],
    ['production', 'DEPT_PMC', ['PMC']],
    ['sales', 'DEPT_BUSINESS', ['SALESPERSON', 'ACCOUNT_MANAGER']],
    ['technical', 'DEPT_TECHNICAL', ['TECHNICAL']],
    ['administration', 'DEPT_ADMIN', ['ADMINISTRATION']],
]
DEFAULTS = {'DEPT_WAREHOUSE': 'warehouse', 'DEPT_PURCHASE': 'purchase', 'DEPT_FINANCE': 'finance', 'DEPT_QUALITY': 'quality', 'DEPT_GENERAL': 'production', 'DEPT_PMC': 'production', 'DEPT_OUTSOURCING': 'sewing', 'DEPT_BUSINESS': 'sales', 'DEPT_ADMIN': 'administration', 'DEPT_TECHNICAL': 'technical', 'DEPT_SUPPORT': 'support', 'DEPT_PRODUCTION': 'worker'}


def role_for(identity):
    employee = identity["employee"]
    department = employee["primary_department_code"]
    roles = (identity.get("effective_access") or {}).get("roles", [])
    codes = {role["code"] for role in roles}
    names = {role["name"] for role in roles}
    matches = [(kind, dept) for kind, dept, keys in PROFILES if codes.intersection(keys)]
    if matches:
        kind = next((kind for kind, dept in matches if dept == department), matches[0][0])
    elif names.intersection({"金工车间", "缝纫车间", "装配车间"}):
        kind = "worker"
    elif "中台" in names:
        kind = "sales"
    elif "管理员" in names:
        kind = "support"
    else:
        kind = "worker" if employee["in_workshop"] else DEFAULTS.get(department, "personal")
    if kind == "finance" and not identity["is_superuser"] and "finance.view_purchasepayable" not in identity["permissions"]:
        kind = "receivables"
    workshops = {"METAL_DIRECTOR": "METAL", "SEWING_DIRECTOR": "SEWING", "ASSEMBLY_DIRECTOR": "ASSEMBLY"}
    return kind, next((value for key, value in workshops.items() if key in codes), None)


def read(user, endpoint, **params):
    path = "/api/v1/" + endpoint + "/"
    request = RequestFactory().get(path, params, HTTP_HOST="erp.cnhitree.com", secure=True)
    request.user = user
    request.employee = user.employee_profile
    request.session = {}
    view = resolve(path)
    response = view.func(request, **view.kwargs)
    if response.status_code in (401, 403):
        return None
    if response.status_code != 200:
        raise ValueError(f"{endpoint} HTTP {response.status_code}")
    return response.data


OVERVIEWS = {"warehouse": "warehouse-workbench", "purchase": "purchase-tracking/workbench",
             "director": "workshop-director-workbench", "sewing": "sewing-outsourcing-workbench",
             "merchandising": "merchandiser-workbench", "production": "production-dashboard"}


def one_count(user, kind, key):
    if key == "unread":
        data = read(user, "notifications/inbox/unread-count")
        return data["unread_count"] if data else None
    if kind == "worker":
        data = read(user, "workshop-reporting/my-punch-assignments")
        return len(data["data"]["assignments"]) if data else None
    endpoint, filters = {
        "finance": ("finance/purchase-payables", {"status": key}),
        "receivables": ("finance/statements", {"status": "ACTIVE", "settlement_status": key}),
        "quality": ("material-inventory/purchase-receipt-records", {"quality": "PENDING"}),
        "technical": ("boms", {"status": "PENDING_CONFIRMATION"}),
        "metalSample": ("sample-requests", {"status": key}),
        "fabricSample": ("sample-requests", {"status": key}),
        "coating": ("powder-coating-reminders", {"follow_up": key}),
    }.get(kind, ("tasks", {"scope": "ME", "status": key}))
    data = read(user, endpoint, page=1, page_size=1, **filters)
    return (data["total"] if kind == "quality" else data["meta"]["total"]) if data else None


def items_for(user, origin):
    identity = user_payload(user)
    if identity["waiting_for_role"]:
        return []
    kind, workshop = role_for(identity)
    metrics = METRICS[kind]
    if kind in OVERVIEWS:
        options = {"workshop": workshop} if kind == "director" and workshop else {}
        result = read(user, OVERVIEWS[kind], **options)
        if not result:
            return []
        data = result["data"]
        if kind == "warehouse":
            counts = {key: q["count"] for key, q in data["queues"].items() if q["available"]}
        elif kind == "production":
            counts = (data["sections"]["tasks"]["data"] or {}).get("counts", {})
        else:
            counts = data["counts"]
    else:
        counts = {key: one_count(user, kind, key) for key, _ in metrics}
    base = origin + "/wecom/workbench/" + ("warehouse/" if kind == "warehouse" else "")
    items = []
    for key, label in metrics:
        count = counts.get(key)
        if count is None:
            continue
        if type(count) is not int or count < 0:
            raise ValueError("invalid count: " + key)
        items.append({"key": label, "data": str(count), "jump_url": base + key})
    return items


def post(client, endpoint, **payload):
    token = client._access_token()
    url = client.API_BASE_URL + "agent/" + endpoint + "?" + urlencode({"access_token": token})
    request = Request(url, data=json.dumps({"agentid": client.agent_id, **payload}).encode(),
                      headers={"Content-Type": "application/json"})
    with client.opener.open(request, timeout=client.TIMEOUT_SECONDS) as response:
        result = json.load(response)
    _check_result(result)
    return result


def sync(apply):
    config = WeComConfig.objects.get(enabled=True)
    client = WeComClient(config)
    scope = client._authenticated_get("agent/get", {"agentid": client.agent_id})
    _check_result(scope)
    visible = {u["userid"] for u in scope.get("allow_userinfos", {}).get("user", [])}
    for party in scope.get("allow_partys", {}).get("partyid", []):
        members = client._authenticated_get("user/simplelist", {"department_id": party, "fetch_child": 1})
        _check_result(members)
        visible.update(u["userid"] for u in members["userlist"])
    if scope.get("allow_tags", {}).get("tagid"):
        raise ValueError("应用已增加标签范围，需要核对成员")
    bindings = {b.user_id.casefold(): b for b in bindings_with_login_permission().filter(
        ACTIVE_BINDING, corp_id=config.corp_id, has_login_permission=True)}
    origin = config.erp_origin.rstrip("/")
    default = [{"key": "海趣 ERP", "data": "进入", "jump_url": origin + "/"}]
    groups = defaultdict(list)
    personal = 0
    sample = None
    for userid in sorted(visible):
        binding = bindings.get(userid.casefold())
        items = items_for(binding.employee.user, origin) if binding else []
        personal += bool(items)
        if sample is None and items:
            sample = (userid, items)
        groups[json.dumps(items or default, ensure_ascii=False)].append(userid)
    print(f"可见 {len(visible)}，岗位数字 {personal}，普通入口 {len(visible)-personal}", flush=True)
    if not apply:
        return
    current = post(client, "get_workbench_template")
    if current["type"] != "keydata":
        post(client, "set_workbench_template", type="keydata", keydata={"items": default}, replace_user_data=True)
    for serialized, users in groups.items():
        payload = {"type": "keydata", "keydata": {"items": json.loads(serialized)}}
        for start in range(0, len(users), 1000):
            post(client, "batch_set_workbench_data", userid_list=users[start:start+1000], data=payload)
    if post(client, "get_workbench_template")["type"] != "keydata":
        raise ValueError("模板回读不一致")
    if sample:
        result = post(client, "get_workbench_data", userid=sample[0])["data"]
        fields = ("key", "data", "jump_url")
        if result["type"] != "keydata" or [[i.get(k) for k in fields] for i in result["keydata"]["items"]] != [[i[k] for k in fields] for i in sample[1]]:
            raise ValueError("成员卡片回读不一致")
        print("抽查卡片已回读核对", flush=True)


sync("--apply" in sys.argv)
