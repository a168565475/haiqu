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
    response_types = serializers.ListField(child=serializers.ChoiceField(choices=["code"]),
                                           min_length=1, max_length=1, default=["code"])
    grant_types = serializers.ListField(child=serializers.ChoiceField(choices=[AUTH_CODE]),
                                        min_length=1, max_length=1, default=[AUTH_CODE])
    scope = serializers.ChoiceField(choices=[SCOPE], default=SCOPE)

    def validate_redirect_uris(self, values):
        if values != [MUSE_CALLBACK]:
            raise serializers.ValidationError("请使用固定的 HTTPS 回调地址。")
        return values


class RegistrationResponse(Registration):
    client_id = serializers.UUIDField()
    client_id_issued_at = serializers.IntegerField()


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
