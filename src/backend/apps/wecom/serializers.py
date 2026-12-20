from urllib.parse import unquote, urlsplit

from rest_framework import serializers


class QRStartSerializer(serializers.Serializer):
    next = serializers.CharField(max_length=2048, default="/", trim_whitespace=False)

    def validate_next(self, value):
        # 回跳只接纳本站业务路径，避免外站跳转及登录/API循环。
        decoded = unquote(value)
        if (not decoded.startswith("/") or decoded.startswith("//") or "\\" in decoded
                or any(ord(character) <= 32 or ord(character) == 127 for character in decoded)):
            raise serializers.ValidationError("回跳地址必须是本站业务页面。")
        # 知识库整页跳转时先分离原始路径，防止编码的 ? 或 # 截断后面的路径检查。
        path = unquote(urlsplit(value).path) if value.startswith("/kb/") else urlsplit(decoded).path.lower()
        if (any(part in {".", ".."} for part in path.split("/"))
                or any(path == prefix or path.startswith(prefix + "/")
                       for prefix in ("/login", "/auth", "/api", "/admin", "/m/login", "/m/auth"))):
            raise serializers.ValidationError("不能回跳到登录、认证或接口地址。")
        return value

    def validate(self, attrs):
        if set(self.initial_data) - {"next"}:
            raise serializers.ValidationError("扫码初始化只接收本站回跳地址。")
        return attrs


class QRChallengeSerializer(serializers.Serializer):
    login_type = serializers.ChoiceField(choices=["CorpApp"])
    appid = serializers.CharField()
    agentid = serializers.CharField()
    redirect_uri = serializers.URLField()
    state = serializers.CharField()
    expires_at = serializers.DateTimeField()


class QRCancelSerializer(serializers.Serializer):
    state = serializers.RegexField(r"^[A-Za-z0-9_-]{43}$", min_length=43, max_length=43, trim_whitespace=False)

    def validate(self, attrs):
        if set(self.initial_data) - {"state"}:
            raise serializers.ValidationError("取消扫码只接收当前登录状态。")
        return attrs


class ConfigWriteSerializer(serializers.Serializer):
    corp_id = serializers.RegexField(r"^[A-Za-z0-9_-]+$", max_length=100, required=False)
    agent_id = serializers.RegexField(r"^[1-9][0-9]{0,29}$", max_length=30, required=False)
    erp_origin = serializers.URLField(max_length=255, required=False)
    enabled = serializers.BooleanField(required=False)
    secret = serializers.CharField(max_length=512, required=False, allow_blank=True, write_only=True, trim_whitespace=True)
    callback_token = serializers.RegexField(r"^[A-Za-z0-9]{1,32}$", required=False, allow_blank=True, write_only=True)
    callback_aes_key = serializers.RegexField(r"^[A-Za-z0-9]{43}$", required=False, allow_blank=True, write_only=True)

    def validate_erp_origin(self, value):
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise serializers.ValidationError("请填写不含路径、账号、查询参数的 HTTPS ERP 站点地址。")
        try:
            port = parsed.port
        except ValueError as exc:
            raise serializers.ValidationError("ERP 站点端口无效。") from exc
        if port not in (None, 443):
            raise serializers.ValidationError("ERP 站点必须使用 HTTPS 默认端口。")
        return f"https://{parsed.hostname.lower()}"


class ConfigSerializer(serializers.Serializer):
    corp_id = serializers.CharField()
    agent_id = serializers.CharField()
    erp_origin = serializers.CharField()
    enabled = serializers.BooleanField()
    has_secret = serializers.BooleanField()
    has_callback_token = serializers.BooleanField()
    has_callback_aes_key = serializers.BooleanField()
    secret = serializers.CharField(allow_blank=True, allow_null=True)
    callback_token = serializers.CharField(allow_blank=True, allow_null=True)
    callback_aes_key = serializers.CharField(allow_blank=True, allow_null=True)
    credential_read_errors = serializers.ListField(child=serializers.ChoiceField(choices=["secret", "callback_token", "callback_aes_key"]))
    encryption_ready = serializers.BooleanField()
    configuration_complete = serializers.BooleanField()
    last_check_status = serializers.ChoiceField(choices=["NOT_CHECKED", "SUCCESS", "FAILED"])
    last_check_message = serializers.CharField()
    last_checked_at = serializers.DateTimeField(allow_null=True)
    login_url = serializers.CharField()
    callback_url = serializers.CharField()
    trusted_domain = serializers.CharField()


class ConfigResponseSerializer(serializers.Serializer):
    data = ConfigSerializer()


class BindingWriteSerializer(serializers.Serializer):
    user_id = serializers.RegexField(r"^[A-Za-z0-9_.@-]{1,64}$", max_length=64)
    employee_id = serializers.UUIDField()
    confirmed = serializers.BooleanField()

    def validate_confirmed(self, value):
        if not value:
            raise serializers.ValidationError("必须确认成员与所选员工为同一人。")
        return value


class BindingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    user_id = serializers.CharField()
    member_name = serializers.CharField()
    employee_id = serializers.UUIDField()
    employee_code = serializers.CharField()
    employee_name = serializers.CharField()
    username = serializers.CharField()
    role_status = serializers.ChoiceField(choices=["waiting", "active", "inactive"])
    source = serializers.ChoiceField(choices=["AUTO", "MANUAL"])
    created_at = serializers.DateTimeField()


class BindingResponseSerializer(serializers.Serializer):
    data = BindingSerializer()


class PageQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)


class BindingQuerySerializer(PageQuerySerializer):
    search = serializers.CharField(max_length=150, allow_blank=True, default="")
    status = serializers.ChoiceField(choices=["", "waiting", "active", "inactive"], default="")


class BindingListSerializer(serializers.Serializer):
    data = BindingSerializer(many=True)
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()


class EmployeeQuerySerializer(serializers.Serializer):
    search = serializers.CharField(max_length=150, allow_blank=True, default="")


class EmployeeOptionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    employee_code = serializers.CharField()
    display_name = serializers.CharField()
    username = serializers.CharField()
    etag = serializers.CharField()


class EmployeeListSerializer(serializers.Serializer):
    data = EmployeeOptionSerializer(many=True)


class AuditSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    occurred_at = serializers.DateTimeField()
    actor_name = serializers.CharField()
    action = serializers.CharField()
    user_id = serializers.CharField()
    employee_name = serializers.CharField()
    result = serializers.CharField()
    message = serializers.CharField()


class AuditListSerializer(serializers.Serializer):
    data = AuditSerializer(many=True)
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
