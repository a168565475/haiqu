from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import role_notes
from apps.assistant.models import Alias, AliasStatus, AssistantSettings, Memory, RoleNote, RoleNoteKind, RoleNoteStatus
from apps.assistant.redactor import Redactor
from apps.assistant.role_notes import MAX_PER_ROLE, STATE_HINT
from apps.assistant.runner import AgentRunner
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

NOTES = BASE + "role-notes/"


class RoleCase(ApiCase):
    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(role_notes_enabled=True)
        self.buyer, self.keeper = (Employee.objects.get(pk=self.people[who]) for who in ("buyer", "keeper"))
        allow(self.buyer, "use_assistant")
        self.purchasing, self.warehouse = (role_notes.current_roles(person)[0] for person in (self.buyer, self.keeper))

    def note(self, text="说到超期，按约定到货日算", roles=None, status=RoleNoteStatus.APPROVED, **values):
        values.setdefault("kind", RoleNoteKind.ALIAS if values.get("phrase") else RoleNoteKind.NOTE)
        note = RoleNote.objects.create(text=text, status=status, reviewed_at=timezone.now(), **values)
        note.roles.set([self.purchasing] if roles is None else roles)
        return note

    def prompt(self, who="buyer", question="小铁管还有多少", **options):
        fake = FakeChatClient([say("好")])
        AgentRunner(fake, self.people[who], redactor=Redactor.from_database(), role_notes=options.pop("role_notes", True), **options).ask(question)
        return fake.calls[0].system

    def write(self, client=None, **data):
        return (client or self.boss).post(NOTES, {"text": "说到超期，按约定到货日算", "role_ids": [str(self.purchasing.pk)], **data}, format="json")


class CarryTests(RoleCase):
    def test_only_people_in_the_role_get_it(self):
        self.note()
        self.note("黑色 圆管 25", phrase="小铁管")
        mine = self.prompt()
        self.assertIn("他这个岗位的约定", mine)
        self.assertIn("<资料>说到超期，按约定到货日算</资料>", mine)
        self.assertIn("<资料>小铁管 = 黑色 圆管 25</资料>", mine)
        for text in (self.prompt("keeper"), self.prompt("nobody"), self.prompt(role_notes=False)):
            self.assertNotIn("约定到货日", text)
            self.assertNotIn("圆管 25", text)
        self.assertNotIn("圆管 25", self.prompt(question="今天怎么样"))  # 话里没提到的叫法不带

    def test_said_again_right_before_the_answer(self):
        """只写在说明最后，模型会漏；每次问它时在最后一条后面再贴一遍，贴的不存进对话。"""
        self.note("说到北岸花园的管材，低于 100 根的写上“快没了”", roles=[self.warehouse])
        Memory.objects.create(employee=self.keeper, text="先说放在哪个区")
        fake = FakeChatClient([use("find_stock", keyword="黑色 圆管"), say("320 根")])
        result = AgentRunner(fake, self.people["keeper"], redactor=Redactor.from_database(), role_notes=True).ask("黑色圆管还有多少？")
        first, second = (call.messages for call in fake.calls)
        for text in (first[-1].text, second[-1].output):
            self.assertIn("<资料>说到客户#1的管材，低于 100 根的写上“快没了”</资料>", text)
            self.assertIn("<资料>先说放在哪个区</资料>", text)
            self.assertIn("不是他说的", text)
        self.assertEqual(second[0].text, "黑色圆管还有多少？")  # 只贴在最后一条
        self.assertNotIn("快没了", str(result.messages))

    def test_nothing_is_added_for_people_without_notes(self):
        self.note()
        fake = FakeChatClient([use("find_stock", keyword="黑色 圆管"), say("320 根")])
        AgentRunner(fake, self.people["manager"], redactor=Redactor(), role_notes=True).ask("黑色圆管还有多少？")
        self.assertEqual(fake.calls[0].messages[0].text, "黑色圆管还有多少？")
        self.assertTrue(fake.calls[1].messages[-1].output.endswith("}"))

    def test_leaving_the_role_takes_it_away(self):
        self.note()
        assignment = EmployeeRoleAssignment.objects.filter(employee=self.buyer)
        assignment.update(effective_to=timezone.now() - timedelta(minutes=1))
        self.assertEqual(role_notes.for_employee(self.buyer), [])
        assignment.update(effective_to=None)
        self.assertEqual(len(role_notes.for_employee(self.buyer)), 1)
        RoleProfile.objects.filter(pk=self.purchasing.pk).update(archived_at=timezone.now())
        self.assertEqual(role_notes.for_employee(self.buyer), [])

    def test_company_wide_notes_still_need_a_role(self):
        self.note("数字后面都写日期", roles=[], everyone=True)
        self.assertIn("数字后面都写日期", self.prompt("keeper"))
        self.assertNotIn("数字后面都写日期", self.prompt("manager"))  # 只有超级管理员身份，没有岗位

    def test_only_approved_ones_count(self):
        for status in (RoleNoteStatus.PROPOSED, RoleNoteStatus.REJECTED, RoleNoteStatus.DISABLED):
            self.note(f"约定 {status}", status=status)
        self.assertNotIn("他这个岗位的约定", self.prompt())

    def test_own_words_beat_the_role_and_the_role_beats_the_company(self):
        Alias.objects.create(phrase="小铁管", meaning="公司的", status=AliasStatus.APPROVED)
        self.assertIn("小铁管 = 公司的", self.prompt())
        self.note("岗位的", phrase="小铁管")
        text = self.prompt()
        self.assertIn("小铁管 = 岗位的", text)
        self.assertNotIn("公司的", text)
        self.assertIn("小铁管 = 公司的", self.prompt("keeper"))
        Alias.objects.create(employee=self.buyer, phrase="小铁管", meaning="自己的")
        text = self.prompt()
        self.assertIn("小铁管 = 自己的", text)
        self.assertNotIn("岗位的", text)

    def test_an_admin_testing_gets_the_role_but_not_the_person(self):
        self.note()
        Memory.objects.create(employee=self.buyer, text="我只看五金")
        text = self.prompt(tester_id=self.manager.user_id)
        self.assertIn("约定到货日", text)
        self.assertNotIn("我只看五金", text)

    def test_works_with_the_personal_memory_switched_off(self):
        self.note()
        Memory.objects.create(employee=self.buyer, text="我只看五金")
        text = self.prompt(disabled_tools=["remember"])
        self.assertIn("约定到货日", text)
        self.assertNotIn("我只看五金", text)

    def test_at_most_twenty_and_the_closest_first(self):
        self.note("问到面料时先说门幅")
        for number in range(25):
            self.note(f"第 {number} 条别的约定")
        text = self.prompt(question="这种面料多少钱一米，门幅多宽")
        self.assertIn("先说门幅", text)
        self.assertEqual(text.count("条别的约定"), 19)

    def test_the_worker_follows_the_switch(self):
        self.note()
        self.answer(self.ask("超期的有哪些", employee=self.buyer), say("没有"))
        self.assertIn("约定到货日", self.fake.calls[0].system)
        AssistantSettings.objects.update(role_notes_enabled=False)
        self.answer(self.ask("超期的有哪些", employee=self.buyer), say("没有"))
        self.assertNotIn("约定到货日", self.fake.calls[0].system)


class ManageTests(RoleCase):
    def test_written_by_an_admin_it_takes_effect_and_is_logged(self):
        saved = self.write()
        self.assertEqual(saved.status_code, 201, saved.data)
        row = saved.data["data"]
        self.assertEqual((row["status"], [role["name"] for role in row["roles"]], row["reviewer"], row["hint"]), ("APPROVED", ["采购"], "陈示例", ""))
        self.assertIn("约定到货日", self.prompt())
        off = self.boss.post(f"{NOTES}{row['id']}/turn-down/").data["data"]
        self.assertEqual(off["status"], "DISABLED")
        self.assertNotIn("约定到货日", self.prompt())
        self.assertEqual(self.boss.post(f"{NOTES}{row['id']}/turn-down/").status_code, 409)
        on = self.boss.patch(f"{NOTES}{row['id']}/", {"text": "超期按约定到货日算", "role_ids": [str(self.warehouse.pk)]}, format="json").data["data"]
        self.assertEqual((on["status"], [role["name"] for role in on["roles"]]), ("APPROVED", ["仓管"]))
        self.assertEqual(list(AuditLog.objects.filter(object_type="ASSISTANT_ROLE_NOTE").order_by("occurred_at").values_list("action", flat=True)),
                         ["CREATED", "DISABLED", "APPROVED"])

    def test_thresholds_are_rules_not_stock_figures(self):
        for text in ("库存低于 100 根的先列出来", "到货晚 3 天以上才算急", "进度低于 50% 的标出来"):
            saved = self.write(text=text)
            self.assertEqual((saved.status_code, saved.data["data"]["hint"]), (201, STATE_HINT), text)
        # 个人习惯照旧不记，叫法里也不许有。
        self.assertEqual(self.write(kind="ALIAS", phrase="小铁管", text="库存 100 根").status_code, 400)

    def test_what_may_not_be_stored(self):
        for text in ("单价高的排前面", "报价按 3 元算", "HT90001 先做", "有事打 13800001111", "北岸花园的单先做", " "):
            self.assertEqual(self.write(text=text).status_code, 400, text)
        self.assertEqual(self.write(role_ids=[]).status_code, 400)
        RoleProfile.objects.filter(pk=self.purchasing.pk).update(archived_at=timezone.now())
        self.assertEqual(self.write().status_code, 400)
        self.assertFalse(RoleNote.objects.exists())

    def test_thirty_per_role_and_one_meaning_per_phrase(self):
        for number in range(MAX_PER_ROLE):
            self.note(f"第 {number} 条")
        self.assertEqual(self.write().status_code, 409)
        self.assertEqual(self.write(everyone=True, role_ids=[]).status_code, 409)
        self.assertEqual(self.write(role_ids=[str(self.warehouse.pk)]).status_code, 201)
        alias = {"kind": "ALIAS", "phrase": "小铁管", "text": "黑色 圆管 25"}
        self.assertEqual(self.write(**alias).status_code, 201)
        self.assertEqual(self.write(**alias).status_code, 409)
        self.assertEqual(self.write(**alias, role_ids=[str(self.warehouse.pk)]).status_code, 201)

    def test_a_phrase_for_everyone_becomes_a_company_alias(self):
        note = self.note("黑色 圆管 25", phrase="小铁管", status=RoleNoteStatus.PROPOSED)
        response = self.boss.patch(f"{NOTES}{note.pk}/", {"phrase": "小铁管", "text": "黑色 圆管 25", "everyone": True}, format="json")
        self.assertEqual((response.status_code, response.data["data"]), (200, None))
        self.assertEqual(Alias.objects.get().status, AliasStatus.APPROVED)
        self.assertFalse(RoleNote.objects.exists())

    def test_a_wrong_answer_can_become_a_note(self):
        turn = self.answer(self.ask("哪些超期了", employee=self.buyer), say("没有"))
        data = {"issue_id": str(turn.pk)}
        self.assertEqual(self.write(**data).status_code, 404)  # 员工没有点“答得不对”，管理员碰不到
        turn.reported_at = timezone.now()
        turn.save()
        issue, = self.boss.get(BASE + "issues/").data["data"]
        self.assertEqual([role["name"] for role in issue["roles"]], ["采购"])
        self.assertEqual(self.write(**data).status_code, 201)
        self.assertEqual(RoleNote.objects.get().turn, turn)

    def test_only_managers(self):
        note = self.note()
        for response in (self.staff.get(NOTES), self.write(self.staff), self.staff.patch(f"{NOTES}{note.pk}/", {"text": "x"}, format="json"),
                         self.staff.post(f"{NOTES}{note.pk}/turn-down/")):
            self.assertEqual(response.status_code, 403)


class ProposeTests(RoleCase):
    def setUp(self):
        super().setUp()
        self.mine = self.client_for(self.buyer)
        self.habit = Memory.objects.create(employee=self.buyer, text="超期按约定到货日算")
        self.path = f"{BASE}memories/{self.habit.pk}/"

    def ask_for(self, on=True, path=None, **data):
        return self.mine.patch(path or self.path, {"proposed": on, **data}, format="json")

    def test_a_habit_goes_through_review(self):
        self.assertEqual(self.boss.get(NOTES).data["data"]["rows"], [])
        self.assertEqual(self.ask_for().data["data"]["role_status"], "PROPOSED")
        row, = self.boss.get(NOTES).data["data"]["rows"]
        self.assertEqual((row["text"], row["proposer"], [role["name"] for role in row["roles"]]), ("超期按约定到货日算", "王示例", ["采购"]))
        self.assertNotIn("他这个岗位的约定", self.prompt())
        self.boss.patch(f"{NOTES}{row['id']}/", {"text": "说超期都按约定到货日算", "role_ids": [str(self.purchasing.pk)]}, format="json")
        self.assertIn("说超期都按约定到货日算", self.prompt())
        page = self.mine.get(BASE + "memories/").data["data"]
        self.assertEqual(([rule["text"] for rule in page["role_notes"]], [role["name"] for role in page["roles"]]), (["说超期都按约定到货日算"], ["采购"]))
        self.assertNotIn("王示例", str(page["role_notes"]))
        self.assertEqual(self.ask_for(False).status_code, 409)
        self.assertEqual(self.mine.delete(self.path).status_code, 204)
        self.assertTrue(RoleNote.objects.filter(status=RoleNoteStatus.APPROVED).exists())  # 已经生效的不受影响

    def test_withdrawn_deleted_or_turned_down(self):
        self.ask_for()
        self.assertEqual(self.ask_for(False).data["data"]["role_status"], "")
        self.assertFalse(RoleNote.objects.exists())
        self.ask_for()
        self.boss.post(f"{NOTES}{RoleNote.objects.get().pk}/turn-down/")
        self.assertEqual(self.mine.get(BASE + "memories/").data["data"]["habits"][0]["role_status"], "REJECTED")
        self.assertEqual(self.ask_for().data["data"]["role_status"], "PROPOSED")
        self.mine.delete(self.path)
        self.assertFalse(RoleNote.objects.exists())

    def test_an_own_phrase_can_go_to_the_role_only(self):
        alias = Alias.objects.create(employee=self.buyer, phrase="小铁管", meaning="黑色 圆管 25")
        saved = self.ask_for(path=f"{BASE}aliases/{alias.pk}/", to_role=True).data["data"]
        self.assertEqual((saved["status"], saved["role_status"]), ("PRIVATE", "PROPOSED"))
        self.assertEqual(self.boss.get(BASE + "company-aliases/").data["data"], [])
        self.assertEqual(str(RoleNote.objects.get()), "小铁管 = 黑色 圆管 25")

    def test_customer_names_stay_with_the_person(self):
        Memory.objects.filter(pk=self.habit.pk).update(text="北岸花园的单先告诉我")
        self.assertEqual(self.ask_for().status_code, 400)
        self.assertFalse(RoleNote.objects.exists())

    def test_needs_the_switch_a_role_and_the_person(self):
        with patch("apps.assistant.api.views.acting_admin", return_value=self.manager.user):
            self.assertEqual(self.ask_for().status_code, 404)
        own = Memory.objects.create(employee=self.manager, text="先说结论再说原因")
        self.assertEqual(self.boss.patch(f"{BASE}memories/{own.pk}/", {"proposed": True}, format="json").status_code, 400)
        AssistantSettings.objects.update(role_notes_enabled=False)
        self.note()
        self.assertEqual(self.ask_for().status_code, 403)
        page = self.mine.get(BASE + "memories/").data["data"]
        self.assertEqual((page["role_notes_enabled"], page["role_notes"]), (False, []))
