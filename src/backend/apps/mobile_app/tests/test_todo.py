from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import caches
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.mobile_app import access, todo, workbench
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile


URL = "/api/v1/app/todo/"
VIEW = "outsourcing.view_outsourcingorder"


def source(key, count=1, **changes):
    values = {"title": key, "permission": VIEW, "count": count if callable(count) else lambda request: count, **changes}
    return todo.TodoSource(key=key, **values)


def rows(total):
    return lambda request, limit: [todo.Row(title=f"第 {number} 行") for number in range(1, total + 1)]


class AppTodoCacheTests(SimpleTestCase):
    def test_every_web_process_shares_one_cache(self):
        # 正式站有几个网页进程，各存各的话，连着刷新数字会来回跳
        self.assertEqual(settings.CACHES[todo.CACHE]["BACKEND"], "django.core.cache.backends.redis.RedisCache")


# 测试不碰本机正在用的 Redis
@override_settings(MOBILE_APP_ENABLED=True, CACHES={
    **settings.CACHES, "mobile_app": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "app-todo"}})
class AppTodoTests(APITestCase):
    def setUp(self):
        caches["mobile_app"].clear()
        self.addCleanup(caches["mobile_app"].clear)
        self.login("app-todo-test", VIEW)

    def login(self, username, *permissions, **extra):
        user = get_user_model().objects.create_user(username=username, **extra)
        self.employee = Employee.objects.create(user=user, employee_code=username.upper(), display_name="测试员工")
        for code in permissions:
            app_label, codename = code.split(".")
            user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))
        self.client.force_authenticate(user)

    def get(self, sources=(), entries=(), roles=frozenset()):
        with (patch.object(todo, "SOURCES", list(sources)), patch.object(workbench, "ENTRIES", list(entries)),
              patch("apps.mobile_app.access.role_codes", return_value=set(roles))):
            response = self.client.get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_empty_registry(self):
        self.assertEqual(self.get(), {"board": [], "sections": [], "badges": {}})

    def test_a_source_becomes_a_board_row_and_a_section(self):
        target = {"kind": "wage_approvals"}
        data = self.get([source(
            "wages", 2, title="工价待批", target=target,
            rows=lambda request, limit: [todo.Row(
                title="缝纫", number="TEST-1", sub="测试产品 黑色", side="等你批", tone="action", target={"kind": "wage", "id": "1"})])])
        self.assertEqual(data["board"], [{"title": "工价待批", "value": 2, "target": target}])
        self.assertEqual(data["sections"], [{
            "key": "wages", "title": "工价待批", "count": 2, "state": "ok", "more": True,
            "rows": [{"title": "缝纫", "number": "TEST-1", "sub": "测试产品 黑色", "side": "等你批", "tone": "action",
                      "target": {"kind": "wage", "id": "1"}, "soft": "", "tail": ""}]}])

    def test_rows_carry_soft_and_tail(self):
        row, = self.get([source("late", rows=lambda request, limit: [
            todo.Row(title="月亮椅", soft="墨绿", tail="丝印还差 320")])])["sections"][0]["rows"]
        self.assertEqual((row["title"], row["soft"], row["tail"]), ("月亮椅", "墨绿", "丝印还差 320"))

    def test_source_without_permission_is_not_returned(self):
        data = self.get([source("wages", permission="material_issues.view_materialissue", rows=rows(1))],
                        [workbench.Entry("workshop.wages", "workshop", "工价审批", VIEW, ("wages",))])
        self.assertEqual(data, {"board": [], "sections": [], "badges": {}})

    def test_a_source_with_no_permission_is_shown_by_role_alone(self):
        mine = source("mine", 2, permission="", roles=frozenset({"OUTSOURCING"}), rows=rows(2))
        self.login("app-todo-nothing")
        self.assertEqual(self.get([mine], roles={"PURCHASING"}), {"board": [], "sections": [], "badges": {}})
        caches["mobile_app"].clear()
        data = self.get([mine], roles={"OUTSOURCING"})
        self.assertEqual(([row["value"] for row in data["board"]], [item["key"] for item in data["sections"]]), ([2], ["mine"]))

    def test_a_source_with_board_false_feeds_the_badge_but_not_the_page(self):
        data = self.get([source("late.printing", 2, board=False, rows=rows(2))],
                        [workbench.Entry("outsourcing.printing", "outsourcing", "丝印", VIEW, ("late.printing",))])
        self.assertEqual(data, {"board": [], "sections": [], "badges": {"outsourcing.printing": 2}})

    def test_board_rank_orders_the_board_but_not_the_sections(self):
        data = self.get([source("A", board_rank=1, rows=rows(1)), source("B", board_rank=3, rows=rows(1)),
                         source("C", board_rank=2, rows=rows(1))])
        self.assertEqual([row["title"] for row in data["board"]], ["A", "C", "B"])
        self.assertEqual([item["title"] for item in data["sections"]], ["A", "B", "C"])

    def test_a_hidden_entry_has_no_badge(self):
        entries = [workbench.Entry("outsourcing.sewing", "outsourcing", "车缝", VIEW, ("late",), visible=lambda request: False)]
        self.assertEqual(self.get([source("late", 2)], entries)["badges"], {})

    def test_role_limits_the_todo_page_but_not_the_badge(self):
        sources = [source("late", 2, roles=frozenset({"OUTSOURCING"}), rows=rows(2))]
        entries = [workbench.Entry("outsourcing.printing", "outsourcing", "丝印", VIEW, ("late",))]
        data = self.get(sources, entries, roles={"FACTORY_MANAGER"})
        self.assertEqual(data["board"], [])
        self.assertEqual(data["sections"], [])
        self.assertEqual(data["badges"], {"outsourcing.printing": 2})

    def test_what_he_does_not_see_is_not_counted(self):
        """不给他看、入口上也用不到的，不去数。"""
        asked = []

        def count(key):
            return lambda request: asked.append(key) or 1
        self.get([source("他的", count=count("他的"), roles=frozenset({"FACTORY_MANAGER"})),
                  source("别的岗位", count=count("别的岗位"), roles=frozenset({"OUTSOURCING"})),
                  source("入口用", count=count("入口用"), board=False), source("没人用", count=count("没人用"), board=False),
                  source("看不到的入口用", count=count("看不到的入口用"), board=False)],
                 [workbench.Entry("a", "outsourcing", "甲", VIEW, ("入口用",)),
                  workbench.Entry("b", "outsourcing", "乙", VIEW, ("看不到的入口用",), visible=lambda request: False)],
                 roles={"FACTORY_MANAGER"})
        self.assertEqual(asked, ["他的", "入口用"])

    def test_the_named_role_sees_the_source(self):
        data = self.get([source("late", 2, roles=frozenset({"OUTSOURCING"}))], roles={"OUTSOURCING"})
        self.assertEqual([row["value"] for row in data["board"]], [2])

    def test_superuser_is_not_limited_by_role(self):
        self.login("app-todo-super", is_superuser=True)
        data = self.get([source("late", 2, roles=frozenset({"OUTSOURCING"}))])
        self.assertEqual([row["value"] for row in data["board"]], [2])

    def test_board_is_capped_at_five_in_registration_order(self):
        data = self.get([source(f"s{number}", number) for number in range(7)])
        self.assertEqual([row["title"] for row in data["board"]], ["s0", "s1", "s2", "s3", "s4"])
        self.assertEqual(data["board"][0]["value"], 0)

    def test_zero_count_section_is_dropped_but_not_scanned_is_kept(self):
        data = self.get([
            source("empty", 0, rows=rows(0)),
            source("issues", 0, rows=rows(0), state=lambda request: "not_scanned"),
        ])
        self.assertEqual([(item["key"], item["state"], item["rows"], item["more"]) for item in data["sections"]],
                         [("issues", "not_scanned", [], False)])

    def test_rows_are_capped_at_five_and_more_is_true(self):
        section = self.get([source("late", 7, rows=rows(7))])["sections"][0]
        self.assertEqual(len(section["rows"]), 5)
        self.assertIs(section["more"], True)
        caches["mobile_app"].clear()
        section = self.get([source("late", 5, rows=rows(5))])["sections"][0]
        self.assertEqual(len(section["rows"]), 5)
        self.assertIs(section["more"], False)

    def test_badge_adds_up_its_sources_and_hides_zero(self):
        entries = [
            workbench.Entry("a", "outsourcing", "甲", VIEW, ("one", "two", "not-registered")),
            workbench.Entry("b", "outsourcing", "乙", VIEW, ("zero",)),
            workbench.Entry("c", "outsourcing", "丙", "material_issues.view_materialissue", ("one",)),
        ]
        data = self.get([source("one", 1), source("two", 2), source("zero", 0)], entries)
        self.assertEqual(data["badges"], {"a": 3})

    def test_one_broken_source_does_not_hide_the_others(self):
        def denied(request):
            raise PermissionDenied()

        def broken(request, limit=None):
            raise ValueError("坏了")

        sources = [
            todo.TodoSource("denied", "denied", VIEW, denied, rows=rows(1)),
            todo.TodoSource("none", "none", VIEW, lambda request: None, rows=rows(1)),
            todo.TodoSource("broken", "broken", VIEW, broken, rows=rows(1)),
            source("broken-rows", 1, rows=broken),
            source("fine", 1, rows=rows(1)),
        ]
        with self.assertLogs("apps.mobile_app.todo", level="ERROR") as logs:
            data = self.get(sources)
        self.assertEqual([row["title"] for row in data["board"]], ["broken-rows", "fine"])
        self.assertEqual([item["key"] for item in data["sections"]], ["fine"])
        self.assertEqual(len(logs.records), 2)

    def test_second_call_within_a_minute_uses_the_cache(self):
        calls = []

        def count(request):
            calls.append(request.user.pk)
            return 3

        sources = [todo.TodoSource("late", "late", VIEW, count)]
        entries = [workbench.Entry("outsourcing.printing", "outsourcing", "丝印", VIEW, ("late",))]
        first = self.get(sources, entries)
        self.assertEqual(self.get(sources, entries), first)
        self.assertEqual(len(calls), 1)
        self.login("app-todo-other", VIEW)
        self.get(sources, entries)
        self.assertEqual(len(calls), 2)

    def test_registered_source_shows_up(self):
        with patch.object(todo, "SOURCES", []):
            todo.register(source("late", 4))
            self.assertEqual(self.client.get(URL).data["data"]["board"][0]["value"], 4)

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True)
    def test_role_codes_reads_the_real_role_assignment(self):
        role = RoleProfile.objects.create(
            role_code="APP_TEST_ROLE", display_name="测试岗位", auth_group=Group.objects.create(name="测试岗位"))
        EmployeeRoleAssignment.objects.create(
            employee=self.employee, role_profile=role, effective_from=timezone.now() - timedelta(minutes=1))
        self.assertEqual(access.role_codes(SimpleNamespace(user=self.employee.user)), {"APP_TEST_ROLE"})

    @override_settings(MOBILE_APP_ENABLED=False)
    def test_switched_off_is_404(self):
        self.assertEqual(self.client.get(URL).status_code, 404)
