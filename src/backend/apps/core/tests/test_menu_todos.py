from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.core import menu_todos
from apps.organizations.models import Employee


URL = '/api/v1/menu-todos/'


class MenuTodosTests(APITestCase):
    def login(self, **extra):
        user = get_user_model().objects.create_user(username='menu-todos-test', **extra)
        Employee.objects.create(user=user, employee_code='MENU-TODO', display_name='角标测试')
        self.client.force_authenticate(user)

    def test_requires_an_active_employee(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))
        self.client.force_authenticate(get_user_model().objects.create_user(username='no-employee'))
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_account_without_grants_gets_no_numbers(self):
        self.login()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data'], {'counts': {}, 'plans': {}, 'outsourcing': {}})

    def test_every_source_runs_on_empty_data(self):
        self.login(is_superuser=True)
        with self.assertNoLogs('apps.core.menu_todos', level='ERROR'):
            data = self.client.get(URL).data['data']
        self.assertEqual(set(data['plans']), {'METAL', 'CUTTING', 'SEWING', 'ASSEMBLY'})
        # 车缝外协和委外管理按环境开关决定有没有
        self.assertLessEqual(set(menu_todos.SOURCES) - set(data['counts']), {'workshop-outsourcing', 'purchase-receipt-records'})
        self.assertEqual(set(data['counts'].values()), {0})

    def test_one_broken_or_forbidden_source_does_not_hide_the_others(self):
        self.login()

        def denied(request, today):
            raise PermissionDenied()

        def broken(request, today):
            raise ValueError('坏了')

        sources = {'a': lambda request, today: 3, 'b': denied, 'c': broken, 'd': lambda request, today: None,
                   'plan': lambda request, today: {'METAL': 2, 'ASSEMBLY': 5}}
        with patch.object(menu_todos, 'SOURCES', sources), patch.object(menu_todos, 'PARTS', {'plan': 'plans'}), self.assertLogs('apps.core.menu_todos', level='ERROR') as logs:
            data = self.client.get(URL).data['data']
        self.assertEqual(data, {'counts': {'a': 3, 'plan': 7}, 'plans': {'METAL': 2, 'ASSEMBLY': 5}})
        self.assertEqual(len(logs.records), 1)
