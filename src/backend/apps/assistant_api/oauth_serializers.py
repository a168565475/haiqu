"""Muse 只开放一种只读授权。回调地址始终按原字符串比较。"""
from rest_framework import serializers


SCOPE = "work_journals.read"
AUTH_CODE = "authorization_code"
ISSUER = "https://erp.cnhitree.com"
JOURNAL_PATH = "/api/assistant/v1/manager/work-journals"
RESOURCE = ISSUER + JOURNAL_PATH
# 本次 Muse 连接器给出的固定 HTTPS 地址。不能从请求参数推断可信域名。
MUSE_CALLBACK = "https://agent.meta.ai/api/hatch/oauth/callback"


class Registration(serializers.Serializer):
    redirect_uris = serializers.ListField(
        child=serializers.CharField(trim_whitespace=False, max_length=1024), min_length=1, max_length=1)
    token_endpoint_auth_method = serializers.ChoiceField(choices=["none"], default="none")
    response_types = serializers.ListField(child=serializers.CharField(trim_whitespace=False), default=["code"])
    grant_types = serializers.ListField(child=serializers.CharField(trim_whitespace=False), default=[AUTH_CODE])
    scope = serializers.CharField(default=SCOPE)

    def validate_redirect_uris(self, values):
        if values != [MUSE_CALLBACK]:
            raise serializers.ValidationError("请使用固定的 HTTPS 回调地址。", code="callback_mismatch")
        return values

    # Muse 注册时会声明多种能力。只协商支持的子集，不能把额外能力带入实际授权。
    def validate_grant_types(self, values):
        if AUTH_CODE not in values:
            raise serializers.ValidationError("需要授权码模式。", code="missing_authorization_code")
        return [AUTH_CODE]

    def validate_response_types(self, values):
        if "code" not in values:
            raise serializers.ValidationError("需要授权码响应。", code="missing_code")
        return ["code"]

    def validate_scope(self, value):
        if SCOPE not in value.split():
            raise serializers.ValidationError("需要工作日报只读范围。", code="missing_work_journals_read")
        return SCOPE


class RegistrationResponse(Registration):
    client_id = serializers.UUIDField()
    client_id_issued_at = serializers.IntegerField()
    response_types = serializers.ListField(child=serializers.ChoiceField(choices=["code"]), min_length=1, max_length=1)
    grant_types = serializers.ListField(child=serializers.ChoiceField(choices=[AUTH_CODE]), min_length=1, max_length=1)
    scope = serializers.ChoiceField(choices=[SCOPE])


class OAuthParameters(serializers.Serializer):
    client_id = serializers.RegexField(r"\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z", trim_whitespace=False)
    redirect_uri = serializers.CharField(max_length=1024, trim_whitespace=False)
    resource = serializers.ChoiceField(choices=[RESOURCE], required=False)

    def validate(self, attrs):
        params = self.initial_data
        if set(params) - set(self.fields) or any(len(params.getlist(key)) != 1 for key in params):
            raise serializers.ValidationError("请求参数重复或不支持。")
        return attrs


class Authorization(OAuthParameters):
    response_type = serializers.ChoiceField(choices=["code"])
    scope = serializers.ChoiceField(choices=[SCOPE])
    code_challenge_method = serializers.ChoiceField(choices=["S256"])
    code_challenge = serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z", trim_whitespace=False)
    state = serializers.RegexField(r"\A[\x20-\x7e]{1,2048}\Z", trim_whitespace=False, required=False)


class Exchange(OAuthParameters):
    grant_type = serializers.ChoiceField(choices=[AUTH_CODE])
    code = serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z", trim_whitespace=False, write_only=True)
    code_verifier = serializers.RegexField(r"\A[A-Za-z0-9._~-]{43,128}\Z", trim_whitespace=False, write_only=True)


class ExchangeResponse(serializers.Serializer):
    access_token = serializers.CharField()
    token_type = serializers.ChoiceField(choices=["Bearer"])
    scope = serializers.ChoiceField(choices=[SCOPE])


class OAuthError(serializers.Serializer):
    error = serializers.CharField()
    error_description = serializers.CharField(required=False)


class BindingAction(serializers.Serializer):
    action = serializers.ChoiceField(choices=["generate", "preauthorize", "revoke"])
    target = serializers.ChoiceField(choices=["test", "manager"])

    def validate(self, attrs):
        data = self.initial_data
        if set(data) != set(self.fields) or any(len(data.getlist(key)) != 1 for key in data):
            raise serializers.ValidationError("请核对操作和绑定员工。")
        if attrs["action"] == "preauthorize" and attrs["target"] != "manager":
            raise serializers.ValidationError("仅正式日报连接可预授权。")
        return attrs
