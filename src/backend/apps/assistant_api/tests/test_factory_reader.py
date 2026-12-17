"""经管理命令、OAuth 和 MCP 实际请求核对同一员工的两条独立连接。"""
import re
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from ..models import ACT, READ, AssistantToken, FactoryMcpReader
from .mcp_client import FactoryMcpClient
from .test_factory import CACHES
from .test_factory_connection import ROOT, exchange


@override_settings(
    CACHES={name: {**cache, 'LOCATION': 'reader-' + name} for name, cache in CACHES.items()},
    FACTORY_MCP_ORIGIN=ROOT, MODULE_ACCESS_ENABLED=True, ASSISTANT_FACTORY_WRITE_OPERATIONS={'*'},
)
class FactoryReaderTests(APITestCase):
    def setUp(self):
        self.employee = Employee.objects.create(
            user=get_user_model().objects.create_user('reader-manager'),
            employee_code='READER-MANAGER', display_name='试验厂长',
        )
        self.role, _ = RoleProfile.objects.get_or_create(role_code='FACTORY_MANAGER', defaults={
            'display_name': '厂长', 'auth_group': Group.objects.create(name='reader-manager')})
        self.assignment = EmployeeRoleAssignment.objects.create(
            role_profile=self.role, employee=self.employee, effective_from=timezone.now() - timedelta(days=1))
        for app, code in [('production_tasks', 'view_productiontask'), ('outsourcing', 'add_outsourcingorder')]:
            permission = Permission.objects.get(content_type__app_label=app, codename=code)
            self.role.auth_group.permissions.add(permission)
            RoleActionGrant.objects.get_or_create(role=self.role, permission=permission, scope='MODULE')

    def command(self, action, *options):
        output = StringIO()
        call_command('factory_mcp', action, self.employee.employee_code, *options, stdout=output)
        return output.getvalue().strip()

    def invite(self, *options):
        prompt = self.command('invite', *options)
        if '--reader' in options:
            self.assertTrue('嗨趣 ERP 厂长' in prompt and '只读' in prompt)
        match = re.search(r'code 为 ([A-Za-z0-9_-]{43}) ', prompt)
        self.assertIsNotNone(match, '指令中缺少一次性配对码。')
        return match.group(1)

    def connect(self, code, *, status=200):
        client = FactoryMcpClient()
        secret = exchange(client)
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + secret)
        self.assertEqual([t['name'] for t in client.rpc('tools/list').json()['result']['tools']], ['factory_connect'])
        reply = client.tool('factory_connect', code=code)
        self.assertEqual(reply['status'], status)
        if status == 200:
            self.assertEqual(reply['data']['identity']['employee'], self.employee.display_name)
            self.assertIn('overview', reply['data']['daily_brief'])
        audit = list(AuditLog.objects.filter(object_id=self.employee.pk).values())
        self.assertTrue(all(value not in str((audit, reply)) for value in (secret, code)))
        return client

    def primary(self):
        return AssistantToken.objects.filter(employee=self.employee, purpose=AssistantToken.FACTORY).values().get()

    def test_reader_is_single_use_read_only_and_does_not_replace_the_original(self):
        original = self.connect(self.invite('--can-act'))
        saved = self.primary()
        self.assertIn('未连接', self.command('status', '--reader'))
        code = self.invite('--reader')
        self.assertIn('待首次配对', self.command('status', '--reader'))
        with self.assertRaises(CommandError):
            self.command('invite', '--reader')
        reader = self.connect(code)
        self.connect(code, status=403)
        self.assertIn('已配对', self.command('status', '--reader'))
        self.assertIn('已配对', self.command('status'))
        row = FactoryMcpReader.objects.get(employee=self.employee)
        self.assertFalse(row.can_act)
        self.assertEqual(row.scopes, [READ])
        self.assertEqual(row.role, self.role)
        self.assertTrue(row.digest != code and row.digest != saved['digest'])
        self.assertEqual(reader.tool('factory_me')['data']['scopes'], [READ])
        self.assertEqual(original.tool('factory_me')['data']['scopes'], [READ, ACT])
        self.assertEqual(reader.tool('factory_daily_brief')['status'], 200)
        tools = reader.rpc('tools/list').json()['result']['tools']
        self.assertTrue({'factory_me', 'factory_daily_brief', 'factory_overview'} <= {t['name'] for t in tools})
        self.assertTrue(all(t['annotations']['readOnlyHint'] for t in tools))
        self.assertIn('factory_tube_create', [t['name'] for t in original.rpc('tools/list').json()['result']['tools']])
        for name in ('factory_tube_create', 'factory_ack', 'factory_task_submit'):
            for phase in ('preview', 'execute'):
                self.assertEqual(reader.tool(name, phase=phase)['status'], 403)
        self.assertEqual(self.primary(), saved)

    def test_rotating_or_revoking_reader_only_invalidates_reader(self):
        original = self.connect(self.invite('--can-act'))
        saved = self.primary()
        first = self.connect(self.invite('--reader'))
        with self.assertRaises(CommandError):
            self.command('invite', '--reader')
        self.assertEqual(first.tool('factory_me')['status'], 200)
        new_code = self.invite('--reader', '--rotate')
        self.assertEqual(first.rpc('tools/list').status_code, 401)
        second = self.connect(new_code)
        self.command('revoke', '--reader')
        self.assertIn('未连接', self.command('status', '--reader'))
        self.assertEqual(second.rpc('tools/list').status_code, 401)
        self.assertEqual(original.tool('factory_me')['data']['scopes'], [READ, ACT])
        self.assertEqual(self.primary(), saved)

    def test_revoking_primary_preserves_reader(self):
        original = self.connect(self.invite('--can-act'))
        reader = self.connect(self.invite('--reader'))
        saved = FactoryMcpReader.objects.values().get(employee=self.employee)
        self.command('revoke')
        self.assertEqual(original.rpc('tools/list').status_code, 401)
        self.assertEqual(reader.tool('factory_me')['data']['scopes'], [READ])
        self.assertEqual(FactoryMcpReader.objects.values().get(employee=self.employee), saved)

    def test_reader_rejects_action_flag_and_other_role_even_with_personal_plan_permission(self):
        other = RoleProfile.objects.create(role_code='READER_OTHER', display_name='中台',
                                           auth_group=Group.objects.create(name='reader-other'))
        EmployeeRoleAssignment.objects.create(employee=self.employee, role_profile=other, effective_from=timezone.now())
        self.employee.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='assistant_api', codename='create_powder_coating_plan'))
        for flags in [('--can-act',), ('--role', other.role_code)]:
            with self.assertRaises(CommandError):
                self.command('invite', '--reader', *flags)
        self.assertFalse(FactoryMcpReader.objects.exists())
        self.assertFalse(AssistantToken.objects.filter(employee=self.employee).exists())

    def test_reader_rejects_expired_or_revoked_invites_and_lost_assignment(self):
        code = self.invite('--reader')
        FactoryMcpReader.objects.filter(employee=self.employee).update(issued_at=timezone.now() - timedelta(days=2))
        self.connect(code, status=403)
        code = self.invite('--reader', '--rotate')
        self.command('revoke', '--reader')
        self.connect(code, status=403)
        code = self.invite('--reader', '--rotate')
        self.assignment.effective_to = timezone.now()
        self.assignment.save(update_fields=['effective_to'])
        self.connect(code, status=403)
        with self.assertRaises(CommandError):
            self.command('invite', '--reader', '--rotate')

    def test_bound_reader_stops_on_account_rebinding_or_lost_assignment(self):
        reader = self.connect(self.invite('--reader'))
        self.employee.user = get_user_model().objects.create_user('replacement-manager')
        self.employee.save(update_fields=['user'])
        self.assertEqual(reader.rpc('tools/list').status_code, 401)
        replacement = self.connect(self.invite('--reader', '--rotate'))
        self.assignment.effective_to = timezone.now()
        self.assignment.save(update_fields=['effective_to'])
        self.assertEqual(replacement.rpc('tools/list').status_code, 401)
