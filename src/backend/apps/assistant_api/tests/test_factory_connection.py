import base64
import hashlib
import secrets
from datetime import timedelta
from io import StringIO
from urllib.parse import parse_qs, urlencode, urlsplit

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment
from .mcp_client import FactoryMcpClient
from .test_factory import CACHES
from ..factory_access import invite, pending_connection
from ..factory_oauth import SCOPE
from ..models import AssistantToken
from ..oauth_serializers import MUSE_CALLBACK

ROOT = 'http://127.0.0.1:8080'
MCP = '/mcp/factory'
RESOURCE = ROOT + MCP


def exchange(client, *, retry=False):
    response = client.post(MCP + '/oauth/register', {'redirect_uris': [MUSE_CALLBACK]}, format='json')
    assert response.status_code == 201, response.status_code
    params = {'client_id': response.json()['client_id'], 'redirect_uri': MUSE_CALLBACK, 'resource': RESOURCE}
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    auth = client.get(MCP + '/oauth/authorize', {**params, 'response_type': 'code', 'state': 'abc',
        'code_challenge': challenge, 'code_challenge_method': 'S256', 'scope': SCOPE})
    assert auth.status_code == 302 and auth['Location'].startswith(MUSE_CALLBACK + '?')
    query = parse_qs(urlsplit(auth['Location']).query)
    assert query['state'] == ['abc']
    data = {**params, 'code': query['code'][0], 'grant_type': 'authorization_code', 'code_verifier': verifier}

    def post(**overrides):
        return client.post(MCP + '/oauth/token', urlencode({**data, **overrides}),
                           content_type='application/x-www-form-urlencoded')

    if retry:
        assert post(code_verifier=secrets.token_urlsafe(48)).status_code == 400
        assert post(resource=ROOT + '/mcp/bom-import').status_code == 400
    response = post()
    assert response.status_code == 200 and response.json()['scope'] == SCOPE
    assert post().status_code == 400
    return response.json()['access_token']


@override_settings(CACHES=CACHES, FACTORY_MCP_ORIGIN=ROOT)
class DiscoveryTests(SimpleTestCase):
    def test_metadata_and_pkce_exchange(self):
        client = FactoryMcpClient()
        response = client.rpc('tools/list')
        self.assertEqual(response.status_code, 401)
        metadata = '/.well-known/oauth-protected-resource' + MCP
        self.assertIn(ROOT + metadata, response['WWW-Authenticate'])
        self.assertEqual(client.get(metadata).json()['authorization_servers'], [RESOURCE])
        issuer = client.get('/.well-known/oauth-authorization-server' + MCP).json()
        self.assertEqual(issuer['issuer'], RESOURCE)
        self.assertEqual(issuer['scopes_supported'], [SCOPE])
        self.assertEqual(len(exchange(client, retry=True)), 64)

    def test_rejects_other_callbacks_and_origins(self):
        client = FactoryMcpClient()
        for args in ({'redirect_uris': ['https://not-muse.invalid/callback']},
                     {'redirect_uris': [MUSE_CALLBACK], 'scope': 'work_journals.read'}):
            response = client.post(MCP + '/oauth/register', args, format='json')
            self.assertEqual(response.status_code, 400)
        self.assertEqual(client.rpc('ping', HTTP_ORIGIN='https://not-muse.invalid').status_code, 403)
        self.assertEqual(client.get(MCP + '/oauth/authorize').status_code, 400)


@override_settings(CACHES=CACHES, FACTORY_MCP_ORIGIN=ROOT, MODULE_ACCESS_ENABLED=True)
class FactoryConnectionTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        self.scoped_actor()
        self.employee = self.scope_employee
        self.role = self.grant('production_tasks.view_productiontask').role
        self.client = FactoryMcpClient()
        self.secret = exchange(self.client)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + self.secret)

    def test_discovery_is_restricted_until_single_use_pairing_and_revocation(self):
        tools = self.client.rpc('tools/list').json()['result']['tools']
        self.assertEqual([tool['name'] for tool in tools], ['factory_connect'])
        self.assertEqual(self.client.tool('factory_me')['status'], 403)
        code = invite(self.employee, self.role, can_act=True)
        self.assertEqual(self.client.tool('factory_connect', code=secrets.token_urlsafe(32))['status'], 403)
        result = self.client.tool('factory_connect', code=code)
        self.assertEqual(result['status'], 200)
        self.assertEqual(result['data']['identity']['employee'], self.employee.display_name)
        self.assertIn('overview', result['data']['daily_brief'])
        self.assertEqual(self.client.tool('factory_me')['status'], 200)
        self.assertNotIn('factory_connect', [tool['name'] for tool in self.client.rpc('tools/list').json()['result']['tools']])
        other = FactoryMcpClient()
        other.credentials(HTTP_AUTHORIZATION='Bearer ' + pending_connection())
        self.assertEqual(other.tool('factory_connect', code=code)['status'], 403)
        audit = AuditLog.objects.filter(object_type='FACTORY_MCP')
        self.assertEqual(audit.filter(action='CONNECTED').count(), 1)
        for value in (code, self.secret):
            self.assertNotIn(value, str(list(audit.values())) + str(result))
        call_command('factory_mcp', 'revoke', self.employee.employee_code, stdout=StringIO())
        self.assertEqual(self.client.rpc('tools/list').status_code, 401)

    def test_legacy_token_and_expired_invitation_are_invalid(self):
        secret = secrets.token_urlsafe(48)
        AssistantToken.objects.create(employee=self.employee, role=self.role, purpose=AssistantToken.FACTORY,
                                      digest=hashlib.sha256(secret.encode()).hexdigest())
        other = FactoryMcpClient()
        other.credentials(HTTP_AUTHORIZATION='Bearer ' + secret)
        self.assertEqual(other.rpc('tools/list').status_code, 401)
        code = invite(self.employee, self.role, can_act=False)
        AssistantToken.objects.filter(employee=self.employee).update(issued_at=timezone.now() - timedelta(days=2))
        self.assertEqual(self.client.tool('factory_connect', code=code)['status'], 403)
        code = invite(self.employee, self.role, can_act=False)
        EmployeeRoleAssignment.objects.filter(employee=self.employee).update(effective_to=timezone.now())
        self.assertEqual(self.client.tool('factory_connect', code=code)['status'], 403)
