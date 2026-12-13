from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.catalog import catalog
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.wecom.models import WeComBinding, WeComConfig


ROOT = "/api/v1/wecom/journals/"
DAY = {"date": "2026-12-12"}
START = 1797004800
READ = "wecom.view_workjournal"


def detail(**values):
    return {"errcode": 0, "info": {
        "journal_uuid": "one", "report_time": START + 3600, "template_id": "day-form",
        "template_name": "工作日报", "submitter": {"userid": "Worker.A"},
        "apply_data": {"contents": [
            {"control": "Textarea", "title": [{"text": "进展"}], "value": {"text": "首行\n下一行"}},
            {"control": "Number", "title": [{"text": "完成数"}], "value": {"new_number": "0"}},
        ]},
        "receivers": [{"userid": "private-receiver"}], "comments": [{"content": "private-comment"}],
        **values,
    }}


@override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True)
class WorkJournalTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        self.scoped_actor()
        self.config = WeComConfig.objects.create(enabled=True, corp_id="test-corp", secret_ciphertext="test-encrypted")
        self.token = self.enterContext(patch("apps.wecom.client.WeComClient._access_token", return_value="test-token"))
        self.post = self.enterContext(patch("apps.wecom.client.WeComClient._post_json"))

    def bind(self):
        WeComBinding.objects.create(corp_id=self.config.corp_id, user_id="worker.a", employee=self.scope_employee,
                                    member_name="旧称", department_snapshot=[{"id": 3, "name": "装配"}], source="MANUAL")

    def test_separate_permission_and_revocation(self):
        self.grant("attendance.view_attendance")
        self.grant("access_control.manage_wecom")
        for url in (ROOT, ROOT + "statistics/"):
            self.assertEqual(self.client.get(url, DAY).status_code, 403)
        action = next(row for row in catalog() if row["code"] == READ)
        self.assertTrue(action["available"])
        self.assertEqual(action["scopes"], ("MODULE",))
        self.assertIn("工作日志", action["label"])
        grant = self.grant(READ)
        self.assertEqual(self.client.post(ROOT, DAY, format="json").status_code, 405)
        grant.role.employee_assignments.all().delete()
        self.assertEqual(self.client.get(ROOT, DAY).status_code, 403)
        self.post.assert_not_called()

    def test_invalid_query_fails_before_external_call(self):
        self.grant(READ)
        for params in ({}, {"date": "2026-02-30"}, {"date": "1970-01-01"}, {"date": "9999-12-31"},
                       {**DAY, "cursor": -1}, {**DAY, "user_id": "someone"}):
            self.assertEqual(self.client.get(ROOT, params).status_code, 400)
        self.assertEqual(self.client.get(ROOT + "statistics/", DAY).status_code, 400)
        self.post.assert_not_called()

    def test_disabled_config_never_fetches_or_pretends_no_submissions(self):
        self.grant(READ)
        self.config.enabled = False
        self.config.save()
        response = self.client.get(ROOT, DAY)
        self.assertEqual(response.status_code, 503)
        self.assertIn("企业微信", response.data["error"]["message"])
        self.token.assert_not_called()

    def test_list_details_member_lookup_and_privacy(self):
        self.grant(READ)
        self.bind()
        self.post.side_effect = [
            {"errcode": 0, "endflag": 0, "next_cursor": 31, "journaluuid_list": ["one", "one"]},
            detail(),
        ]
        response = self.client.get(ROOT, {**DAY, "cursor": 7})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.post.call_count, 2)
        endpoint, _, query = self.post.call_args_list[0].args
        self.assertEqual(endpoint, "oa/journal/get_record_list")
        self.assertEqual((query["starttime"], query["endtime"], query["cursor"]), (START, START + 86399, 7))
        self.assertEqual(self.post.call_args.args, ("oa/journal/get_record_detail", "test-token", {"journaluuid": "one"}))
        self.assertEqual(response.data["next_cursor"], 31)
        entry, = response.data["data"]
        self.assertEqual(entry["author"], self.scope_employee.display_name)
        self.assertEqual(entry["departments"], ["装配"])
        self.assertEqual(entry["fields"], [{"title": "进展", "text": "首行\n下一行"}, {"title": "完成数", "text": "0"}])
        for value in ("private-", "test-token", "test-encrypted"):
            self.assertNotIn(value, str(response.data))

    def test_source_identity_must_match_company_and_record(self):
        self.grant(READ)
        self.bind()
        WeComBinding.objects.update(corp_id="other")
        listing = {"errcode": 0, "endflag": 1, "journaluuid_list": ["one"]}
        self.post.side_effect = [listing, detail(), listing, detail(journal_uuid="other"),
                                 listing, detail(report_time=START - 1), listing, detail(template_id={"id": "wrong"})]
        entry = self.client.get(ROOT, DAY).data["data"][0]
        self.assertEqual(entry["author"], "Worker.A")
        self.assertEqual(entry["departments"], [])
        for _ in range(3):
            self.assertEqual(self.client.get(ROOT, DAY).status_code, 502)

    def test_untrusted_content_and_complex_fields(self):
        self.grant(READ)
        listing = {"errcode": 0, "endflag": 1, "journaluuid_list": ["one"]}
        fields = [
            {"control": "Selector", "title": [{"text": "状态"}],
             "value": {"selector": {"options": [{"value": [{"text": "已完成"}]}]}}},
            {"control": "Table", "title": [{"text": "明细"}], "value": {"children": [
                {"list": [{"control": "Text", "title": [{"text": "订单"}], "value": {"text": "SC-001"}}]}]}},
            {"control": "File", "title": [{"text": "附件"}], "value": {"files": [{"file_id": "private-file"}]}},
        ]
        self.post.side_effect = [listing, detail(apply_data={"contents": fields}), listing,
                                 detail(apply_data={}, sys_journal_data="<p>甲&amp;乙</p><p>换行<br>内容</p>")]
        entry = self.client.get(ROOT, DAY).data["data"][0]
        self.assertEqual(entry["fields"][0]["text"], "已完成")
        self.assertIn("SC-001", entry["fields"][1]["text"])
        self.assertNotIn("private-file", str(entry))
        self.assertIn("1", entry["fields"][2]["text"])
        rich = self.client.get(ROOT, DAY).data["data"][0]
        self.assertEqual(rich["fields"][0]["text"], "甲&乙\n换行\n内容")

    def test_empty_page_token_refresh_and_upstream_errors(self):
        self.grant(READ)
        self.post.side_effect = [
            {"errcode": 42001}, {"errcode": 0, "endflag": 1, "journaluuid_list": []},
            {"errcode": 301065, "errmsg": "private-upstream"},
            {"errcode": 0, "endflag": 0, "next_cursor": 0, "journaluuid_list": []},
            {"errcode": 0, "endflag": 1, "journaluuid_list": ["one"]}, {"errcode": 301067},
        ]
        empty = self.client.get(ROOT, DAY)
        self.assertEqual(empty.data["data"], [])
        self.assertIsNone(empty.data["next_cursor"])
        self.token.assert_called_with(rejected_token="test-token")
        for _ in range(3):
            result = self.client.get(ROOT, DAY)
            self.assertEqual(result.status_code, 502)
            self.assertNotIn("private-upstream", str(result.data))
            self.assertNotIn("data", result.data)

    def test_statistics_preserve_real_cycle_not_natural_day(self):
        self.grant(READ)
        self.bind()
        stats = {"template_id": "day-form", "cycle_begin_time": START - 3600, "cycle_end_time": START + 82800,
                 "report_list": [{"user": {"userid": "Worker.A"}, "itemlist": [
                     {"journaluuid": "one", "flag": 0}, {"journaluuid": "two", "flag": 1}]}],
                 "unreport_list": [{"user": {"userid": "worker.b"}}]}
        self.post.side_effect = [{"errcode": 0, "stat_list": [stats]}, {"errcode": 0, "stat_list": []},
                                 {"errcode": 0, "stat_list": [{**stats, "template_id": "other"}]}]
        url = ROOT + "statistics/"
        params = {**DAY, "template_id": "day-form"}
        row, = self.client.get(url, params).data["data"]
        self.assertEqual(self.post.call_args.args, ("oa/journal/get_stat_list", "test-token",
                         {"starttime": START, "endtime": START + 86399, "template_id": "day-form"}))
        self.assertEqual(row["start"], START - 3600)
        self.assertEqual(row["submitted"], [self.scope_employee.display_name])
        self.assertEqual(row["late"], [self.scope_employee.display_name])
        self.assertEqual(row["missing"], ["worker.b"])
        self.assertEqual(self.client.get(url, params).data["data"], [])
        self.assertEqual(self.client.get(url, params).status_code, 502)
