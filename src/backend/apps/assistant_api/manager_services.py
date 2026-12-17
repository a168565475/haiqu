from datetime import timedelta
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.wecom.client import WeComError
from apps.wecom.journal_client import WorkJournalClient
from apps.wecom.journal_report import fingerprint, read_report_day
from apps.wecom.journal_selectors import saved_day
from apps.wecom.journal_services import require_journal_access
from apps.wecom.journal_views import JournalReadFailure, JournalUnavailable
from apps.wecom.models import WeComConfig, WeComJournalDay, WeComJournalPolicy
from apps.wecom.selectors import config_etag, get_config

from .authentication import JournalBearerAuthentication
from .manager_serializers import JournalTemplatePolicy
from .models import MuseJournalGrant


FRESH_FOR = timedelta(minutes=10)


def require_manager_access(request, token):
    # 仅认证器已核对当前测试绑定、员工与管理员身份的 OAuth 授权可走测试分支。
    if isinstance(token, MuseJournalGrant) and token.binding.testing:
        return
    require_journal_access(request)


def configured_templates(config, *, lock=False):
    if not config.enabled or not config.secret_ciphertext:
        raise JournalUnavailable()
    policies = WeComJournalPolicy.objects
    if lock:
        policies = policies.select_for_update()
    policy = policies.filter(corp_id=config.corp_id, agent_id=config.agent_id).first()
    if not policy or not policy.templates or not isinstance(policy.templates, list):
        raise JournalUnavailable("尚未为该企业微信应用配置工作日报模板。")
    result = {}
    for template in policy.templates:
        form = JournalTemplatePolicy(data=template)
        if not form.is_valid() or form.validated_data["template_id"] in result:
            raise JournalUnavailable("工作日报模板配置不完整或重复，请联系管理员。")
        result[form.validated_data["template_id"]] = form.validated_data
    return list(result.values())


def report_snapshot(config, date, version):
    saved = saved_day(config, date, kind=WeComJournalDay.REPORT)
    if saved and saved.summary and saved.summary.get("version") == version:
        return saved
    return None


def fresh(saved):
    return saved is not None and timedelta(0) <= timezone.now() - saved.updated_at < FRESH_FOR


@sensitive_variables()
def response_data(saved, *, stale=False):
    warnings = list(saved.summary["warnings"])
    if stale:
        warnings.insert(0, "企业微信刷新失败，已返回上次保存的完整快照，请勿按此结果判断新交或撤回。")
    return {"date": saved.report_date, "saved_at": saved.updated_at, "stale": stale,
            "summary": saved.summary["summary"], "templates": saved.records}, warnings


@sensitive_variables()
def manager_journals(request, date, *, refresh_auth=None):
    config = get_config()
    templates = configured_templates(config)
    version = fingerprint(templates)
    saved = report_snapshot(config, date, version)
    if fresh(saved):
        return response_data(saved)

    # 不在外部请求期间持有数据库锁。上游任何一页或必要统计失败，都不能覆盖原完整结果。
    try:
        refreshed = read_report_day(WorkJournalClient(config), date, templates)
    except WeComError:
        refreshed = None

    with transaction.atomic():
        if refresh_auth is None:
            user, token = JournalBearerAuthentication().authenticate(request)
        else:
            user, token = refresh_auth()
        require_manager_access(SimpleNamespace(user=user, employee=token.employee), token)
        locked = WeComConfig.objects.select_for_update().filter(pk=config.pk).first()
        if (not locked or config_etag(locked) != config_etag(config)
                or configured_templates(locked, lock=True) != templates):
            raise JournalUnavailable("日报模板或企业微信配置已变化，请重试。")
        latest = report_snapshot(locked, date, version)
        if fresh(latest):
            return response_data(latest)
        if refreshed is None:
            if latest is None:
                raise JournalReadFailure("企业微信读取失败，所查日期没有可用的完整快照。")
            return response_data(latest, stale=True)
        records, info = refreshed
        saved, _ = WeComJournalDay.objects.update_or_create(
            corp_id=locked.corp_id, agent_id=locked.agent_id, report_date=date, kind=WeComJournalDay.REPORT,
            defaults={"records": records, "summary": {**info, "version": version}},
        )
        return response_data(saved)
