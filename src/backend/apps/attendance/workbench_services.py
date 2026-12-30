"""新版考勤月表工作台业务服务：自动员工同步、一站式考勤同步、人工修正、薪资调整、Excel 导出与夜间日报推送。"""
import io
import logging
import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.access_control import module_policy
from apps.access_control.permissions import CanManageAccounts, CanManageOrganization, SuperadministratorOnly
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.files.uploads import save_scanned_image
from apps.organizations.models import Employee, OrganizationUnit
from apps.wecom.client import WeComClient, WeComError
from apps.wecom.credentials import encrypt_secret
from apps.wecom.department_mapping_selectors import mapping_snapshot
from apps.wecom.directory_client import WeComDirectoryClient
from apps.wecom.directory_selectors import directory_plan, member_rejection
from apps.wecom.employee_department_snapshots import department_snapshot
from apps.wecom.employee_onboarding import assign_initial_workshop, assign_mapped_departments
from apps.wecom.models import WeComBinding, WeComConfig
from apps.wecom.selectors import get_config
from . import notices
from .models import (
    AttendanceDayAttachment,
    AttendanceDayOverride,
    AttendanceMonth,
    AttendanceSalaryAdjustment,
    AttendanceSyncRun,
    AttendanceWorkbenchConfig,
    EmployeePayrollProfile,
    PayrollBatch,
    PayrollItem,
)
from .payroll_services import apply_daily_deductions, recalculate_item_tax_and_net
from .services import (
    _fetch, _lock_run, _same_configuration, _store_result, configuration_version, require_access, valid_configuration,
)
from .source import BEIJING
from .workbench_selectors import build_matrix, get_month_submission, get_workbench_config


logger = logging.getLogger(__name__)


def can_sync_employees(request, workbench_config):
    return bool(
        workbench_config["auto_sync_employees"]
        and settings.ACCESS_MANAGEMENT_ENABLED
        and module_policy.has_permission(request, "attendance.sync_attendance")
        and CanManageAccounts().has_permission(request, None)
        and CanManageOrganization().has_permission(request, None)
    )


def require_employee_sync(request):
    if request is None or not can_sync_employees(request, get_workbench_config(get_config().corp_id)):
        raise PermissionDenied("联动建档须开启自动同步员工，并具备考勤同步、账号管理和组织管理权限。")


def _require_workbench_admin(request):
    actor = require_access(request, sync=True, fresh=True)
    if not SuperadministratorOnly().has_permission(request, None):
        raise PermissionDenied(SuperadministratorOnly.message)
    return actor


@sensitive_variables()
def sync_wecom_employees_auto(config, *, actor_employee=None, request=None):
    """拉取企微通讯录并全自动建档/更新 ERP 员工与 WeComBinding（不创建登录账号、不自动授角色）。"""
    if request is None and not (actor_employee and actor_employee.user and actor_employee.user.is_superuser):
        raise PermissionDenied("联动建档需要已授权的经办员工。")
    if not valid_configuration(config):
        raise Conflict("企业微信应用未启用或配置不完整，请联系管理员。")

    try:
        directory = WeComDirectoryClient(config).read_directory()
    except WeComError as exc:
        raise Conflict("企业微信通讯录读取失败，请核对应用权限和联系人范围后重试。") from exc

    created_names = []
    updated_bindings = 0
    mapped_departments = 0

    with transaction.atomic():
        locked = WeComConfig.objects.select_for_update().first()
        if configuration_version(locked) != configuration_version(config) or directory["corp_id"] != config.corp_id:
            raise Conflict("读取通讯录期间企业微信配置已变化，请重新同步。")
        if request is not None:
            actor_employee = require_access(request, sync=True, fresh=True)
            require_employee_sync(request)
        # 与部门管理保持相同锁顺序，先锁根组织，再锁绑定与员工。
        OrganizationUnit.objects.select_for_update().filter(unit_code="HAIQU").first()
        existing_by_uid = {
            b.user_id.lower(): b
            for b in WeComBinding.objects.select_for_update()
            .select_related("employee")
            .filter(corp_id=config.corp_id)
        }
        mappings = mapping_snapshot(config.corp_id)
        members = directory_plan(directory, mappings=mappings)
        for member in members:
            # 同名待核对、已删除、已退出或来源资料不全的成员留给员工管理处理。
            if member["action"] not in ("CREATE", "EXISTING") or member_rejection(member):
                continue
            raw_uid = member["userid"]
            uid_key = raw_uid.lower()
            name = member["name"]
            snap = department_snapshot(directory, member)
            binding = existing_by_uid.get(uid_key)

            if binding is not None:
                if binding.employee.archived_at is not None or binding.employee.status != "ACTIVE":
                    continue
                changed_fields = []
                if name and binding.member_name != name:
                    binding.member_name = name
                    changed_fields.append("member_name")
                if binding.department_snapshot != snap:
                    binding.department_snapshot = snap
                    changed_fields.append("department_snapshot")
                if changed_fields:
                    binding.save(update_fields=[*changed_fields, "updated_at"])
                    updated_bindings += 1
            else:
                employee = Employee.objects.create(
                    user=None,
                    employee_code="WECOM-" + uuid.uuid4().hex[:12].upper(),
                    display_name=name,
                )
                binding = WeComBinding.objects.create(
                    corp_id=config.corp_id,
                    user_id=raw_uid,
                    member_name=name,
                    department_snapshot=snap,
                    employee=employee,
                    source="AUTO",
                    created_account=False,
                    created_by_employee=actor_employee,
                )
                existing_by_uid[uid_key] = binding
                created_names.append(name)
                if actor_employee is not None or request is not None:
                    write_audit_log(
                        object_type="WECOM_EMPLOYEE_AUTO_SYNC",
                        object_id=employee.pk,
                        action="AUTO_CREATE",
                        actor_employee=actor_employee,
                        request=request,
                        after_data={"user_id": raw_uid, "display_name": employee.display_name},
                    )
            plan = member["department_plan"]
            mapped_departments += assign_mapped_departments(binding.employee, plan, actor_employee)
            if member["action"] == "CREATE":
                assign_initial_workshop(binding.employee, member, mappings, plan, actor_employee=actor_employee, request=request)

    return {
        "total_directory_members": len(members),
        "created_employees": len(created_names),
        "created_names": created_names[:30],
        "updated_bindings": updated_bindings,
        "mapped_departments": mapped_departments,
    }


@sensitive_variables()
def run_quick_sync(month, *, sync_employees=False, actor_employee=None, request=None):
    """服务端一站式同步指定月份的企业微信考勤（可选联动自动同步员工档案）。"""
    if request is not None:
        actor_employee = require_access(request, sync=True, fresh=True)
    if sync_employees:
        require_employee_sync(request)
    config = get_config()
    if not valid_configuration(config):
        raise Conflict("企业微信应用未启用或配置不完整，请联系管理员。")

    employee_sync_result = None
    if sync_employees:
        employee_sync_result = sync_wecom_employees_auto(
            config, actor_employee=actor_employee, request=request
        )

    # 创建一次标准 AttendanceSyncRun，保证新旧两版页面共享同一份最新快照
    with transaction.atomic():
        locked_config = WeComConfig.objects.select_for_update().first()
        if configuration_version(locked_config) != configuration_version(config):
            raise Conflict("企业微信配置已变化，请重新同步。")
        period, _ = AttendanceMonth.objects.get_or_create(corp_id=locked_config.corp_id, month=month)
        period = AttendanceMonth.objects.select_for_update().get(pk=period.pk)
        run = AttendanceSyncRun.objects.create(
            period=period,
            idempotency_key=uuid.uuid4(),
            config_version=configuration_version(locked_config),
            requested_by=str(actor_employee.pk) if actor_employee else "SYSTEM_CRON",
            status=AttendanceSyncRun.Status.RUNNING,
            steps=[{"phase": "scope"}, {"phase": "departments"}],
        )
        period.current_run = run
        period.save(update_fields=["current_run", "updated_at"])

    # 逐步执行所有同步步骤（每次外部调用不持有数据库锁）
    while run.completed_steps < len(run.steps):
        step = run.steps[run.completed_steps]
        try:
            result = _fetch(config, step)
            with transaction.atomic():
                # 与原考勤页共用月份快照。迟到的响应不得覆盖新任务或写入其他企业。
                current_config, period, current = _lock_run(run.pk)
                if (period.current_run_id != run.pk or current.completed_steps != run.completed_steps
                        or current.lease_token or current.status != AttendanceSyncRun.Status.RUNNING
                        or not _same_configuration(current_config, current)):
                    raise Conflict("考勤同步任务或企业微信配置已变化，请刷新核对。")
                if request is not None:
                    require_access(request, sync=True, fresh=True)
                run = current
                _store_result(run, step, result)
                run.completed_steps += 1
                if run.completed_steps == len(run.steps):
                    run.status = AttendanceSyncRun.Status.SUCCESS
                    run.finished_at = timezone.now()
                    period.active_run = run
                    period.save(update_fields=["active_run", "updated_at"])
                run.save()
        except WeComError as exc:
            with transaction.atomic():
                _, period, current = _lock_run(run.pk)
                if (period.current_run_id != run.pk or current.completed_steps != run.completed_steps
                        or current.lease_token or current.status != AttendanceSyncRun.Status.RUNNING):
                    raise Conflict("考勤同步任务已变化，请刷新核对。") from exc
                run = current
                run.status = AttendanceSyncRun.Status.FAILED
                run.error_code = exc.code or "UPSTREAM_UNAVAILABLE"
                run.error_message = exc.message or "企业微信接口暂不可用，请稍后重试。"
                run.save()
            raise Conflict(f"企业微信考勤同步失败：{run.error_message}") from exc

    if actor_employee is not None or request is not None:
        write_audit_log(
            object_type="ATTENDANCE_WORKBENCH_SYNC",
            object_id=run.pk,
            action="QUICK_SYNC_SUCCESS",
            actor_employee=actor_employee,
            request=request,
            after_data={
                "month": month,
                "scanned_members": run.scanned_members,
                "employee_sync": employee_sync_result,
            },
        )

    counts = {"raw": 0, "daily": 0, "monthly": 0}
    for kind in run.records.values_list("kind", flat=True):
        if kind in counts:
            counts[kind] += 1

    return {
        "month": month,
        "run_id": str(run.pk),
        "status": run.status,
        "scanned_members": run.scanned_members,
        "raw_count": counts["raw"],
        "daily_count": counts["daily"],
        "monthly_count": counts["monthly"],
        "employee_sync": employee_sync_result,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


MAX_DAY_ATTACHMENTS = 5


def _serialize_day_attachment(att):
    bf = att.business_file
    return {
        "id": str(att.pk),
        "original_name": bf.original_name,
        "size_bytes": bf.size_bytes,
        "content_type": bf.content_type,
        "caption": att.caption,
        "preview_url": f"/api/v1/attendance/matrix/override/attachments/{att.pk}/preview/",
        "created_at": att.created_at.isoformat() if att.created_at else None,
    }


def _sync_draft_payroll_daily_adjustments(corp_id, uid, work_date):
    """将考勤罚款及预支的变化同步到当月草稿。"""
    month = work_date.strftime("%Y-%m")
    item = (
        PayrollItem.objects.select_for_update()
        .select_related("batch")
        .filter(
            batch__corp_id=corp_id,
            batch__month=month,
            batch__status=PayrollBatch.Status.DRAFT,
            user_id=uid,
        )
        .first()
    )
    if item is None:
        return
    month_start = work_date.replace(day=1)
    if work_date.month == 12:
        next_month_start = date(work_date.year + 1, 1, 1)
    else:
        next_month_start = date(work_date.year, work_date.month + 1, 1)
    agg = AttendanceDayOverride.objects.filter(
        corp_id=corp_id,
        user_id=uid,
        work_date__gte=month_start,
        work_date__lt=next_month_start,
    ).aggregate(total_fine=Sum("fine_amount"), total_advance=Sum("advance_amount"))
    total_fine = agg["total_fine"] or Decimal("0.00")
    total_advance = agg["total_advance"] or Decimal("0.00")

    detail = dict(item.attendance_deduction_detail or {})
    apply_daily_deductions(item, total_fine, total_advance)
    daily_fines = []
    daily_advances = []
    for ov in AttendanceDayOverride.objects.filter(
        corp_id=corp_id,
        user_id=uid,
        work_date__gte=month_start,
        work_date__lt=next_month_start,
    ).filter(Q(fine_amount__gt=0) | Q(advance_amount__gt=0)).annotate(attachment_count=Count("attachments")).order_by("work_date"):
        att_cnt = ov.attachment_count
        if ov.fine_amount and ov.fine_amount > 0:
            daily_fines.append({
                "date": ov.work_date.isoformat(),
                "amount": float(ov.fine_amount),
                "reason": ov.fine_reason or ov.remark or "",
                "attachment_count": att_cnt,
            })
        if ov.advance_amount and ov.advance_amount > 0:
            daily_advances.append({
                "date": ov.work_date.isoformat(),
                "amount": float(ov.advance_amount),
                "reason": ov.advance_reason or ov.remark or "",
                "attachment_count": att_cnt,
            })
    detail["daily_fine_total"] = float(total_fine)
    detail["daily_fines"] = daily_fines
    detail["daily_advance_total"] = float(total_advance)
    detail["daily_advances"] = daily_advances
    item.attendance_deduction_detail = detail

    recalculate_item_tax_and_net(item, corp_id)
    item.save(
        update_fields=[
            "fine_amount",
            "post_tax_deduction",
            "gross_salary",
            "income_tax_amount",
            "social_security_company",
            "attendance_deduction_detail",
            "net_salary",
            "updated_at",
        ]
    )


@transaction.atomic
def save_day_override(request, data):
    actor = require_access(request, sync=True, fresh=True)
    corp_id = get_config().corp_id
    uid = data["user_id"].strip().lower()
    work_date = data["work_date"]

    if data.get("clear"):
        override = AttendanceDayOverride.objects.select_for_update().filter(
            corp_id=corp_id, user_id=uid, work_date=work_date
        ).first()
        if override is not None:
            override_id = override.pk
            override.delete()
            _sync_draft_payroll_daily_adjustments(corp_id, uid, work_date)
            write_audit_log(
                object_type="ATTENDANCE_DAY_OVERRIDE",
                object_id=override_id,
                action="CLEAR",
                actor_employee=actor,
                request=request,
                after_data={"user_id": uid, "work_date": work_date.isoformat(), "deleted": 1},
            )
        return {"cleared": True, "user_id": uid, "work_date": work_date.isoformat()}

    fine_amount = data.get("fine_amount")
    if fine_amount is None:
        fine_amount = Decimal("0.00")
    advance_amount = data.get("advance_amount")
    if advance_amount is None:
        advance_amount = Decimal("0.00")

    obj, _ = AttendanceDayOverride.objects.update_or_create(
        corp_id=corp_id,
        user_id=uid,
        work_date=work_date,
        defaults={
            "punch_in": data.get("punch_in", ""),
            "punch_out": data.get("punch_out", ""),
            "work_hours": data.get("work_hours"),
            "status_override": data.get("status_override", ""),
            "fine_amount": fine_amount,
            "fine_reason": (data.get("fine_reason") or "").strip(),
            "advance_amount": advance_amount,
            "advance_reason": (data.get("advance_reason") or "").strip(),
            "remark": data.get("remark", ""),
            "updated_by_employee": actor,
        },
    )
    _sync_draft_payroll_daily_adjustments(corp_id, uid, work_date)
    write_audit_log(
        object_type="ATTENDANCE_DAY_OVERRIDE",
        object_id=obj.pk,
        action="UPSERT",
        actor_employee=actor,
        request=request,
        after_data={
            "user_id": uid,
            "work_date": work_date.isoformat(),
            "punch_in": obj.punch_in,
            "punch_out": obj.punch_out,
            "status_override": obj.status_override,
            "fine_amount": float(obj.fine_amount),
            "fine_reason": obj.fine_reason,
            "advance_amount": float(obj.advance_amount),
            "advance_reason": obj.advance_reason,
            "remark": obj.remark,
        },
    )
    attachments = [
        _serialize_day_attachment(att)
        for att in obj.attachments.select_related("business_file").all()
    ]
    return {
        "user_id": uid,
        "work_date": work_date.isoformat(),
        "punch_in": obj.punch_in,
        "punch_out": obj.punch_out,
        "work_hours": float(obj.work_hours) if obj.work_hours is not None else None,
        "status_override": obj.status_override,
        "fine_amount": float(obj.fine_amount),
        "fine_reason": obj.fine_reason,
        "advance_amount": float(obj.advance_amount),
        "advance_reason": obj.advance_reason,
        "remark": obj.remark,
        "attachments": attachments,
    }


@transaction.atomic
def upload_day_attachment(request, *, user_id, work_date, uploaded_file, caption=""):
    actor = require_access(request, sync=True, fresh=True)
    corp_id = get_config().corp_id
    uid = user_id.strip().lower()

    override, _ = AttendanceDayOverride.objects.select_for_update().get_or_create(
        corp_id=corp_id,
        user_id=uid,
        work_date=work_date,
        defaults={"updated_by_employee": actor},
    )
    if override.attachments.count() >= MAX_DAY_ATTACHMENTS:
        raise ValidationError(f"单日最多上传 {MAX_DAY_ATTACHMENTS} 张凭证图片。")

    business_file = save_scanned_image(
        uploaded_file,
        actor,
        storage_folder="attendance/day-proofs",
        field_label="考勤凭证图片",
    )
    attachment = AttendanceDayAttachment.objects.create(
        override=override,
        business_file=business_file,
        caption=(caption or "").strip()[:200],
        uploaded_by_employee=actor,
    )
    write_audit_log(
        object_type="ATTENDANCE_DAY_ATTACHMENT",
        object_id=attachment.pk,
        action="UPLOAD",
        actor_employee=actor,
        request=request,
        after_data={
            "user_id": uid,
            "work_date": work_date.isoformat(),
            "original_name": business_file.original_name,
            "size_bytes": business_file.size_bytes,
        },
    )
    return _serialize_day_attachment(attachment)


@transaction.atomic
def delete_day_attachment(request, attachment_id):
    actor = require_access(request, sync=True, fresh=True)
    corp_id = get_config().corp_id
    attachment = (
        AttendanceDayAttachment.objects.select_for_update()
        .select_related("override", "business_file")
        .filter(pk=attachment_id, override__corp_id=corp_id)
        .first()
    )
    if attachment is None:
        raise NotFound("考勤凭证图片不存在。")
    uid = attachment.override.user_id
    work_date = attachment.override.work_date
    orig_name = attachment.business_file.original_name
    att_id = attachment.pk
    attachment.delete()
    write_audit_log(
        object_type="ATTENDANCE_DAY_ATTACHMENT",
        object_id=att_id,
        action="DELETE",
        actor_employee=actor,
        request=request,
        after_data={"user_id": uid, "work_date": work_date.isoformat(), "original_name": orig_name},
    )
    return {"deleted": True, "id": str(att_id)}


@transaction.atomic
def save_salary_adjustment(request, data):
    actor = _require_workbench_admin(request)
    corp_id = get_config().corp_id
    month = data["month"]
    uid = data["user_id"].strip().lower()
    cfg = get_workbench_config(corp_id)

    existing = AttendanceSalaryAdjustment.objects.filter(
        corp_id=corp_id, month=month, user_id=uid
    ).first()
    base_salary = (
        data["base_salary"]
        if data.get("base_salary") is not None
        else (existing.base_salary if existing else Decimal(str(cfg["default_base_salary"])))
    )
    full_bonus = (
        data["full_attendance_bonus"]
        if data.get("full_attendance_bonus") is not None
        else (existing.full_attendance_bonus if existing else Decimal(str(cfg["default_full_attendance_bonus"])))
    )
    bonus = (
        data["bonus"]
        if data.get("bonus") is not None
        else (existing.bonus if existing else Decimal("0.00"))
    )
    remark = data.get("remark", existing.remark if existing else "")

    obj, _ = AttendanceSalaryAdjustment.objects.update_or_create(
        corp_id=corp_id,
        month=month,
        user_id=uid,
        defaults={
            "base_salary": base_salary,
            "full_attendance_bonus": full_bonus,
            "bonus": bonus,
            "remark": remark,
            "updated_by_employee": actor,
        },
    )

    # 双向同步到「员工管理 → 工厂薪资档案」(EmployeePayrollProfile)
    binding = WeComBinding.objects.filter(corp_id=corp_id, user_id__iexact=uid).select_related("employee").first()
    if binding and binding.employee:
        profile, _ = EmployeePayrollProfile.objects.get_or_create(employee=binding.employee)
        profile_changed = False
        if data.get("pay_type") in ("HOURLY", "PIECE", "MIXED") and profile.pay_type != data["pay_type"]:
            profile.pay_type = data["pay_type"]
            profile_changed = True
        if data.get("base_salary") is not None and profile.base_salary != data["base_salary"]:
            profile.base_salary = data["base_salary"]
            profile_changed = True
        if data.get("social_security_personal") is not None and profile.social_security_personal != data["social_security_personal"]:
            profile.social_security_personal = data["social_security_personal"]
            profile_changed = True
        if profile_changed:
            profile.updated_by_employee = actor
            profile.save()
    write_audit_log(
        object_type="ATTENDANCE_SALARY_ADJUSTMENT",
        object_id=obj.pk,
        action="UPSERT",
        actor_employee=actor,
        request=request,
        after_data={
            "month": month,
            "user_id": uid,
            "fields": sorted(k for k in ("base_salary", "full_attendance_bonus", "bonus", "remark") if data.get(k) is not None),
        },
    )
    return {
        "month": month,
        "user_id": uid,
        "base_salary": float(obj.base_salary),
        "full_attendance_bonus": float(obj.full_attendance_bonus),
        "bonus": float(obj.bonus),
        "remark": obj.remark,
    }


@transaction.atomic
def save_workbench_config(request, data):
    actor = _require_workbench_admin(request)
    corp_id = get_config().corp_id
    obj, _ = AttendanceWorkbenchConfig.objects.get_or_create(corp_id=corp_id)
    for field in (
        "default_base_salary",
        "default_full_attendance_bonus",
        "auto_sync_employees",
        "nightly_push_enabled",
        "nightly_push_user_ids",
        "sync_leave_to_wecom",
    ):
        if field in data:
            val = data[field]
            if field == "nightly_push_user_ids":
                val = [str(x).strip() for x in val if str(x).strip()]
            setattr(obj, field, val)
    if data.get("clear_contacts_secret"):
        obj.contacts_secret_ciphertext = ""
    elif (data.get("contacts_secret") or "").strip():
        obj.contacts_secret_ciphertext = encrypt_secret(data["contacts_secret"].strip())
    if (data.get("contacts_callback_token") or "").strip():
        obj.contacts_callback_token_ciphertext = encrypt_secret(data["contacts_callback_token"].strip())
    if (data.get("contacts_callback_aes_key") or "").strip():
        obj.contacts_callback_aes_key_ciphertext = encrypt_secret(data["contacts_callback_aes_key"].strip())
    obj.save()
    write_audit_log(
        object_type="ATTENDANCE_WORKBENCH_CONFIG",
        object_id=obj.pk,
        action="UPDATE",
        actor_employee=actor,
        request=request,
        after_data={"fields": sorted(data)},
    )
    return get_workbench_config(corp_id)


def build_nightly_report_text(month=None, target_date=None):
    """生成企业微信每晚考勤统计与异常日报文本。"""
    now = timezone.now().astimezone(BEIJING)
    target = target_date or now.date()
    target_month = month or target.strftime("%Y-%m")
    target_iso = target.isoformat()

    matrix = build_matrix(target_month)
    employees = matrix["employees"]
    summary = matrix["summary"]

    punched_today = 0
    abnormal_today = []
    for emp in employees:
        cell = emp["cells"].get(target_iso)
        if cell and not cell.get("is_empty"):
            punched_today += 1
            if cell.get("is_abnormal"):
                reason = cell.get("label") or (
                    "缺卡" if cell.get("missing_punch") else "打卡异常"
                )
                abnormal_today.append(f"{emp['name']}({reason})")
        elif target_iso in matrix.get("work_dates", []):
            abnormal_today.append(f"{emp['name']}(未打卡)")

    lines = [
        f"📋 {target.month}月{target.day}日 企业微信考勤日报",
        f"• 今日出勤：{punched_today}/{len(employees)} 人",
    ]
    if abnormal_today:
        shown = "、".join(abnormal_today[:15])
        suffix = f" 等共{len(abnormal_today)}人" if len(abnormal_today) > 15 else ""
        lines.append(f"• 今日异常：{shown}{suffix}")
    else:
        lines.append("• 今日异常：无")

    lines.append(
        f"• {target_month} 累计：{summary['employee_count']} 人，"
        f"共 {summary['total_attendance_days']} 人天 / {summary['total_hours']} 小时"
    )
    config = get_config()
    origin = (config.erp_origin or "").rstrip("/")
    if origin:
        lines.append(f"👉 查看月表：{origin}/attendance/workbench")
    return "\n".join(lines)


@sensitive_variables()
@transaction.atomic
def submit_attendance_month(request, *, month, action="SUBMIT", remark=""):
    """历史月表和站内消息一起提交，成功后再发企业微信。"""
    actor = require_access(request, sync=True, fresh=True)
    config = get_config()
    corp_id = config.corp_id
    if month >= timezone.now().astimezone(BEIJING).strftime("%Y-%m"):
        raise Conflict("当月考勤尚未结束，需等次月后再提交给财务。")
    batch = PayrollBatch.objects.select_for_update().filter(corp_id=corp_id, month=month).first()
    if batch is not None and batch.status != PayrollBatch.Status.DRAFT:
        raise Conflict("当前月份工资表已锁定或已发放，不能修改考勤提交状态。")
    period = AttendanceMonth.objects.select_for_update().filter(corp_id=corp_id, month=month).first()
    if period is None or not period.active_run_id:
        raise Conflict("尚无已同步的考勤月表，不能提交。")
    submit = action == "SUBMIT"
    if submit == bool(period.submitted_at):
        raise Conflict("提交状态已变化，请刷新考勤月表。")
    period.submitted_at = timezone.now() if submit else None
    period.submitted_by_employee = actor if submit else None
    period.submission_remark = remark.strip() if submit else ""
    period.save(update_fields=["submitted_at", "submitted_by_employee", "submission_remark", "updated_at"])
    log = write_audit_log(
        object_type="ATTENDANCE_MONTH_SUBMISSION", object_id=period.pk, action=action,
        actor_employee=actor, request=request, after_data={"month": month, "remark": period.submission_remark},
    )
    notified = []
    if submit:
        recipient = notices.tell_month_submitted(period, actor, log.pk)
        if recipient is not None:
            notified.append(recipient.employee_name)
            if settings.WECOM_NOTIFICATIONS_ENABLED:
                transaction.on_commit(lambda: _send_month_wecom(config, period, recipient))
    return {"submission": get_month_submission(corp_id, month), "wecom_notified": notified}


@sensitive_variables()
def _send_month_wecom(config, period, recipient):
    if not settings.WECOM_NOTIFICATIONS_ENABLED or not valid_configuration(config):
        return
    user_id = WeComBinding.objects.filter(
        corp_id=config.corp_id, employee_id=recipient.employee_id,
        employee__status="ACTIVE", employee__archived_at__isnull=True,
    ).exclude(user_id="").values_list("user_id", flat=True).first()
    if not user_id:
        return
    body = recipient.event.rendered_body
    origin = (config.erp_origin or "").rstrip("/")
    if origin:
        body += f"\n{origin}/payroll?month={period.month}"
    try:
        WeComClient(config).send_text(user_id, body)
    except WeComError as exc:
        logger.warning("考勤月表已发站内消息，企业微信发送未确认：%s", exc.code)


@sensitive_variables()
def send_nightly_attendance_push(user_ids=None, *, month=None, target_date=None):
    if not settings.WECOM_NOTIFICATIONS_ENABLED:
        return {"sent": 0, "skipped_reason": "企业微信通知已停用"}
    config = get_config()
    if not valid_configuration(config):
        raise Conflict("企业微信应用未启用或配置不完整，无法发送考勤日报。")
    wb_cfg = get_workbench_config(config.corp_id)
    if not wb_cfg["nightly_push_enabled"]:
        return {"sent": 0, "skipped_reason": "每晚考勤推送已关闭"}
    recipients = user_ids if user_ids is not None else wb_cfg["nightly_push_user_ids"]
    recipients = [str(u).strip() for u in (recipients or []) if str(u).strip()]
    if not recipients:
        return {"sent": 0, "skipped_reason": "未配置接收人", "preview": build_nightly_report_text(month, target_date)}
    content = build_nightly_report_text(month, target_date)
    client = WeComClient(config)
    sent = []
    failed = []
    for uid in recipients:
        try:
            client.send_text(uid, content)
            sent.append(uid)
        except WeComError as exc:
            failed.append({"user_id": uid, "error": exc.message})
    return {"sent": len(sent), "recipients": sent, "failed": failed, "preview": content}


def export_matrix_xlsx(matrix_data, *, include_salary=False):
    """将当前筛选后的考勤月表导出为行政归档格式 Excel（含应出勤、加班、日扣款、颜色区分与签字栏）。"""
    wb = Workbook()
    ws = wb.active
    month = matrix_data["month"]
    days_in_month = matrix_data["days_in_month"]
    ws.title = f"{month}考勤月表"

    thin = Side(style="thin", color="D9E1EC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    title_font = Font(color="0F172A", bold=True, size=13)
    legend_font = Font(color="475569", size=9)
    header_fill = PatternFill("solid", fgColor="EEF3F9")
    rest_fill = PatternFill("solid", fgColor="E8F5E9")
    abnormal_fill = PatternFill("solid", fgColor="FFF9C4")
    handled_fill = PatternFill("solid", fgColor="FFF3E0")
    warn_font = Font(color="DC2626", bold=True, size=10)
    rest_font = Font(color="15803D", bold=True, size=10)
    normal_font = Font(color="1E293B", size=10)
    header_font = Font(color="0F172A", bold=True, size=10)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=True)

    weekdays = ["一", "二", "三", "四", "五", "六", "日"]
    headers = ["部门", "姓名"]
    y, m = int(month[:4]), int(month[5:7])
    global_rest_dates = set(matrix_data.get("rest_dates") or [])
    for d in range(1, days_in_month + 1):
        dow = date(y, m, d).weekday()
        headers.append(f"{d}日\n周{weekdays[dow]}")
    headers.extend(["总出勤(天)", "应出勤(天)", "总工时(h)", "加班(h)", "日扣款(元)"])
    if include_salary:
        headers.extend(["考勤扣款(天)", "估算工资(元)"])
    headers.append("备注 / 扣款事由")

    total_cols = len(headers)
    # 第 1 行：标题
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    t_cell = ws.cell(row=1, column=1, value=f"{month} 考勤月表")
    t_cell.font = title_font
    t_cell.alignment = center
    ws.row_dimensions[1].height = 24

    # 第 2 行：图例说明
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
    l_cell = ws.cell(
        row=2,
        column=1,
        value="说明：绿色=休息/放假天　黄色=异常考勤待处理　橙色=异常已人工核对/处理（含扣款与凭证以 ERP 为准）",
    )
    l_cell.font = legend_font
    l_cell.alignment = left_align
    ws.row_dimensions[2].height = 18

    # 第 3 行：表头
    ws.append(headers)
    ws.row_dimensions[3].height = 28
    for col_idx in range(1, total_cols + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center
        cell.border = border

    for emp in matrix_data["employees"]:
        emp_rest = set(emp.get("rest_dates") or global_rest_dates)
        req_days = (emp.get("salary") or {}).get("required_days")
        if req_days is None:
            req_days = max(0, days_in_month - len(emp_rest))
        overtime_hours = round(float(emp.get("overtime_hours") or 0), 1)
        daily_fine_total = float(emp.get("daily_fine_total") or 0)

        row_vals = [emp["department_name"] or "—", emp["name"]]
        cell_styles = ["normal", "normal"]  # normal | rest | abnormal | handled
        notes = []

        for d in range(1, days_in_month + 1):
            d_iso = f"{month}-{d:02d}"
            c = emp["cells"].get(d_iso)
            is_r = d_iso in emp_rest or (c is not None and c.get("override_status") == "REST")
            if not c:
                if is_r:
                    row_vals.append("休")
                    cell_styles.append("rest")
                else:
                    row_vals.append("—")
                    cell_styles.append("normal")
                continue

            if c.get("override_status") == "REST" and not (c.get("in_time") or c.get("out_time")):
                txt = "休"
            elif c.get("label") and not (c.get("in_time") or c.get("out_time")):
                txt = c["label"]
            elif is_r and not (c.get("in_time") or c.get("out_time")):
                txt = "休"
            else:
                top = c.get("in_time") or "—"
                bot = c.get("out_time") or "—"
                txt = f"{top}\n{bot}"
                if c.get("label"):
                    txt = f"{c['label']}\n{top}/{bot}"

            fine_amt = float(c.get("fine_amount") or 0)
            if fine_amt > 0:
                txt = f"{txt}\n-¥{fine_amt:g}"
            ov = c.get("override") or {}
            reason = (ov.get("fine_reason") or ov.get("remark") or "").strip()
            if fine_amt > 0 or reason:
                note_part = f"{d}日"
                if fine_amt > 0:
                    note_part += f"扣¥{fine_amt:g}"
                if reason:
                    note_part += f"({reason})"
                notes.append(note_part)

            row_vals.append(txt)
            if c.get("has_override"):
                cell_styles.append("rest" if c.get("override_status") == "REST" else "handled")
            elif c.get("is_abnormal"):
                cell_styles.append("abnormal")
            elif is_r:
                cell_styles.append("rest")
            else:
                cell_styles.append("normal")

        row_vals.extend([emp["attendance_days"], req_days, emp["total_hours"], overtime_hours, daily_fine_total])
        cell_styles.extend(["normal", "normal", "normal", "normal", "abnormal" if daily_fine_total > 0 else "normal"])
        if include_salary:
            sal = emp["salary"]
            row_vals.extend([sal["deduct_days"], sal["final_salary"]])
            cell_styles.extend(["abnormal" if sal["deduct_days"] > 0 else "normal", "normal"])
        row_vals.append("；".join(notes))
        cell_styles.append("normal")

        ws.append(row_vals)
        row_idx = ws.max_row
        ws.row_dimensions[row_idx].height = 28
        for col_idx in range(1, len(row_vals) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, str):
                cell.data_type = "s"  # 姓名、部门、备注等外部文本按原值导出，防止被 Excel 当成公式。
            cell.alignment = left_align if col_idx == total_cols else center
            cell.border = border
            st = cell_styles[col_idx - 1]
            if st == "rest":
                cell.fill = rest_fill
                cell.font = rest_font
            elif st == "handled":
                cell.fill = handled_fill
                cell.font = normal_font
            elif st == "abnormal":
                cell.fill = abnormal_fill
                cell.font = warn_font
            else:
                cell.font = normal_font

    # 底部行政签字栏（制表 / 审核 / 批准）
    sig_row = ws.max_row + 2
    ws.cell(row=sig_row, column=1, value="制表：").font = header_font
    ws.cell(row=sig_row, column=max(6, total_cols // 3), value="审核：").font = header_font
    ws.cell(row=sig_row, column=max(12, (total_cols * 2) // 3), value="批准：").font = header_font
    ws.row_dimensions[sig_row].height = 22

    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 11
    for col_idx in range(3, days_in_month + 3):
        ws.column_dimensions[get_column_letter(col_idx)].width = 8.5
    tail_widths = [10, 10, 10, 9, 10]
    if include_salary:
        tail_widths.extend([11, 13])
    tail_widths.append(24)
    for offset, width in enumerate(tail_widths, start=days_in_month + 3):
        ws.column_dimensions[get_column_letter(offset)].width = width
    ws.freeze_panes = "C4"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
