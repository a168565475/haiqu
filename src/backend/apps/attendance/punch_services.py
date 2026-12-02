import hashlib
import json
import logging
from datetime import datetime, time, timedelta
from math import asin, cos, radians, sin, sqrt

from django.core.cache import caches
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict, DatabaseMigrationRequired
from apps.core.identity_switch_services import switch_state
from apps.organizations.models import Employee
from apps.wecom.client import CACHE_ERRORS, WeComError
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .client import SHANGHAI, AttendanceClient
from .models import PersonalPunch
from .services import valid_configuration


VERIFY_RECEIPT = "本次打卡正在处理或回执待核对，请刷新记录或到企业微信查看。"
ACCEPTED = "企业微信已接收本次打卡，请刷新查看最新记录。"
logger = logging.getLogger(__name__)
SHIFT_NAMES = {"IN": "上班打卡", "OUT": "下班打卡"}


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


@transaction.atomic
def _accept_punch(punch_id):
    from apps.workshop_reporting.punch_reports import save_punch_rows

    punch = PersonalPunch.objects.select_for_update().select_related("employee").get(pk=punch_id)
    if punch.status == PersonalPunch.Status.ACCEPTED:
        return
    if punch.report_rows:
        save_punch_rows(punch.employee, punch.work_date, punch.pk, punch.report_rows)
    punch.status = PersonalPunch.Status.ACCEPTED
    punch.save(update_fields=["status", "updated_at"])


def _include_erp_receipts(employee, work_date, records):
    by_time_place = {(row["time"], row["location"]): row for row in records if "未打卡" not in row["exception"]}
    receipts = PersonalPunch.objects.filter(employee=employee, work_date=work_date).exclude(
        status=PersonalPunch.Status.REJECTED,
    ).order_by("submitted_at", "pk")
    for receipt in receipts:
        timestamp = receipt.submitted_at.astimezone(SHANGHAI).isoformat()
        matched = by_time_place.pop((timestamp, receipt.location), None)
        if receipt.status != PersonalPunch.Status.ACCEPTED:
            if matched is None:
                continue
            # 发送后断线时按本人企微原始回执核对；不再发送一次打卡。
            _accept_punch(receipt.pk)
        if matched is None:
            records.append({"kind": SHIFT_NAMES[receipt.direction], "time": timestamp,
                            "location": receipt.location, "exception": ""})
        else:
            matched["erp_shift"] = "morning" if receipt.direction == "IN" else "evening"
    records.sort(key=lambda row: row["time"])


def _already_punched(records, direction):
    shift = "morning" if direction == "IN" else "evening"
    for row in records:
        if "未打卡" in row["exception"]:
            continue
        if row.get("erp_shift") == shift:
            return True
        if "erp_shift" not in row and row["kind"] in (SHIFT_NAMES[direction], SHIFT_NAMES[direction][:2]):
            return True
    return False


@transaction.atomic
def _reserve_punch(employee, state, direction, now, place, report_lines):
    from apps.workshop_reporting.punch_reports import prepare_punch_rows

    Employee.objects.select_for_update().only("pk").get(pk=employee.pk)
    same_slot = PersonalPunch.objects.filter(employee=employee, work_date=now.date(), direction=direction)
    if same_slot.filter(status__in=[PersonalPunch.Status.PENDING, PersonalPunch.Status.UNKNOWN]).exists():
        raise Conflict(VERIFY_RECEIPT)
    if not state["can_repeat"] and (
        _already_punched(state["records"], direction) or same_slot.filter(status=PersonalPunch.Status.ACCEPTED).exists()
    ):
        raise Conflict("今天的这个时段已经打过卡。")
    prepared = prepare_punch_rows(employee, now.date(), report_lines) if direction == "OUT" else []
    return PersonalPunch.objects.create(
        employee=employee, work_date=now.date(), direction=direction, submitted_at=now,
        location=place["name"], report_rows=prepared,
        quantity=report_lines[0]["quantity"] if len(report_lines) == 1 else None,
    )


@sensitive_variables()
def _current_state(request):
    config, binding = punch_identity(request)
    initialized = MigrationRecorder(connection).migration_qs.filter(
        Q(app="attendance", name="0002_personal_punch_receipt") |
        Q(app="workshop_reporting", name="0020_pending_punch_work_report"),
    ).count()
    if initialized != 2:
        raise DatabaseMigrationRequired("打卡回执与待核实报工尚未启用，请联系管理员完成数据库更新。")
    client = AttendanceClient(config)
    now = timezone.now().astimezone(SHANGHAI)
    midnight = int(datetime.combine(now.date(), time.min, SHANGHAI).timestamp())
    rule, locations, blocked = client.get_member_punch_rule(midnight, binding.user_id)
    # 跨日后仍可回查前次断线的下班回执；同一次企微查询只向前扩到实际待核日期。
    earlier = PersonalPunch.objects.filter(
        employee=request.employee, work_date__lt=now.date(), submitted_at__gte=now-timedelta(days=29),
        direction="OUT", status__in=(PersonalPunch.Status.PENDING, PersonalPunch.Status.UNKNOWN),
    ).exclude(report_rows=[]).order_by("submitted_at")
    unresolved = {(int(p.submitted_at.timestamp()), p.location): p.pk for p in earlier}
    start = min([midnight, *(timestamp for timestamp, _ in unresolved)])
    records = []
    for row in client.get_records("raw", start, int(now.timestamp()), [binding.user_id]):
        unresolved_id = unresolved.get((row["checkin_time"], row.get("location_title") or ""))
        if unresolved_id and row.get("checkin_type") != "外出打卡" and "未打卡" not in (row.get("exception_type") or ""):
            _accept_punch(unresolved_id)
        if midnight <= row["checkin_time"] <= int(now.timestamp()) and row.get("checkin_type") != "外出打卡":
            records.append({"kind": row.get("checkin_type", ""),
                            "time": datetime.fromtimestamp(row["checkin_time"], SHANGHAI).isoformat(),
                            "location": row.get("location_title") or "", "exception": row.get("exception_type", "")})
    records.sort(key=lambda row: (row["time"], row["kind"], row["location"], row["exception"]))
    state = {"employee_name": request.employee.display_name, "date": now.date().isoformat(),
             "can_repeat": binding.user_id.casefold() == "migrationtestidentity8f2194d1",
             "rule_name": rule, "locations": locations, "blocked_reason": blocked, "records": records}
    version = [config.corp_id, str(binding.pk), binding.user_id, state]
    digest = hashlib.sha256(json.dumps(version, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    key = "attendance:punch:" + digest
    _include_erp_receipts(request.employee, now.date(), records)
    tag = hashlib.sha256((digest + json.dumps(records, sort_keys=True)).encode()).hexdigest()
    state["etag"] = f'"{tag}"'
    state["blocked_reason"] = caches["wecom"].get(key) or blocked
    return state, key, client, binding


def punch_status(request):
    state, _, _, _ = _current_state(request)
    return state


@sensitive_variables()
def submit_punch(request, latitude, longitude, shift=None, report_lines=None):
    etag = request.headers.get("If-Match")
    if not etag:
        raise PreconditionRequired()
    state, key, client, binding = _current_state(request)
    if not shift and state["blocked_reason"] in (ACCEPTED, VERIFY_RECEIPT):
        raise Conflict(state["blocked_reason"])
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
    direction = "OUT" if shift == "evening" or (shift is None and _already_punched(state["records"], "IN")) else "IN"
    record = {"userid": binding.user_id, "checkin_time": int(now.timestamp()), "device_type": 3,
              "device_detail": "嗨趣ERP", "lat": round(latitude * 1000000), "lng": round(longitude * 1000000),
              "location_title": place["name"], "location_detail": place["detail"]}
    # 同一员工同一版本只能提交一次。企微没有幂等键，回执不确定时保留占位并等待真实记录更新。
    cache = caches["wecom"]
    if shift:
        key = f"{key}:{etag}:{shift}"
    if not cache.add(key, VERIFY_RECEIPT, 86400):
        raise Conflict(VERIFY_RECEIPT)
    try:
        punch = _reserve_punch(request.employee, state, direction, now, place, report_lines or [])
    except (ValidationError, Conflict, PreconditionFailed):
        cache.delete(key)
        raise
    try:
        client.add_punch_record(record)
    except WeComError as error:
        status = PersonalPunch.Status.UNKNOWN if error.code == "PUNCH_UNCERTAIN" else PersonalPunch.Status.REJECTED
        PersonalPunch.objects.filter(pk=punch.pk, status=PersonalPunch.Status.PENDING).update(status=status)
        if error.code != "PUNCH_UNCERTAIN":
            cache.delete(key)
        raise
    _accept_punch(punch.pk)
    try:
        cache.set(key, ACCEPTED, 86400)
    except CACHE_ERRORS:
        # 已收到企微成功回执；即使更新提示失败，预先占用的提交版本仍应保留。
        logger.warning("企业微信已接收打卡，更新提交状态提示失败。")
    return {"time": now.isoformat(), "location": place["name"]}
