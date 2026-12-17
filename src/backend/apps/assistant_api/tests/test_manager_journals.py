from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.assistant_api.factory_access import fingerprint, identity_digest
from apps.assistant_api.tests.mcp_client import issue_connection
from apps.assistant_api.models import AssistantToken
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.client import WeComError
from apps.wecom.journal_client import SHANGHAI
from apps.wecom.models import WeComBinding, WeComConfig, WeComJournalDay, WeComJournalPolicy
from apps.wecom.tests.test_work_journals import detail, listing


PATH = "/api/assistant/v1/manager/work-journals"
CLAIM = PATH + "/token"
DAY = datetime(2025, 6, 16, tzinfo=SHANGHAI)
STAMP = int(DAY.timestamp())
PARAMS = {"date": DAY.date().isoformat()}
READ = "wecom.view_workjournal"
CACHES = {key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "journal-" + key}
          for key in ("default", "configuration", "wecom")}


def template(key, hour=0, denied=False):
    return {"template_id": key, "name": "日报-" + key, "start_hour": hour, "allow_stat_denied": denied}


def cycle(key, start, submitted=(), missing=()):
    return {"template_id": key, "cycle_begin_time": start, "cycle_end_time": start + 86400,
            "report_list": [{"user": {"userid": uid}, "itemlist": [{"journaluuid": rid, "flag": flag}]}
                            for uid, rid, flag in submitted],
            "unreport_list": [{"user": {"userid": uid}} for uid in missing]}


@override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, CONFIRMED_ROLE_POLICY_ENABLED=False,
                   CACHES=CACHES, WECOM_FERNET_KEYS=[Fernet.generate_key()], ASSISTANT_RATE="500/min")
class ManagerJournalsTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        caches["configuration"].clear()
        self.scoped_actor()
        self.role, _ = RoleProfile.objects.get_or_create(role_code="GENERAL_MANAGER", defaults={
            "display_name": "总经理", "auth_group": Group.objects.create(name=f"manager-{uuid4()}")})
        self.assignment = EmployeeRoleAssignment.objects.create(employee=self.scope_employee, role_profile=self.role,
                                                                  effective_from=timezone.now() - timedelta(days=1))
        self.grant_row = self.grant(READ)
        self.client = APIClient()
        self.config = WeComConfig.objects.create(enabled=True, corp_id="demo", secret_ciphertext="encrypted")
        self.policy = WeComJournalPolicy.objects.create(
            corp_id=self.config.corp_id, agent_id=self.config.agent_id, templates=[template("A")])
        WeComBinding.objects.create(corp_id="demo", user_id="writer", employee=self.scope_employee,
                                    member_name="历史名称", department_snapshot=[{"name": "测试部门"}], source="MANUAL")
        self.details, self.stats, self.pages = {}, {}, {}
        self.upstream = self.enterContext(patch("apps.wecom.journal_client.WorkJournalClient._post_read",
                                                 side_effect=self.serve))
        self.secret = AssistantToken.issue(self.scope_employee, self.role, purpose=AssistantToken.JOURNAL)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.secret}")
        self.token = AssistantToken.objects.get(purpose=AssistantToken.JOURNAL)

    def serve(self, path, data):
        if path.endswith("/get_stat_list"):
            return self.stats.get(data["template_id"], {"errcode": 0, "stat_list": []})
        if path.endswith("/get_record_list"):
            self.assertEqual(data["limit"], 20)
            return self.pages.get((data["starttime"], data["cursor"]), listing())
        self.assertEqual(path, "oa/journal/get_record_detail")
        return self.details[data["journaluuid"]]

    def record(self, rid, key, seconds, author="writer", text="内部内容"):
        self.details[rid] = detail(journal_uuid=rid, report_time=STAMP + seconds, template_id=key,
                                   template_name="日报-" + key, submitter={"userid": author},
                                   sys_journal_data=f"<div>{text}</div>")

    def fetch(self, params=None, status=200):
        response = self.client.get(PATH, PARAMS if params is None else params)
        self.assertEqual(response.status_code, status, response.data)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def expire(self, minutes=10):
        stamp = timezone.now() - timedelta(minutes=minutes)
        WeComJournalDay.objects.filter(kind="report").update(updated_at=stamp)
        return stamp

    def test_only_scoped_bearer_with_current_role_and_permission(self):
        self.assertEqual(APIClient().get(PATH, PARAMS).status_code, 401)
        session = APIClient()
        session.force_login(self.scope_user)
        self.assertEqual(session.get(PATH, PARAMS).status_code, 401)
        self.assertEqual(self.client.post(PATH, PARAMS, format="json").status_code, 405)
        for name in ("factory_daily_brief", "factory_tube_create"):
            message = {"jsonrpc": "2.0", "method": "tools/call", "id": 1, "params": {"name": name}}
            self.assertEqual(self.client.post("/mcp/factory", message, format="json").status_code, 401)
        factory = issue_connection(self.scope_employee, self.role, can_act=True)
        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION="Bearer " + factory)
        self.assertEqual(other.get(PATH, PARAMS).status_code, 401)
        self.assertEqual(AssistantToken.objects.filter(employee=self.scope_employee).count(), 2)
        self.grant_row.role.employee_assignments.all().delete()
        self.fetch(status=403)
        self.assertEqual(AuditLog.objects.filter(object_type="MUSE_WORK_JOURNALS", after_data__status=403).count(), 1)
        self.assignment.delete()
        self.fetch(status=401)
        self.upstream.assert_not_called()

    def test_revocation_preempts_fresh_snapshot_and_preserves_factory(self):
        factory = issue_connection(self.scope_employee, self.role)
        self.fetch()
        self.upstream.reset_mock()
        call_command("manager_journal_token", "revoke", self.scope_employee.employee_code, stdout=StringIO())
        self.fetch(status=401)
        self.upstream.assert_not_called()
        self.assertTrue(AssistantToken.objects.filter(digest=identity_digest(fingerprint(factory), self.scope_employee.user_id), revoked_at=None).exists())

    def test_revoked_or_permission_removed_during_read_cannot_publish_snapshot(self):
        def revoke(*args):
            AssistantToken.objects.update(revoked_at=timezone.now())
            return [], {"warnings": [], "summary": {}}

        def revoke_grant(*args):
            self.grant_row.role.employee_assignments.all().delete()
            raise WeComError("JOURNAL_INVALID", "private-error")

        with patch("apps.assistant_api.manager_services.read_report_day", revoke):
            self.fetch(status=401)
        self.assertFalse(WeComJournalDay.objects.exists())
        AssistantToken.objects.update(revoked_at=None)
        self.fetch()
        self.expire()
        with patch("apps.assistant_api.manager_services.read_report_day", revoke_grant):
            self.fetch(status=403)

    def test_strict_date_parameters_and_server_only_policy(self):
        for params in ({}, {"date": "20250616"}, {"date": "9999-12-12"}, {"date": "2025-06-31"},
                       {"date": [PARAMS["date"], PARAMS["date"]]}, {**PARAMS, "template_id": "A"},
                       {**PARAMS, "cursor": 1}, {**PARAMS, "refresh": 1}):
            self.fetch(params, 400)
        self.policy.templates = []
        self.policy.save()
        self.fetch(status=503)
        self.upstream.assert_not_called()

    def test_all_pages_both_days_template_grouping_uuid_priority_and_people(self):
        self.policy.templates = [template("A", 10), template("B")]
        self.policy.save()
        for i in range(23):
            self.record(f"r{i}", "A", 41000 + i, "writer" if not i else f"person{i}")
        self.record("ignored", "other", 42100)
        self.record("yesterday", "A", 5 * 3600)
        self.record("midnight", "A", 86400 + 60)
        self.record("next", "A", 86400 + 10 * 3600)
        self.record("override", "B", 86400 + 9 * 3600)
        self.record("tomorrow", "B", 86400 + 3000)
        self.record("previous-uuid", "B", 15 * 3600)
        self.pages = {
            (STAMP, 0): listing(*(f"r{i}" for i in range(20)), next_cursor=20),
            (STAMP, 20): listing("r19", "r20", "r21", "r22", "ignored", "yesterday", "previous-uuid"),
            (STAMP + 86400, 0): listing("midnight", "next", next_cursor=20),
            (STAMP + 86400, 20): listing("override", "tomorrow"),
        }
        items = [("WRITER" if not i else f"person{i}", f"r{i}", int(i == 1)) for i in range(23)]
        self.stats = {
            "A": {"errcode": 0, "stat_list": [cycle("A", STAMP + 36000, items + [("writer", "midnight", 0)], ["u"])]},
            "B": {"errcode": 0, "stat_list": [
                cycle("B", STAMP - 86400, [("writer", "previous-uuid", 1)]),
                cycle("B", STAMP, [("writer", "override", 1)], ["u", "v"]),
                cycle("B", STAMP + 86400, [("writer", "tomorrow", 0)])]},
        }
        body = self.fetch()
        self.assertIn("generated_at", body)
        self.assertEqual(body["warnings"], [])
        data = body["data"]
        self.assertFalse(data["stale"])
        self.assertEqual(data["date"], PARAMS["date"])
        first, second = data["templates"]
        self.assertEqual(len(first["records"]), 24)
        self.assertEqual([r["id"] for r in second["records"]], ["override"])
        self.assertTrue(second["records"][0]["is_makeup"])
        self.assertTrue(second["records"][0]["is_late"])
        overnight = first["records"][-1]
        self.assertEqual(overnight["id"], "midnight")
        self.assertEqual(overnight["submitted_at"], "2025-06-17T00:01:00+08:00")
        self.assertTrue(overnight["is_makeup"])
        self.assertFalse(overnight["is_late"])
        self.assertEqual(overnight["author"], self.scope_employee.display_name)
        self.assertEqual(overnight["departments"], ["测试部门"])
        self.assertNotIn("user_id", overnight)
        self.assertEqual(overnight["fields"][0]["text"], "内部内容")
        self.assertEqual(data["summary"]["submitted"]["count"], 23)
        self.assertEqual(data["summary"]["missing"], {"count": 2, "names": ["u", "v"]})
        self.assertEqual(data["summary"]["late"], {"count": 2, "names": ["person1", self.scope_employee.display_name]})
        self.assertEqual(first["summary"]["late"]["names"], ["person1"])
        audit = AuditLog.objects.get(object_type="MUSE_WORK_JOURNALS")
        self.assertEqual(audit.actor_employee_id, self.scope_employee.pk)
        self.assertTrue(audit.occurred_at)
        self.assertEqual(audit.after_data, {"date": PARAMS["date"], "status": 200, "stale": False})
        for private in ("内部内容", self.secret, "midnight"):
            self.assertNotIn(private, str(audit.__dict__))

    def test_approved_60030_keeps_text_only_and_six_am_boundary(self):
        self.policy.templates = [template("A", 6, True), template("B", 10)]
        self.policy.save()
        self.stats["A"] = {"errcode": 60030, "errmsg": "private-detail"}
        self.stats["B"] = {"errcode": 0, "stat_list": [cycle("B", STAMP + 36000, [], ["u"])]}
        for rid, stamp in [("prev", 5 * 3600), ("begin", 6 * 3600), ("early", 86400 + 21599), ("end", 86400 + 21600)]:
            self.record(rid, "A", stamp)
        self.pages = {(STAMP, 0): listing("prev", "begin"), (STAMP + 86400, 0): listing("early", "end")}
        response = self.fetch()
        data = response["data"]
        self.assertFalse(data["stale"])
        self.assertIn("未开放统计权限", response["warnings"][0])
        self.assertNotIn("private-detail", str(response))
        group = data["templates"][0]
        self.assertEqual(group["statistics_status"], "denied")
        self.assertEqual([r["id"] for r in group["records"]], ["begin", "early"])
        self.assertIsNone(group["records"][1]["is_late"])
        self.assertEqual(group["summary"]["submitted"]["count"], 1)
        self.assertIsNone(group["summary"]["missing"]["count"])
        self.assertIsNone(group["summary"]["late"]["names"])
        self.assertIsNone(data["summary"]["missing"]["count"])
        self.assertEqual(data["summary"]["missing"]["known_names"], ["u"])
        self.stats["B"] = {"errcode": 60030}
        self.expire()
        self.assertTrue(self.fetch()["data"]["stale"])

    def test_no_cycle_distinct_from_zero_and_uuid_only_late_report(self):
        self.policy.templates = [template("A", 10), template("B", 0)]
        self.policy.save()
        self.record("overnight", "A", 86400 + 8 * 3600)
        self.record("later", "B", 2 * 86400 + 3600)
        self.pages[(STAMP + 86400, 0)] = listing("overnight")
        self.stats["B"] = {"errcode": 0, "stat_list": [cycle("B", STAMP, [("writer", "later", 1)])]}
        data = self.fetch()["data"]
        group, other = data["templates"]
        self.assertEqual(group["statistics_status"], "no_cycle")
        self.assertIsNone(group["summary"]["late"]["count"])
        self.assertIsNone(group["records"][0]["is_late"])
        self.assertEqual(other["summary"]["missing"]["count"], 0)
        self.assertTrue(other["records"][0]["is_late"])
        self.assertEqual(other["records"][0]["id"], "later")

    def test_snapshot_isolated_fresh_then_hash_stable_and_withdrawn_removed(self):
        web = WeComJournalDay.objects.create(corp_id="demo", agent_id=self.config.agent_id,
                                              report_date=DAY.date(), records=[{"id": "web-only"}])
        self.record("first", "A", 41000)
        self.pages[(STAMP, 0)] = listing("first")
        original = self.fetch()["data"]
        digest = original["templates"][0]["records"][0]["content_hash"]
        self.assertRegex(digest, "^[0-9a-f]{64}$")
        self.upstream.reset_mock()
        self.assertEqual(self.fetch()["data"], original)
        self.upstream.assert_not_called()
        self.expire(9)
        self.fetch()
        self.upstream.assert_not_called()
        self.expire()
        self.record("first", "A", 42000)
        self.assertEqual(self.fetch()["data"]["templates"][0]["records"][0]["content_hash"], digest)
        self.expire()
        self.record("first", "A", 42000, text="改过")
        self.assertNotEqual(self.fetch()["data"]["templates"][0]["records"][0]["content_hash"], digest)
        self.expire()
        self.pages.clear()
        self.assertEqual(self.fetch()["data"]["templates"][0]["records"], [])
        web.refresh_from_db()
        self.assertEqual(web.records, [{"id": "web-only"}])

    def test_second_page_failure_falls_back_without_advancing_time_or_partial_write(self):
        self.record("one", "A", 3600)
        self.pages[(STAMP, 0)] = listing("one")
        original = self.fetch()["data"]
        old = self.expire()
        self.pages[(STAMP, 0)] = listing(next_cursor=20)
        self.pages[(STAMP, 20)] = {"errcode": 50002, "errmsg": "private-upstream-message"}
        response = self.fetch()
        data = response["data"]
        self.assertTrue(data["stale"])
        self.assertEqual(datetime.fromisoformat(data["saved_at"]), old)
        self.assertEqual(data["templates"], original["templates"])
        self.assertNotIn("private-upstream-message", str(response))
        self.assertTrue(AuditLog.objects.filter(after_data__stale=True).exists())
        saved = WeComJournalDay.objects.get()
        self.assertEqual(saved.updated_at, old)
        self.assertEqual(saved.records, original["templates"])
        self.policy.templates = [template("B")]
        self.policy.save()
        failure = self.fetch(status=502)
        self.assertEqual(failure["error"]["code"], "JOURNAL_READ_FAILED")
        self.assertNotIn("data", failure)

    def test_unavailable_without_snapshot_and_invalid_cycle_not_cached(self):
        self.upstream.side_effect = WeComError("UPSTREAM_UNAVAILABLE", "private")
        self.assertNotIn("private", str(self.fetch(status=502)))
        self.upstream.side_effect = self.serve
        self.stats["A"] = {"errcode": 0, "stat_list": [cycle("A", STAMP, [("writer", "", 1)])]}
        self.fetch(status=502)
        self.assertFalse(WeComJournalDay.objects.exists())

    def test_claim_requires_direct_login_correct_owner_permission_csrf_etag_and_is_one_use(self):
        output = StringIO()
        for action in ("revoke", "issue"):
            call_command("manager_journal_token", action, self.scope_employee.employee_code, stdout=output)
        with self.assertRaises(CommandError):
            call_command("manager_journal_token", "issue", self.scope_employee.employee_code)
        session = APIClient(enforce_csrf_checks=True)
        self.assertEqual(session.get(CLAIM).status_code, 403)
        other_user = get_user_model().objects.create_user("other-mgr")
        other = Employee.objects.create(user=other_user, employee_code="M-2", display_name="另一位")
        EmployeeRoleAssignment.objects.create(employee=other, role_profile=self.role, effective_from=timezone.now())
        other_user.is_superuser = True
        other_user.save()
        session.force_login(other_user)
        self.assertEqual(session.get(CLAIM).status_code, 404)
        session.force_login(self.scope_user)
        with patch("apps.assistant_api.journal_delivery.authorized_role", return_value=None):
            self.assertEqual(session.get(CLAIM).status_code, 403)
        page = session.get(CLAIM)
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page["Cache-Control"])
        self.assertEqual(page["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", page["Content-Security-Policy"])
        self.assertEqual(session.get(CLAIM)["ETag"], page["ETag"])
        self.assertEqual(session.post(CLAIM, {}, HTTP_IF_MATCH=page["ETag"]).status_code, 403)
        from django.conf import settings
        csrf = session.cookies[settings.CSRF_COOKIE_NAME].value
        session.credentials(HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(session.post(CLAIM, {}).status_code, 428)
        self.assertEqual(session.post(CLAIM, {}, HTTP_IF_MATCH='"old"').status_code, 412)
        self.assertEqual(session.post(CLAIM, {}, HTTP_IF_MATCH=page["ETag"],
                                      HTTP_SEC_FETCH_SITE="cross-site").status_code, 403)
        claim = session.post(CLAIM, {}, HTTP_IF_MATCH=page["ETag"])
        self.assertEqual(claim.status_code, 200)
        self.assertIn("no-store", claim["Cache-Control"])
        secret = claim.json()["token"]
        self.assertEqual(len(secret), 64)
        self.assertNotIn(secret, page.content.decode() + output.getvalue() + str(list(AuditLog.objects.values())))
        self.assertFalse(AssistantToken.objects.filter(digest=secret).exists())
        self.assertEqual(session.post(CLAIM, {}, HTTP_IF_MATCH=page["ETag"]).status_code, 404)
        self.assertEqual(session.get(CLAIM).status_code, 404)
        self.fetch(status=401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + secret)
        self.fetch()
        self.assertEqual(AuditLog.objects.filter(object_type="MUSE_JOURNAL_TOKEN", action="CLAIMED").count(), 1)

    def test_revoke_and_expiry_block_claim_without_affecting_factory(self):
        out = StringIO()
        for action in ("revoke", "issue"):
            call_command("manager_journal_token", action, self.scope_employee.employee_code, stdout=out)
        web = APIClient()
        web.force_login(self.scope_user)
        self.assertEqual(web.get(CLAIM).status_code, 200)
        issue_connection(self.scope_employee, self.role)
        call_command("factory_mcp", "revoke", self.scope_employee.employee_code, stdout=out)
        self.assertEqual(web.get(CLAIM).status_code, 200)
        AssistantToken.objects.filter(pk=self.token.pk).update(issued_at=timezone.now() - timedelta(hours=72))
        self.assertEqual(web.get(CLAIM).status_code, 404)
        call_command("manager_journal_token", "revoke", self.scope_employee.employee_code, stdout=out)
        self.assertEqual(web.get(CLAIM).status_code, 404)
        self.grant_row.role.employee_assignments.all().delete()
        with self.assertRaises(CommandError):
            call_command("manager_journal_token", "issue", self.scope_employee.employee_code, stdout=out)
