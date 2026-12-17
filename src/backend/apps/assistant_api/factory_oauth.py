"""只为 Muse 建立未配对的连接。OAuth 成功不授予任何员工数据访问权。"""
import base64
import hashlib
import secrets
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.core.cache import caches
from django.http import HttpResponseRedirect, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, JSONParser
from rest_framework.response import Response

from .factory_access import pending_connection
from .oauth_serializers import AUTH_CODE, MUSE_CALLBACK, Authorization, Exchange, Registration
from .oauth_views import OAuthThrottle, PublicEndpoint

SCOPE = 'factory.connect'
MCP_PATH = '/mcp/factory'


def resource():
    return settings.FACTORY_MCP_ORIGIN + MCP_PATH


@require_GET
def metadata(request):
    issuer = resource()
    return JsonResponse({
        'issuer': issuer, 'authorization_endpoint': issuer + '/oauth/authorize',
        'token_endpoint': issuer + '/oauth/token', 'registration_endpoint': issuer + '/oauth/register',
        'token_endpoint_auth_methods_supported': ['none'], 'code_challenge_methods_supported': ['S256'],
        'scopes_supported': [SCOPE], 'response_types_supported': ['code'], 'grant_types_supported': [AUTH_CODE],
    })


@require_GET
def protected_resource(request):
    return JsonResponse({'resource': resource(), 'authorization_servers': [resource()],
                         'scopes_supported': [SCOPE], 'bearer_methods_supported': ['header']})


class FactoryRegistration(Registration):
    scope = serializers.CharField(default=SCOPE)

    def validate_scope(self, value):
        if SCOPE not in value.split():
            raise serializers.ValidationError('需要厂长连接范围。')
        return SCOPE


class FactoryAuthorization(Authorization):
    scope = serializers.ChoiceField(choices=[SCOPE], default=SCOPE)
    resource = serializers.CharField(default=resource, trim_whitespace=False)


class FactoryExchange(Exchange):
    resource = serializers.CharField(default=resource, trim_whitespace=False)


def client_key(client_id):
    return 'factory-mcp:client:' + client_id


def code_key(code):
    return 'factory-mcp:code:' + hashlib.sha256(code.encode('ascii')).hexdigest()


def valid_client(data):
    return (data['redirect_uri'] == MUSE_CALLBACK and data['resource'] == resource()
            and caches['configuration'].get(client_key(data['client_id'])) == MUSE_CALLBACK)


@extend_schema(exclude=True)
class FactoryRegister(PublicEndpoint):
    parser_classes = (JSONParser,)

    def post(self, request):
        form = FactoryRegistration(data=request.data)
        if not form.is_valid():
            return Response({'error': 'invalid_client_metadata'}, status=400)
        client = str(uuid4())
        caches['configuration'].set(client_key(client), MUSE_CALLBACK, timeout=86400)
        return Response({'client_id': client, **form.validated_data}, status=201)


@never_cache
@require_GET
@sensitive_variables()
def authorize(request):
    throttle = OAuthThrottle()
    if not throttle.allow_request(request, None):
        return JsonResponse({'error': 'temporarily_unavailable'}, status=429)
    form = FactoryAuthorization(data=request.GET)
    if not form.is_valid() or not valid_client(form.validated_data):
        return JsonResponse({'error': 'invalid_request'}, status=400)
    data = form.validated_data
    code = secrets.token_urlsafe(32)
    caches['configuration'].set(code_key(code), (data['client_id'], data['code_challenge']), timeout=300)
    params = {'code': code, 'iss': resource()}
    if 'state' in data:
        params['state'] = data['state']
    response = HttpResponseRedirect(MUSE_CALLBACK + '?' + urlencode(params))
    response['Referrer-Policy'] = 'no-referrer'
    return response


@extend_schema(exclude=True)
class FactoryExchangeView(PublicEndpoint):
    parser_classes = (FormParser,)

    @sensitive_variables()
    def post(self, request):
        form = FactoryExchange(data=request.data)
        if not form.is_valid() or not valid_client(form.validated_data):
            return Response({'error': 'invalid_request'}, status=400)
        data = form.validated_data
        cache = caches['configuration']
        key = code_key(data['code'])
        issued = cache.get(key)
        verifier = hashlib.sha256(data['code_verifier'].encode('ascii')).digest()
        challenge = base64.urlsafe_b64encode(verifier).rstrip(b'=').decode('ascii')
        if (not issued or issued[0] != data['client_id'] or not secrets.compare_digest(issued[1], challenge)
                or not cache.delete(key)):
            return Response({'error': 'invalid_grant'}, status=400)
        return Response({'token_type': 'Bearer', 'access_token': pending_connection(), 'scope': SCOPE})
