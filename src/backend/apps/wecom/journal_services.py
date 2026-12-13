"""工作日志按企微应用和提交日保存。上游读取不占用数据库行锁。"""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.db import transaction
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import PreconditionFailed
from apps.core.auth import active_employee_for
from .journal_client import WorkJournalClient
from .journal_selectors import day_etag, journal_page, saved_day
from .models import WeComConfig, WeComJournalDay
from .services import require_etag


def require_journal_access(request):
    if not has_permission(request, "wecom.view_workjournal"):
        raise PermissionDenied("当前账号没有查看工作日志的权限。")


@sensitive_variables()
def read_day(client, date, *, include_user_ids=False):
    """读完所有页并按单号去重。需要跨模板按人员统计时保留内部 userid。"""
    records = {}
    cursor = 0
    while cursor is not None:
        if include_user_ids:
            rows, cursor = client.records(date, cursor)
        else:
            page = journal_page(client, date, cursor)
            rows, cursor = page["data"], page["next_cursor"]
        records.update((row["id"], row) for row in rows)
    return sorted(records.values(), key=lambda row: row["submitted_at"], reverse=True)


@sensitive_variables()
def refresh_day(request, config, date):
    expected = request.headers.get("If-Match")
    require_etag(expected, day_etag(config, date, saved_day(config, date)))
    ordered = read_day(WorkJournalClient(config), date)

    with transaction.atomic():
        # 同一天第一次读取尚无记录可锁。用应用配置行串行化最终提交，再核对版本和当前岗位。
        locked = WeComConfig.objects.select_for_update().filter(pk=config.pk).first()
        if not locked or not locked.enabled or not locked.secret_ciphertext:
            raise PreconditionFailed("企业微信配置已变化，请重新读取。")
        user = get_user_model().objects.filter(pk=request.user.pk).first()
        employee = active_employee_for(user)
        if not employee:
            raise PermissionDenied("当前员工账号已失效。")
        require_journal_access(SimpleNamespace(user=user, employee=employee))
        require_etag(expected, day_etag(locked, date, saved_day(locked, date)))
        day, _ = WeComJournalDay.objects.update_or_create(
            corp_id=locked.corp_id, agent_id=locked.agent_id, report_date=date, kind=WeComJournalDay.SUBMISSION,
            defaults={"records": ordered},
        )
        return day
