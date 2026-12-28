"""客户搜索（M5-T7）：搜索渠道、搜索设置、搜索记录。"""
import re
from uuid import uuid4

from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.views.decorators.http import require_GET
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.ai_gateway.money import yuan
from apps.ai_gateway.registry import get_llm_client
from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.auth import active_employee_for
from apps.organizations.models import Employee, EmployeeStatus

from .. import finders, guided, guided_sentence, search, search_options, search_terms, visibility, xfindly
from ..countries import country_code, country_options
from ..guided_options import DIRECTION_BY_CODE, PAINS, SIZES
from ..normalization import normalize_domain
from ..models import (
    ChannelKind, ContactLookup, ContactLookupStatus, LeadGrade, LocalSearchTerm, SearchCandidate, SearchChannel, SearchRun,
    SearchRunStatus, SearchSettings, SearchTermSource, UnfitReason, XfindlyAccount, XfindlyAutoLimit,
)
from .views import PERMISSIONS, choices, outreach_owner_options

MAX_WORDS = 100
DOMAIN_RULE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$")


def _clean_words(values, field, *, max_length=100):
    cleaned = []
    for value in values:
        value = " ".join(str(value).split())
        if not value:
            continue
        if len(value) > max_length:
            raise ValidationError({field: [f"「{value[:20]}…」太长了。"]})
        if value.lower() not in {item.lower() for item in cleaned}:
            cleaned.append(value)
    if len(cleaned) > MAX_WORDS:
        raise ValidationError({field: [f"最多 {MAX_WORDS} 个。"]})
    return cleaned


class GuidedPresetSerializer(serializers.Serializer):
    """一套现成指令。"""
    id = serializers.RegexField(r"^[a-z0-9-]{1,40}$")
    name = serializers.CharField(max_length=20)
    products = serializers.ListField(child=serializers.CharField(max_length=100), min_length=1, max_length=20)
    buyer_types = serializers.ListField(child=serializers.CharField(max_length=100), max_length=20)
    size = serializers.ChoiceField(choices=list(SIZES))
    pains = serializers.ListField(child=serializers.ChoiceField(choices=list(PAINS)), max_length=len(PAINS))
    directions = serializers.ListField(child=serializers.ChoiceField(choices=list(DIRECTION_BY_CODE)), min_length=1,
                                       max_length=len(DIRECTION_BY_CODE))


class SearchSettingsSerializer(serializers.ModelSerializer):
    owner_id = serializers.UUIDField(source="owner_employee_id", allow_null=True, required=False)
    markets = serializers.ListField(child=serializers.CharField(), required=False)
    products = serializers.ListField(child=serializers.CharField(), required=False)
    buyer_types = serializers.ListField(child=serializers.CharField(), required=False)
    exclude_domains = serializers.ListField(child=serializers.CharField(), required=False)
    active_customers = serializers.ListField(child=serializers.CharField(max_length=300), required=False, max_length=2000)
    guided_presets = GuidedPresetSerializer(many=True, required=False)

    class Meta:
        model = SearchSettings
        fields = ["markets", "products", "buyer_types", "exclude_domains", "companies_per_search", "max_markets_per_search",
                  "auto_enabled", "guided_presets",
                  "auto_searches_per_day", "repeat_after_days", "research_daily_limit",
                  "research_auto_enabled", "research_auto_daily_limit", "active_customers", "owner_id", "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_markets(self, value):
        codes = []
        for raw in value:
            code = country_code(raw)
            if not code:
                raise ValidationError(f"国家认不出：{raw}")
            if code not in codes:
                codes.append(code)
        return codes

    def validate_products(self, value):
        return _clean_words(value, "products")

    def validate_buyer_types(self, value):
        return _clean_words(value, "buyer_types")

    def validate_exclude_domains(self, value):
        rules = []
        for raw in value:
            rule = str(raw).strip().lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")
            if not rule:
                continue
            if not DOMAIN_RULE.match(rule):
                raise ValidationError(f"「{raw}」不是域名或名字（例如 decathlon 或 argos.co.uk）。")
            if rule not in rules:
                rules.append(rule)
        if len(rules) > 300:
            raise ValidationError("最多 300 条。")
        return rules

    def validate_active_customers(self, value):
        """在合作客户的网址或域名；存成域名。"""
        domains = []
        for raw in value:
            domain = normalize_domain(raw)
            if not domain:
                raise ValidationError(f"「{raw}」不是网址。")
            if domain not in domains:
                domains.append(domain)
        return domains

    def validate_guided_presets(self, value):
        if not 1 <= len(value) <= 12:
            raise ValidationError("现成指令要留 1～12 套。")
        for field, label in (("id", "编号"), ("name", "名称")):
            if len({item[field] for item in value}) != len(value):
                raise ValidationError(f"现成指令的{label}重复了。")
        return [dict(item) for item in value]

    def update(self, instance, validated_data):
        for field, value in validated_data.items():  # 含嵌套列表（现成指令），直接整份存
            setattr(instance, field, value)
        instance.save()
        return instance

    def validate_owner_id(self, value):
        if value and not Employee.objects.filter(pk=value, status=EmployeeStatus.ACTIVE).exists():
            raise ValidationError("找不到这个员工，或已停用。")
        return value


class SearchChannelSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    automated = serializers.SerializerMethodField()
    state = serializers.SerializerMethodField()
    state_reason = serializers.SerializerMethodField()
    usage = serializers.SerializerMethodField()
    companies = serializers.IntegerField(source="company_total", read_only=True, default=0)
    companies_good = serializers.IntegerField(source="company_good", read_only=True, default=0)
    version = serializers.SerializerMethodField()
    credential_fields = serializers.SerializerMethodField()
    has_credentials = serializers.SerializerMethodField()
    oauth = serializers.SerializerMethodField()
    accounts = serializers.SerializerMethodField()
    auto_limits = serializers.SerializerMethodField()

    class Meta:
        model = SearchChannel
        fields = ["id", "code", "name", "kind", "kind_label", "url", "is_builtin", "is_enabled", "automated", "daily_limit",
                  "monthly_limit", "price_per_1k", "paused_at", "pause_reason", "last_ok_at", "last_error", "state",
                  "state_reason", "usage", "companies", "companies_good", "version", "credential_fields", "has_credentials",
                  "oauth", "accounts", "auto_limits"]

    def to_representation(self, obj):
        return {**super().to_representation(obj), "name": search.channel_title(obj)}

    def get_oauth(self, obj) -> bool:
        return obj.code == xfindly.CHANNEL_CODE

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_accounts(self, obj):
        if obj.code != xfindly.CHANNEL_CODE:
            return []
        rows = XfindlyAccount.objects.select_related("owner_employee", "connected_by_employee").exclude(token_ciphertext="")
        return [xfindly_account_data(row) for row in rows]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_auto_limits(self, obj):
        """核验后自动查：每个业务员每天最多几家、今天查了几家、还有几家排着。"""
        if obj.code != xfindly.CHANNEL_CODE:
            return []
        owners = self.context["owners"] if "owners" in self.context else outreach_owner_options()
        limits = {str(k): v for k, v in XfindlyAutoLimit.objects.values_list("employee_id", "daily_limit")}
        used = {str(k): v for k, v in finders.auto_used_today().items()}
        queued = {str(row["requested_by_employee_id"]): row["n"] for row in
                  ContactLookup.objects.filter(auto=True, status=ContactLookupStatus.QUEUED)
                  .values("requested_by_employee_id").annotate(n=Count("pk"))}
        return [{"employee_id": item["value"], "name": item["label"], "daily_limit": limits.get(item["value"], 0),
                 "used_today": used.get(item["value"], 0), "queued": queued.get(item["value"], 0)}
                for item in owners]

    def _state(self, obj):
        if not hasattr(obj, "_state_cache"):
            obj._usage_cache = search.usage(obj)
            obj._state_cache = search.channel_state(obj, used=obj._usage_cache)
        return obj._state_cache

    def get_automated(self, obj) -> bool:
        return obj.code in search.AUTOMATED or obj.code in finders.FINDERS

    def get_credential_fields(self, obj) -> list[str]:
        return finders.CREDENTIAL_FIELDS.get(obj.code, [])

    def get_has_credentials(self, obj) -> bool:
        return obj.code in finders.FINDERS and finders.has_credentials(obj)

    def get_state(self, obj) -> str:
        return self._state(obj)[0]

    def get_state_reason(self, obj) -> str:
        return self._state(obj)[1]

    @extend_schema_field(serializers.DictField())
    def get_usage(self, obj):
        self._state(obj)
        used = obj._usage_cache
        cost = used["month_cost_usd"]
        return {"today": used["today"], "month": used["month"], "month_cost_usd": str(cost) if cost is not None else None,
                "month_cost_cny": f"{yuan(cost):.4f}" if cost is not None else None,
                "month_credits": used.get("month_credits")}

    def get_version(self, obj) -> str:
        return etag_for_instance(obj)


def xfindly_account_data(row: XfindlyAccount) -> dict:
    from django.utils import timezone

    quota = row.quota or {}
    return {
        "id": str(row.pk), "label": row.label or row.tenant_id, "tenant_id": row.tenant_id,
        "owner_id": str(row.owner_employee_id) if row.owner_employee_id else None,
        "owner_name": row.owner_employee.display_name if row.owner_employee_id else "",
        "connected_by_name": row.connected_by_employee.display_name if row.connected_by_employee_id else "",
        "needs_reauth": row.needs_reauth, "exhausted": bool(row.exhausted_until and row.exhausted_until > timezone.now()),
        "quota": {key: quota.get(key) for key in ("limit", "used", "remaining", "resets_at", "expires_at", "type")},
        "quota_checked_at": row.quota_checked_at, "last_error": row.last_error, "created_at": row.created_at,
        "crm_write": "crm:write" in (row.scopes or []),
    }


class XfindlyAccountUpdateSerializer(serializers.Serializer):
    owner_id = serializers.UUIDField(allow_null=True)


class XfindlyAutoLimitSerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    daily_limit = serializers.IntegerField(min_value=0, max_value=1000)


class ChannelUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(required=False, max_length=100)
    url = serializers.URLField(required=False, allow_blank=True, max_length=500)
    is_enabled = serializers.BooleanField(required=False)
    daily_limit = serializers.IntegerField(required=False, min_value=0, max_value=100000)
    monthly_limit = serializers.IntegerField(required=False, min_value=0, max_value=1000000)
    price_per_1k = serializers.DecimalField(required=False, allow_null=True, max_digits=10, decimal_places=2, min_value=0)
    resume = serializers.BooleanField(required=False)
    credentials = serializers.DictField(child=serializers.CharField(max_length=500, allow_blank=True, trim_whitespace=True),
                                       required=False, write_only=True)


class ChannelCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    kind = serializers.ChoiceField(choices=[ChannelKind.IMPORT, ChannelKind.MANUAL, ChannelKind.EMAIL_FINDER])
    url = serializers.URLField(required=False, allow_blank=True, max_length=500)


class SearchRunSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    trigger_label = serializers.CharField(source="get_trigger_display", read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    direction_label = serializers.SerializerMethodField()
    instruction = serializers.SerializerMethodField()
    cost_cny = serializers.SerializerMethodField()

    class Meta:
        model = SearchRun
        fields = ["id", "kind", "direction_label", "instruction", "seeds", "dimensions", "status", "status_label", "trigger", "trigger_label", "market",
                  "product", "buyer_type", "target_count", "search_terms",
                  "requested_by_name", "created_at", "started_at", "finished_at", "search_calls", "cost_usd", "cost_cny", "counts",
                  "error", "notes"]

    def get_cost_cny(self, obj) -> str | None:
        return None if obj.cost_usd is None else f"{yuan(obj.cost_usd):.4f}"

    def get_requested_by_name(self, obj) -> str:
        return getattr(obj.requested_by_employee, "display_name", "") or ""

    def get_direction_label(self, obj) -> str:
        return search.direction_label(obj)

    def get_instruction(self, obj) -> str:
        return (obj.brief or {}).get("text", "")


class SearchCandidateSerializer(serializers.ModelSerializer):
    result_label = serializers.CharField(source="get_result_display", read_only=True)
    company_grade = serializers.SerializerMethodField()
    company_unfit = serializers.SerializerMethodField()

    class Meta:
        model = SearchCandidate
        fields = ["id", "name", "website", "domain", "country_code", "company_type", "products", "public_email", "reason", "proof",
                  "result", "result_label", "company_id", "company_grade", "company_unfit"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        visible = self.context.get("visible_company_ids")
        if visible is not None and instance.company_id and instance.company_id not in visible:
            # 别人负责的公司：只说已有，不给链接和分级
            data.update(company_id=None, company_grade="", company_unfit="", result_label="已有，归其他人负责")
        return data

    def get_company_grade(self, obj) -> str:
        return obj.company.get_grade_display() if obj.company_id and obj.company.grade else ""

    def get_company_unfit(self, obj) -> str:
        """标了不合适的原因；没标的为空。"""
        return obj.company.get_unfit_reason_display() if obj.company_id else ""


class SearchRunDetailSerializer(SearchRunSerializer):
    candidates = SearchCandidateSerializer(many=True, read_only=True)

    class Meta(SearchRunSerializer.Meta):
        fields = SearchRunSerializer.Meta.fields + ["candidates"]


class SearchRunCreateSerializer(serializers.Serializer):
    markets = serializers.ListField(child=serializers.CharField(max_length=60), min_length=1, max_length=20)
    products = serializers.ListField(child=serializers.CharField(max_length=100), min_length=1, max_length=MAX_WORDS)
    buyer_types = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=MAX_WORDS)
    count = serializers.IntegerField(required=False, min_value=1, max_value=30)


class GuidedSearchSerializer(serializers.Serializer):
    preset = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    markets = serializers.ListField(child=serializers.CharField(max_length=60), min_length=1, max_length=20)
    products = serializers.ListField(child=serializers.CharField(max_length=100), min_length=1, max_length=MAX_WORDS)
    buyer_types = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=MAX_WORDS, default=list)
    size = serializers.ChoiceField(choices=list(SIZES), default="ANY")
    pains = serializers.ListField(child=serializers.ChoiceField(choices=list(PAINS)), required=False, default=list)
    directions = serializers.ListField(child=serializers.ChoiceField(choices=list(DIRECTION_BY_CODE)), min_length=1)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    count = serializers.IntegerField(min_value=1, max_value=guided.MAX_PER_COUNTRY)


class GuidedSentenceSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=guided_sentence.TEXT_MAX)


class TermsQuerySerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=list(search_terms.LANGUAGES))


class TermUpdateSerializer(TermsQuerySerializer):
    english = serializers.CharField(max_length=100)
    terms = serializers.ListField(child=serializers.CharField(max_length=search_terms.MAX_TERM_LENGTH), max_length=5)


class LookalikeCreateSerializer(serializers.Serializer):
    seed_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=search.MAX_SEEDS)
    market = serializers.CharField(max_length=60, required=False, allow_blank=True)
    dimensions = serializers.ListField(child=serializers.ChoiceField(choices=list(search.LOOKALIKE_DIMENSIONS)),
                                       required=False)


class SearchViewSet(viewsets.GenericViewSet):
    """客户搜索：渠道（启用、上限、测试、暂停 / 恢复）、搜索设置、手动搜索、搜索记录。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_searchsettings",
        "retrieve_run": "outreach.view_searchsettings",
        "download_run": "outreach.view_searchsettings",
        "create_lookalike": "outreach.add_searchrun",
        "update_settings": "outreach.change_searchsettings",
        "create_channel": "outreach.change_searchsettings",
        "update_channel": "outreach.change_searchsettings",
        "delete_channel": "outreach.change_searchsettings",
        "test_channel": "outreach.change_searchsettings",
        "create_run": "outreach.add_searchrun",
        "create_guided": "outreach.add_searchrun",
        "guided_sentence": "outreach.add_searchrun",
        "terms": "outreach.view_searchsettings",
        "update_term": "outreach.change_searchsettings",
        "fill_terms": "outreach.change_searchsettings",
        "xfindly_connect": "outreach.change_searchsettings",
        "xfindly_account": "outreach.change_searchsettings",
        "xfindly_refresh": "outreach.change_searchsettings",
        "xfindly_auto_limit": "outreach.change_searchsettings",
    }
    queryset = SearchSettings.objects.none()
    serializer_class = SearchSettingsSerializer

    def _channels(self):
        return SearchChannel.objects.annotate(
            company_total=Count("companies", filter=Q(companies__archived_at__isnull=True), distinct=True),
            company_good=Count("companies", filter=Q(companies__archived_at__isnull=True,
                                                     companies__grade__in=[LeadGrade.A, LeadGrade.B]), distinct=True),
        ).order_by("sort_order", "name")

    def _page(self):
        config = SearchSettings.load()
        runs = visibility.search_runs(SearchRun.objects.select_related("requested_by_employee"), self.request)[:50]
        owners = outreach_owner_options()
        data = {
            "settings": SearchSettingsSerializer(config).data,
            "channels": SearchChannelSerializer(self._channels(), many=True, context={"owners": owners}).data,
            "runs": SearchRunSerializer(runs, many=True).data,
            "next_auto": dict(zip(["market", "product", "buyer_type"], search.next_combo(config) or ())),
            "options": {"kinds": choices(ChannelKind), "owners": owners,
                        "run_statuses": choices(SearchRunStatus),
                        "lookalike_dimensions": [{"value": key, "label": label}
                                                 for key, (label, _) in search.LOOKALIKE_DIMENSIONS.items()],
                        "lookalike_default": search.DEFAULT_DIMENSIONS,
                        "unfit_reasons": choices(UnfitReason),
                        "countries": country_options(),
                        "products": search_options.options(search_options.PRODUCTS),
                        "buyer_types": search_options.options(search_options.BUYER_TYPES)},
            "guided": guided.page_options(self.request.employee),
        }
        response = Response({"data": data})
        response["ETag"] = etag_for_instance(config)
        return response

    def _channel(self, channel_id):
        channel = SearchChannel.objects.filter(pk=channel_id).first()
        if channel is None:
            raise NotFound()
        return channel

    def list(self, request):
        return self._page()

    @extend_schema(request=SearchSettingsSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        config = SearchSettings.load()
        require_matching_etag(request, config)
        serializer = SearchSettingsSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        serializer.save(updated_by_employee=request.employee)
        return self._page()

    @extend_schema(request=ChannelCreateSerializer)
    @action(detail=False, methods=["post"], url_path="channels")
    def create_channel(self, request):
        serializer = ChannelCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if SearchChannel.objects.filter(name=data["name"].strip()).exists():
            raise ValidationError({"name": ["已经有同名的渠道。"]})
        SearchChannel.objects.create(code=f"custom-{uuid4().hex[:10]}", name=data["name"].strip(), kind=data["kind"],
                                     url=data.get("url", ""), is_enabled=True, sort_order=200)
        response = self._page()
        response.status_code = status.HTTP_201_CREATED
        return response

    @extend_schema(request=ChannelUpdateSerializer)
    @action(detail=False, methods=["patch", "delete"], url_path=r"channels/(?P<channel_id>[0-9a-fA-F-]{36})")
    def update_channel(self, request, channel_id=None):
        if request.method == "DELETE":
            return self.delete_channel(request, channel_id)
        channel = self._channel(channel_id)
        require_matching_etag(request, channel)
        serializer = ChannelUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if not data and "credentials" not in request.data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        if "name" in data and channel.is_builtin:
            raise ValidationError({"name": ["内置渠道不能改名。"]})
        if channel.code in search.AUTOMATED and "url" in data:
            raise ValidationError({"url": ["自动渠道的网址不能改。"]})
        credentials = data.pop("credentials", None)
        if credentials is not None and channel.code not in finders.FINDERS:
            raise ValidationError({"credentials": ["这个渠道不用填密钥。"]})
        if data.get("is_enabled") and channel.code in finders.FINDERS and credentials is None \
                and not finders.has_credentials(channel):
            raise ValidationError({"is_enabled": ["还不能启用：先连接 XFindly 账号。" if channel.code == xfindly.CHANNEL_CODE
                                                  else "还不能启用：先填 API 密钥。"]})
        if data.get("is_enabled") and channel.code in search.AUTOMATED:
            ready, reason = search._ai_ready()
            if not ready:
                raise ValidationError({"is_enabled": [f"还不能启用：{reason}。"]})
        with transaction.atomic():
            channel = SearchChannel.objects.select_for_update().get(pk=channel.pk)
            if data.pop("resume", False):
                channel.paused_at, channel.pause_reason = None, ""
            if credentials is not None:
                finders.set_credentials(channel, credentials)
                if not data and not channel.is_enabled:
                    channel.is_enabled = True
            for field, value in data.items():
                setattr(channel, field, value.strip() if isinstance(value, str) else value)
            channel.save()
        return self._page()

    def delete_channel(self, request, channel_id=None):
        channel = self._channel(channel_id)
        if channel.is_builtin:
            raise ValidationError({"detail": ["内置渠道不能删，可以停用。"]})
        if channel.companies.exists() or channel.runs.exists():
            raise ValidationError({"detail": ["已经有公司来自这个渠道，只能停用。"]})
        channel.delete()
        return self._page()

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path=r"channels/(?P<channel_id>[0-9a-fA-F-]{36})/test")
    def test_channel(self, request, channel_id=None):
        ok, message = search.test_channel(self._channel(channel_id))
        return Response({"ok": ok, "message": message[:500]})

    # ── XFindly 账号 ──

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="xfindly/connect")
    def xfindly_connect(self, request):
        """开始连接一个 XFindly 账号：返回 XFindly 的授权页地址，前端跳过去。"""
        try:
            url = xfindly.start_connect(request.session)
        except xfindly.XfindlyError as exc:
            raise ValidationError({"detail": [str(exc)]}) from exc
        return Response({"url": url})

    def _xfindly_account(self, account_id):
        account = XfindlyAccount.objects.filter(pk=account_id).first()
        if account is None:
            raise NotFound()
        return account

    @extend_schema(request=XfindlyAccountUpdateSerializer)
    @action(detail=False, methods=["patch", "delete"], url_path=r"xfindly/accounts/(?P<account_id>[0-9a-fA-F-]{36})")
    def xfindly_account(self, request, account_id=None):
        """指定给哪个业务员用（不指定 = 公用）；DELETE 断开这个账号。"""
        account = self._xfindly_account(account_id)
        if request.method == "DELETE":
            xfindly.disconnect(account)
            return self._page()
        serializer = XfindlyAccountUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        owner_id = serializer.validated_data["owner_id"]
        owner = None
        if owner_id:
            owner = Employee.objects.filter(pk=owner_id, status=EmployeeStatus.ACTIVE).first()
            if owner is None:
                raise ValidationError({"owner_id": ["找不到这个员工，或已停用。"]})
        XfindlyAccount.objects.filter(pk=account.pk).update(owner_employee=owner)
        return self._page()

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path=r"xfindly/accounts/(?P<account_id>[0-9a-fA-F-]{36})/refresh")
    def xfindly_refresh(self, request, account_id=None):
        """查这个账号的剩余额度（不扣额度）。"""
        account = self._xfindly_account(account_id)
        try:
            xfindly.refresh_quota(account)
        except xfindly.XfindlyError as exc:
            XfindlyAccount.objects.filter(pk=account.pk).update(last_error=str(exc)[:300])
            raise ValidationError({"detail": [str(exc)]}) from exc
        return self._page()

    @extend_schema(request=XfindlyAutoLimitSerializer)
    @action(detail=False, methods=["patch"], url_path="xfindly/auto-limits")
    def xfindly_auto_limit(self, request):
        """核验后自动查 XFindly：设某个业务员每天最多自动查几家（0 = 不自动查）。"""
        serializer = XfindlyAutoLimitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        employee = Employee.objects.filter(pk=data["employee_id"], status=EmployeeStatus.ACTIVE).first()
        if employee is None:
            raise ValidationError({"employee_id": ["找不到这个员工，或已停用。"]})
        XfindlyAutoLimit.objects.update_or_create(employee=employee, defaults={"daily_limit": data["daily_limit"]})
        return self._page()

    # ── 搜索词对照表 ──

    def _terms(self, language):
        """搜索设置里的品类、买家类型（按设置顺序），再加上对照表里另外存过的词。"""
        config = SearchSettings.load()
        words = search_terms.split_words(", ".join(config.products + config.buyer_types))
        known = {search_terms.key(word) for word in words}
        words += [row.english for row in LocalSearchTerm.objects.filter(language=language).exclude(english_key__in=known)]
        labels = dict(SearchTermSource.choices) | {"KB": "知识库"}
        rows = [{"english": word, "terms": terms, "source": source, "source_label": labels.get(source, "")}
                for word, (terms, source) in search_terms.lookup(language, words).items()]
        return Response({"data": {"language": language, "languages": search_terms.language_options(), "rows": rows}})

    @extend_schema(parameters=[TermsQuerySerializer])
    @action(detail=False, methods=["get"], url_path="terms")
    def terms(self, request):
        query = TermsQuerySerializer(data={"language": request.query_params.get("language") or "de"})
        query.is_valid(raise_exception=True)
        return self._terms(query.validated_data["language"])

    @extend_schema(request=TermUpdateSerializer)
    @action(detail=False, methods=["patch"], url_path="terms/word")
    def update_term(self, request):
        """人工改一个词的当地说法（改过的 AI 不再覆盖；清空 = 这个词只用英文搜）。"""
        serializer = TermUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        english = " ".join(data["english"].split())
        if not english:
            raise ValidationError({"english": ["请填英文词。"]})
        LocalSearchTerm.objects.update_or_create(
            language=data["language"], english_key=english.lower(),
            defaults={"english": english, "terms": search_terms.clean_terms(data["terms"]), "source": SearchTermSource.MANUAL,
                      "updated_by_employee": request.employee})
        return self._terms(data["language"])

    @extend_schema(request=TermsQuerySerializer)
    @action(detail=False, methods=["post"], url_path="terms/fill")
    def fill_terms(self, request):
        """让 AI 把搜索设置里还没有当地说法的词一次翻好（已有的不动）。"""
        serializer = TermsQuerySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        language = serializer.validated_data["language"]
        config = SearchSettings.load()
        words = search_terms.split_words(", ".join(config.products + config.buyer_types))
        missing = [word for word, (_terms, source) in search_terms.lookup(language, words).items() if not source]
        if missing:
            try:
                llm = get_llm_client()
            except Exception as exc:  # noqa: BLE001
                raise ValidationError({"detail": [f"现在连不上 AI：{exc}"]}) from exc
            search_terms.ensure(language, missing, llm, employee=request.employee)
        return self._terms(language)

    @extend_schema(request=SearchRunCreateSerializer)
    @action(detail=False, methods=["post"], url_path="runs")
    def create_run(self, request):
        """每选一个国家排一次搜索；返回排上的几次。"""
        serializer = SearchRunCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        self._check_queue(request, adding=len({country_code(m) or m for m in data["markets"]}))
        runs = search.queue_searches(markets=data["markets"], products=data["products"], buyer_types=data.get("buyer_types", []),
                                     count=data.get("count"), employee=request.employee)
        return Response({"data": SearchRunSerializer(runs, many=True).data}, status=status.HTTP_201_CREATED)

    @extend_schema(request=GuidedSearchSerializer)
    @action(detail=False, methods=["post"], url_path="guided")
    def create_guided(self, request):
        """指令搜索：一条指令按「国家 × 方向」排成几次；返回排上的几次。"""
        serializer = GuidedSearchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        runs = guided.start(**serializer.validated_data, employee=request.employee)
        return Response({"data": SearchRunSerializer(runs, many=True).data}, status=status.HTTP_201_CREATED)

    @extend_schema(request=GuidedSentenceSerializer)
    @action(detail=False, methods=["post"], url_path="guided/sentence")
    def guided_sentence(self, request):
        """「自己写一句」：认成表单上的选项，填回去由业务员确认，不开始搜。"""
        serializer = GuidedSentenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({"data": guided_sentence.parse(serializer.validated_data["text"])})

    QUEUE_LIMIT = 20

    def _waiting(self, request) -> int:
        return SearchRun.objects.filter(status__in=search.OPEN_STATUSES, requested_by_employee=request.employee).count()

    def _check_queue(self, request, adding=1):
        waiting = self._waiting(request)
        if waiting + adding > self.QUEUE_LIMIT:
            raise ValidationError({"detail": [f"你已经有 {waiting} 次搜索在排队，最多 {self.QUEUE_LIMIT} 次，等搜完再加。"]})

    @extend_schema(request=LookalikeCreateSerializer)
    @action(detail=False, methods=["post"], url_path="lookalike")
    def create_lookalike(self, request):
        serializer = LookalikeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        self._check_queue(request)
        seed_ids = visibility.visible_company_ids(request, data["seed_ids"])
        if len(seed_ids) != len(set(data["seed_ids"])):
            raise NotFound("没有这家公司。")
        run = search.queue_lookalike(seed_ids=data["seed_ids"], market=data.get("market", ""),
                                     dimensions=data.get("dimensions"), employee=request.employee)
        return Response({"data": SearchRunSerializer(run).data}, status=status.HTTP_201_CREATED)

    @extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): bytes})
    @action(detail=False, methods=["get"], url_path=r"runs/(?P<run_id>[0-9a-fA-F-]{36})/download")
    def download_run(self, request, run_id=None):
        run = visibility.search_runs(SearchRun.objects.filter(pk=run_id), request).first()
        if run is None:
            raise NotFound()
        visible = visibility.visible_company_ids(request, run.candidates.values_list("company_id", flat=True))
        response = HttpResponse(search.export_run(run, visible_company_ids=visible),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        name = f"搜索结果 {search.run_title(run)} {run.created_at:%Y-%m-%d}.xlsx"[:150]
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
        return response

    @action(detail=False, methods=["get"], url_path=r"runs/(?P<run_id>[0-9a-fA-F-]{36})")
    def retrieve_run(self, request, run_id=None):
        run = visibility.search_runs(SearchRun.objects.select_related("requested_by_employee")
                                     .prefetch_related("candidates__company").filter(pk=run_id), request).first()
        if run is None:
            raise NotFound()
        visible = visibility.visible_company_ids(request, [c.company_id for c in run.candidates.all()])
        return Response({"data": SearchRunDetailSerializer(run, context={"visible_company_ids": visible}).data})


@require_GET
@login_required(login_url="/login")
def xfindly_callback_view(request):
    """XFindly 授权完跳回来：换令牌、存账号，再回到「全球猎手」页面（带上结果）。"""
    base = settings.OUTREACH_PUBLIC_BASE_URL.rstrip("/") + "/outreach/search"
    if not request.user.has_perm("outreach.change_searchsettings"):
        return HttpResponseRedirect(f"{base}?xfindly=error&reason={quote('没有修改渠道的权限。')}")
    try:
        account = xfindly.finish_connect(request.session, request.GET, employee=active_employee_for(request.user))
    except xfindly.XfindlyError as exc:
        return HttpResponseRedirect(f"{base}?xfindly=error&reason={quote(str(exc)[:200])}")
    return HttpResponseRedirect(f"{base}?xfindly=ok&account={quote(account.label or account.tenant_id)}")
