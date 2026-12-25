import io

from django.core.management import CommandError, call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.assistant import role_notes
from apps.assistant.management.commands.import_role_notes import NOTES
from apps.assistant.memory import check_content
from apps.assistant.models import RoleNote, RoleNoteStatus
from apps.assistant.role_notes import MAX_PER_ROLE
from apps.audit.models import AuditLog
from apps.organizations.models import RoleProfile

from .test_role_notes import RoleCase


class ImportRoleNotesTests(RoleCase):
    def setUp(self):
        super().setUp()
        self.metal, self.sewing = (RoleProfile.objects.create(role_code=code, display_name=name, **self.rest()) for code, name in (("TEST_METAL", "金工示例"), ("TEST_SEWING", "车缝示例")))
        self.by = f"--by={self.manager.employee_code}"

    def rest(self):
        """建岗位还要的那些字段，照现有的抄。"""
        from django.contrib.auth.models import Group

        fields = {field.name for field in RoleProfile._meta.fields}
        return {"auth_group": Group.objects.create(name=f"g{Group.objects.count()}")} if "auth_group" in fields else {}

    def run_it(self, *args):
        out = io.StringIO()
        call_command("import_role_notes", *args, stdout=out)
        return out.getvalue()

    def buying(self):
        return f"--map=采购={self.purchasing.role_code}"

    def test_twenty_six_notes_that_all_pass_the_checks(self):
        self.assertEqual({name: len(rows) for name, rows in NOTES.items()}, {"厂长": 5, "采购": 4, "跟单": 4, "外协": 3, "技术": 3, "车间": 4, "仓库": 3})
        for text in [text for rows in NOTES.values() for text in rows]:
            check_content(text, lambda value: value, rule=True)

    def test_looking_writes_nothing(self):
        with CaptureQueriesContext(connection, ) as seen:
            text = self.run_it(self.buying())
        self.assertIn("新建 4 条，跳过 0 条", text)
        self.assertIn("只是预览", text)
        self.assertIn("这次不导：厂长、跟单", text)
        self.assertFalse([row["sql"][:80] for row in seen if row["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))])
        self.assertIn(self.purchasing.role_code, self.run_it("--list-roles"))

    def test_written_the_same_way_as_on_the_page_and_only_once(self):
        text = self.run_it(self.buying(), self.by, "--apply")
        self.assertIn("已写入 4 条", text)
        self.assertEqual([row.text for row in role_notes.for_employee(self.buyer)], list(NOTES["采购"]))
        note = RoleNote.objects.first()
        self.assertEqual((note.status, note.employee, note.reviewed_by), (RoleNoteStatus.APPROVED, self.manager, self.manager))
        self.assertEqual(AuditLog.objects.filter(object_type="ASSISTANT_ROLE_NOTE", action="CREATED").count(), 4)
        self.assertIn("报一下", self.prompt())
        self.assertNotIn("报一下", self.prompt("keeper"))
        self.assertIn("新建 0 条，跳过 4 条", self.run_it(self.buying(), self.by, "--apply"))
        self.assertEqual(RoleNote.objects.count(), 4)

    def test_what_an_admin_switched_off_stays_off(self):
        self.note(NOTES["采购"][0], status=RoleNoteStatus.DISABLED)
        self.assertIn("新建 3 条，跳过 1 条", self.run_it(self.buying(), self.by, "--apply"))
        self.assertEqual(len(role_notes.for_employee(self.buyer)), 3)

    def test_one_name_for_several_roles(self):
        self.run_it("--map=车间=TEST_METAL", self.by, "--apply")
        text = self.run_it("--map=车间=TEST_METAL,TEST_SEWING", self.by, "--apply")
        self.assertIn("只补给 车缝示例", text)
        for role in (self.metal, self.sewing):
            self.assertEqual(sorted(RoleNote.objects.filter(roles=role).values_list("text", flat=True)), sorted(NOTES["车间"]))

    def test_all_or_nothing(self):
        for number in range(MAX_PER_ROLE - 2):
            self.note(f"原来的约定{number}号")
        with self.assertRaisesMessage(CommandError, "一条都没留"):
            self.run_it(self.buying(), self.by, "--apply")
        self.assertEqual(RoleNote.objects.count(), MAX_PER_ROLE - 2)

    def test_wrong_input_stops_before_writing(self):
        code = self.purchasing.role_code
        for args, why in (((), "请用 --map"), (("--map=老板=" + code,), "写得不对"), (("--map=采购=没有这个",), "没有这些岗位"),
                          ((f"--map=采购={code}", f"--map=仓库={code}"), "同时对到"), ((self.buying(), "--apply"), "记在谁名下"),
                          ((self.buying(), "--by=" + self.buyer.employee_code, "--apply"), "没有管理企业智能体的权限")):
            with self.subTest(args), self.assertRaisesMessage(CommandError, why):
                self.run_it(*args)
        self.assertFalse(RoleNote.objects.exists())
