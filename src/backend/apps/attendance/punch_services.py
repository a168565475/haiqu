import hashlib
import json
import logging
from datetime import datetime, time
from math import asin, cos, radians, sin, sqrt

from django.core.cache import caches
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.core.identity_switch_services import switch_state
from apps.wecom.client import CACHE_ERRORS, WeComError
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .client import SHANGHAI, AttendanceClient
from .services import valid_configuration


VERIFY_RECEIPT = "本次打卡正在处理或回执待核对，请刷新记录或到企业微信查看。"
ACCEPTED = "企业微信已接收本次打卡，请刷新查看最新记录。"
logger = logging.getLogger(__name__)


class PunchWeComAuthRequired(PermissionDenied):
    api_error_code = "PUNCH_WECOM_AUTH_REQUIRED"
    default_detail = "请从本人企业微信重新验证身份后打卡。"


def punch_identity(request):
    if (switch_state(request) or {}).get("active"):
        raise PermissionDenied("切换账号期间不能代员工打卡，请从本人企业微信进入。")
    config = get_config()
    if not valid_configuration(config):
        raise Conflict("企业微信应用未启用或配置不完整，请联系管理员。")
    binding = WeComBinding.objects.filter(employee=request.employee, corp_id=config.corp_id).first()
    if binding is None:
        raise PermissionDenied("当前员工尚未绑定本企业的企业微信成员，请联系管理员。")
    identity = request.session.get("wecom_punch_identity")
    if (not isinstance(identity, dict) or identity.get("corp_id") != config.corp_id
            or identity.get("employee_id") != str(binding.employee_id)
            or not isinstance(identity.get("user_id"), str) or identity["user_id"].lower() != binding.user_id.lower()):
        raise PunchWeComAuthRequired()
    return config, binding


def _distance_m(latitude, longitude, place):
    lat, other = radians(latitude), radians(place["latitude"])
    dlon = radians(longitude - place["longitude"])
    half_chord = sin((lat - other) / 2) ** 2 + cos(lat) * cos(other) * sin(dlon / 2) ** 2
    return 12742000 * asin(sqrt(min(1, half_chord)))


@sensitive_variables()
def _current_state(request):
    config, binding = punch_identity(request)
    client = AttendanceClient(config)
    now = timezone.now().astimezone(SHANGHAI)
    midnight = int(datetime.combine(now.date(), time.min, SHANGHAI).timestamp())
    rule, locations, blocked = client.get_member_punch_rule(midnight, binding.user_id)
    records = []
    for row in client.get_records("raw", midnight, int(now.timestamp()), [binding.user_id]):
        if midnight <= row["checkin_time"] <= int(now.timestamp()) and row.get("checkin_type") != "外出打卡":
            records.append({"kind": row.get("checkin_type", ""),
                            "time": datetime.fromtimestamp(row["checkin_time"], SHANGHAI).isoformat(),
                            "location": row.get("location_title") or "", "exception": row.get("exception_type", "")})
    records.sort(key=lambda row: (row["time"], row["kind"], row["location"], row["exception"]))
    state = {"employee_name": request.employee.display_name, "date": now.date().isoformat(),
             "rule_name": rule, "locations": locations, "blocked_reason": blocked, "records": records}
    version = [config.corp_id, str(binding.pk), binding.user_id, state]
    digest = hashlib.sha256(json.dumps(version, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    key = "attendance:punch:" + digest
    state["etag"] = f'"{digest}"'
    state["blocked_reason"] = caches["wecom"].get(key) or blocked
    return state, key, client, binding


def punch_status(request):
    state, _, _, _ = _current_state(request)
    return state


@sensitive_variables()
def submit_punch(request, latitude, longitude):
    etag = request.headers.get("If-Match")
    if not etag:
        raise PreconditionRequired()
    state, key, client, binding = _current_state(request)
    if state["etag"] != etag:
        raise PreconditionFailed("打卡规则或今天的记录已变化，请刷新后重新定位。")
    if state["blocked_reason"]:
        raise Conflict(state["blocked_reason"])
    matches = [(distance, place) for place in state["locations"]
               if (distance := _distance_m(latitude, longitude, place)) <= place["radius_m"]]
    if not matches:
        raise ValidationError("当前位置超出你今天的打卡范围。")
    place = min(matches, key=lambda item: item[0])[1]
    now = timezone.now().astimezone(SHANGHAI).replace(microsecond=0)
    if now.date().isoformat() != state["date"]:
        raise PreconditionFailed("日期已切换，请刷新当天规则后打卡。")
    record = {"userid": binding.user_id, "checkin_time": int(now.timestamp()), "device_type": 3,
              "device_detail": "海趣ERP", "lat": round(latitude * 1000000), "lng": round(longitude * 1000000),
              "location_title": place["name"], "location_detail": place["detail"]}
    # 同一员工同一版本只能提交一次。企微没有幂等键，回执不确定时保留占位并等待真实记录更新。
    cache = caches["wecom"]
    if not cache.add(key, VERIFY_RECEIPT, 86400):
        raise Conflict(VERIFY_RECEIPT)
    try:
        client.add_punch_record(record)
    except WeComError as error:
        if error.code != "PUNCH_UNCERTAIN":
            cache.delete(key)
        raise
    try:
        cache.set(key, ACCEPTED, 86400)
    except CACHE_ERRORS:
        # 已收到企微成功回执；即使更新提示失败，预先占用的提交版本仍应保留。
        logger.warning("企业微信已接收打卡，更新提交状态提示失败。")
    return {"time": now.isoformat(), "location": place["name"]}
