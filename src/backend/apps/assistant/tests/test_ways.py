"""做法沉淀：办成的事只记结构；够次数、够人数才提；管理员通过才生效；只影响排在前面的按钮和带给模型的一段说明。"""
import re
from datetime import timedelta
from itertools import product
from unittest.mock import patch

from django.db import connection
from django.utils import timezone

from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import followups, forms, role_notes, services, ways
from apps.assistant.actor import actor_for
from apps.assistant.models import (
    AssistantSettings, Conversation, Draft, DraftForm, Proposal, ProposalItem, ProposalStatus, RoleNote, RoleNoteKind, RoleNoteStatus, Step, Turn, TurnStatus, Way,
)
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.runner import Step as RunStep
from apps.assistant.tools import TOOLS
from apps.customers.models import CustomerAccount
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.outreach.models import LeadCompany
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier

from .test_api import BASE
from .test_asks import PickCase
from .test_runner import say, use

NOTES = BASE + "role-notes/"
CHECK_AND_ASSIGN = (["production_progress", "material_shortages"], "work-create")


class WayCase(PickCase):
    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(role_notes_enabled=True)

        self.boss_role, _ = RoleProfile.objects.get_or_create(role_code="FACTORY_MANAGER", defaults={"display_name": "厂长"})
        EmployeeRoleAssignment.objects.create(employee=self.manager, role_profile=self.boss_role, effective_from=timezone.now() - timedelta(days=1))

    def role(self, who):
        return role_notes.current_roles(self.person(who))[0]

    def turn(self, question, tools=(), who="follower", after=None, by="", minutes=0, tested_by=None):
        """直接放一问进去。``after`` 是接着哪一问的，``by`` 是点了它的哪个按钮。"""
        now = timezone.now() - timedelta(minutes=minutes)
        conversation = after.conversation if after else Conversation.objects.create(employee=self.person(who), title="x", last_turn_at=now, tested_by=tested_by)
        if by:
            after.followups = [{"key": by, "title": by, "ask": question, "used_at": now.isoformat()}]
            after.save(update_fields=["followups"])
        turn = Turn.objects.create(conversation=conversation, number=conversation.turns.count() + 1, question=question, status=TurnStatus.DONE, answer="好")
        Turn.objects.filter(pk=turn.pk).update(created_at=now)
        for position, tool in enumerate(tools, 1):
            Step.objects.create(turn=turn, position=position, round=1, call_id=str(position), tool=tool, result={"data": {}})
        return Turn.objects.get(pk=turn.pk)

    def done(self, turn, action="work-create", status=ProposalStatus.DONE, **values):
        now = timezone.now()
        card = Proposal.objects.create(employee=turn.conversation.employee, turn=turn, action=action, status=status, prepared_at=now, expires_at=now, finished_at=now, **values)
        ProposalItem.objects.create(proposal=card, number=1, title="x", parameters={}, status=status)
        return card

    def way(self, who, tools=CHECK_AND_ASSIGN[0], action=CHECK_AND_ASSIGN[1], clicked=("ask_short",), days=0):
        way = Way.objects.create(employee=self.person(who), role_code=self.role("follower").role_code, tools=list(tools), action=action, clicked=list(clicked))
        Way.objects.filter(pk=way.pk).update(created_at=timezone.now() - timedelta(days=days))

    def often(self):
        for who in ("follower", "follower", "planner"):
            self.way(who)

    def note(self, status=RoleNoteStatus.APPROVED, roles=None, **values):
        way = {"role": self.role("follower").role_code, "tools": CHECK_AND_ASSIGN[0], "action": CHECK_AND_ASSIGN[1], "clicked": ["ask_short"], **values}
        note = RoleNote.objects.create(kind=RoleNoteKind.WAY, text="跟单查完生产进度后，常接着看缺料，再派工作。", status=status, way=way, reviewed_at=timezone.now())
        note.roles.set(roles or [self.role("follower")])
        return note


class RecordTests(WayCase):
    def rows(self):
        return [(way.role_code, way.tools, way.action, way.clicked) for way in Way.objects.all()]

    def test_from_the_first_question_to_the_card(self):
        """真走一遍：问外发，点“派人去催外发”，在选项卡上选人，点确认。"""
        turn = self.answer(self.ask("HT90001 的外发回来没有？"), use("outsourcing_status", task_numbers=["HT90001"]), say("超期了。"))
        pressed = self.boss.post(f"{BASE}turns/{turn.pk}/followup/", {"key": "chase_out"}, format="json").data["data"]["turn"]
        after = self.answer(Turn.objects.get(pk=pressed["id"]), use("assign_work", title="外发超期没回", task_number="HT90001"), say("请在下面选。"))
        fields = self.fields(after)
        self.assertEqual(self.choose(after.picks.get(), assignee=fields["assignee"]["rows"][0]["value"], due_date=self.day(2)).status_code, 200)
        self.assertEqual(self.rows(), [])
        card = after.proposals.get()
        self.assertEqual(self.boss.post(f"{BASE}proposals/{card.pk}/confirm/", {}, format="json").data["data"]["state"], "DONE")
        self.assertEqual(self.rows(), [("FACTORY_MANAGER", ["outsourcing_status"], "work-create", ["chase_out"])])

    def test_only_registered_names_are_kept(self):
        """逐列看：没有原话、单号、客户、数量。"""
        first = self.turn("Hafen Camping 的 HT90001 还差 320 根，单价 12.5，吴示例说的", ["production_progress"])
        ways.carried_out(self.done(self.turn("HT90001 还缺什么料", ["material_shortages"], after=first, by="ask_short")))
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM assistant_way")
            columns, row = [column[0] for column in cursor.description], cursor.fetchone()
        kept = dict(zip(columns, row, strict=True))
        self.assertEqual(set(kept), {"id", "created_at", "updated_at", "employee_id", "role_code", "tools", "action", "clicked"})
        self.assertEqual((kept["tools"], kept["action"], kept["clicked"]), ('["production_progress", "material_shortages"]', "work-create", '["ask_short"]'))

    def test_how_far_back_it_goes(self):
        first = self.turn("90001 做到哪了", ["production_progress"], minutes=50)
        second = self.turn("还缺什么料", ["material_shortages"], after=first, by="ask_short", minutes=10)
        third = self.turn("料到了没有", ["purchase_arrivals", "find_stock", "purchase_arrivals"], after=second, by="ask_arrival")
        ways.record(third, "work-create")
        self.assertEqual(self.rows()[-1][1:], (["material_shortages", "purchase_arrivals", "find_stock"], "work-create", ["ask_arrival"]))  # 最前面那一问隔了半个多小时
        typed = self.turn("那就派吴示例去催", ["factory_work"], after=third)
        ways.record(typed, "work-create")
        self.assertEqual(self.rows()[-1][1:], (["factory_work"], "work-create", []))  # 自己打字接着问的，不算一串
        buttons = list(followups.NEEDS)[:6]
        last = self.turn("1", ["find_stock"])
        for number in range(2, 8):
            last = self.turn(str(number), ["bom_lines"] if number == 7 else [], after=last, by=buttons[number - 2])
        ways.record(last, "work-create")
        self.assertEqual(self.rows()[-1][1:], (["bom_lines"], "work-create", buttons[-4:]))  # 最多五问

    def test_looking_up_the_number_first_makes_no_difference(self):
        ways.record(self.turn("90001 做到哪了", ["find_tasks", "production_progress"]), "work-create")
        ways.record(self.turn("椅架那张是哪个单", ["find_tasks"]), "work-create")
        self.assertEqual([row[1] for row in self.rows()], [["production_progress"], ["find_tasks"]])

    def test_what_does_not_count(self):
        looked = self.turn("90001 做到哪了", ["production_progress"])
        for status in (ProposalStatus.FAILED, ProposalStatus.CANCELLED):
            self.done(looked, status=status)
        ways.carried_out(self.done(self.turn("派吴示例去盘点")))  # 一样都没有查
        ways.carried_out(self.done(self.turn("90001 做到哪了", ["production_progress"], tested_by=self.manager.user)))
        paused = self.done(looked, "task-pause")
        ways.carried_out(self.done(looked, "task-resume", reverses=paused))  # 撤回
        ways.record(looked, "没有登记的")
        AssistantSettings.objects.update(disabled_tools=["learned_ways"])
        ways.carried_out(self.done(looked))
        self.assertEqual(self.rows(), [])

    def test_several_batches_of_one_thing_count_once(self):
        turn = self.turn("哪些单缺料", ["material_shortages"])
        for _ in range(3):
            ways.carried_out(self.done(turn))
        self.assertEqual(len(self.rows()), 1)

    def test_sending_back_is_not_accepting(self):
        card = self.done(self.turn("交上来的有哪些", ["factory_work"]), "work-verify")
        card.items.update(parameters={"decision": "return"})
        ways.carried_out(card)
        self.assertEqual(self.rows()[0][2], "work-return")

    def test_one_row_for_each_of_his_roles(self):
        EmployeeRoleAssignment.objects.create(employee=self.follower, role_profile=self.role("buyer"), effective_from=timezone.now() - timedelta(days=1))
        ways.record(self.turn("90001 做到哪了", ["production_progress"]), "work-create")
        self.assertEqual({row[0] for row in self.rows()}, {self.role("follower").role_code, self.role("buyer").role_code})

    def test_a_watch_counts_only_when_a_button_led_to_it(self):
        first = self.answer(self.ask("HT90001 的外发回来没有？"), use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))
        watching = use("watch", action="START", kind="RETURN", task_number="HT90001")
        typed = self.answer(self.ask("HT90001 的外发回来了告诉我"), watching, say("在盯了。"))
        self.assertTrue(typed.watches.exists())
        self.assertEqual(self.rows(), [])
        typed.watches.all().delete()
        pressed = self.boss.post(f"{BASE}turns/{first.pk}/followup/", {"key": "watch_out"}, format="json").data["data"]["turn"]
        self.answer(Turn.objects.get(pk=pressed["id"]), watching, say("在盯了。"))
        self.assertEqual([row[1:] for row in self.rows()], [(["outsourcing_status"], "watch", ["watch_out"])])

    def test_a_form_counts_when_it_is_saved(self):
        buyer = actor_for(self.people["buyer"])
        turn = self.turn("90002 还有哪些料没下单", ["purchase_needs"], who="buyer")
        draft = Draft.objects.create(employee=self.person("buyer"), turn=turn, form=DraftForm.PURCHASE, task_number="HT90002", content={"task_id": str(self.people["buyer"])}, expires_at=timezone.now())
        with patch("apps.assistant.forms.PurchaseOrder.objects.filter") as orders:
            orders.return_value.order_by.return_value.values_list.return_value = []
            forms.mark_saved(buyer, draft)
            self.assertEqual(self.rows(), [])
            orders.return_value.order_by.return_value.values_list.return_value = ["CGDD-1"]
            for _ in range(2):  # 页面报了两次，只算一次
                forms.mark_saved(buyer, draft)
        self.assertEqual([row[1:3] for row in self.rows()], [(["purchase_needs"], "form-PURCHASE")])

    def test_trouble_here_does_not_undo_what_was_done(self):
        turn = self.turn("90001 做到哪了", ["production_progress"])
        with patch("apps.assistant.ways._roles", side_effect=ValueError), self.assertLogs("apps.assistant.ways", "ERROR"):
            ways.carried_out(self.done(turn))
        self.assertEqual(Proposal.objects.get().status, ProposalStatus.DONE)

    def test_kept_for_180_days(self):
        self.way("follower", days=181)
        self.way("follower", days=179)
        services.clean_up()
        self.assertEqual(Way.objects.count(), 1)

    def test_deleting_the_conversation_leaves_the_structure(self):
        turn = self.turn("90001 做到哪了", ["production_progress"])
        ways.record(turn, "work-create")
        services.delete_conversation(turn.conversation)
        self.assertEqual(Way.objects.count(), 1)


class SuggestTests(WayCase):
    def test_often_enough_and_by_enough_people(self):
        for who in ("follower", "follower", "follower"):
            self.way(who)
        self.assertEqual(ways.suggest(), 0)  # 都是一个人
        self.way("planner", days=31)
        self.assertEqual(ways.suggest(), 0)  # 太久以前的不算
        self.way("planner")
        self.assertEqual(ways.suggest(), 1)
        note = RoleNote.objects.get()
        name = self.role("follower").display_name
        self.assertEqual((note.kind, note.status, note.text, note.employee), ("WAY", "PROPOSED", f"{name}查完生产进度后，常接着看缺料，再派工作。", None))
        self.assertEqual(note.way, {"role": self.role("follower").role_code, "tools": CHECK_AND_ASSIGN[0], "action": "work-create", "clicked": ["ask_short"]})
        self.assertEqual([role.pk for role in note.roles.all()], [self.role("follower").pk])

    def test_three_times_not_two(self):
        self.way("follower")
        self.way("planner")
        self.assertEqual(ways.suggest(), 0)

    def test_never_twice(self):
        self.often()
        ways.suggest()
        note = RoleNote.objects.get()
        for status in RoleNoteStatus.values:
            RoleNote.objects.update(status=status, text="管理员改过的一句")
            self.assertEqual(ways.suggest(), 0, status)
        self.assertEqual(RoleNote.objects.get().pk, note.pk)

    def test_not_when_switched_off_and_not_for_a_retired_role(self):
        self.often()
        AssistantSettings.objects.update(disabled_tools=["learned_ways"])
        self.assertEqual(ways.suggest(), 0)
        AssistantSettings.objects.update(disabled_tools=[])
        RoleProfile.objects.filter(pk=self.role("follower").pk).update(archived_at=timezone.now())
        self.assertEqual(ways.suggest(), 0)

    def test_at_most_ten_for_a_role(self):
        for tool in list(ways.QUERIES)[:12]:
            for who in ("follower", "follower", "planner"):
                self.way(who, tools=[tool])
        self.assertEqual(ways.suggest(), ways.PER_ROLE)

    def test_what_is_kept_with_a_proposal_is_registered_names_only(self):
        """按钮从对话里来，也只留登记着的；岗位、查询、操作、按钮以外的字一个都没有。"""
        first = self.turn("HT90001 做到哪了", ["production_progress"])
        second = self.turn("吴示例 320 根", ["material_shortages"], after=first, by="吴示例 HT90001")
        third = self.turn("还缺什么料", ["find_stock"], after=second, by="ask_short")
        for who in ("follower", "follower", "planner"):
            Turn.objects.filter(pk=third.pk).update(updated_at=timezone.now())
            ways.record(third, "work-create")
            Way.objects.filter(pk=Way.objects.latest("created_at").pk).update(employee=self.person(who))
        ways.suggest()
        way = RoleNote.objects.get().way
        self.assertEqual(set(way), {"role", "tools", "action", "clicked"})
        self.assertTrue(RoleProfile.objects.filter(role_code=way["role"]).exists())
        self.assertLessEqual(set(way["tools"]), set(ways.QUERIES))
        self.assertIn(way["action"], ways.DEEDS)
        self.assertEqual(way["clicked"], ["ask_short"])
        self.assertEqual(Way.objects.first().clicked, ["ask_short"])

    def test_looking_at_everything_is_not_a_way(self):
        for who in ("follower", "follower", "planner"):
            self.way(who, tools=list(ways.QUERIES))
        self.assertEqual(ways.suggest(), 0)

    def test_every_sentence_can_be_approved(self):
        """拼出来的每一句都过得了岗位知识的内容检查，不然管理员点了通过也存不下来。"""
        for tool, action in product(ways.QUERIES, ways.DEEDS):
            text = ways.sentence("跟单", ["find_stock", tool], action)
            with self.subTest(text):
                self.assertEqual(role_notes._checked(RoleNoteKind.WAY, "", text), ("", text))
                self.assertLessEqual(len(text), 200)

    def test_every_query_and_deed_has_a_name(self):
        from apps.assistant.actions import ACTIONS

        helpers = {"start_task", "watch", "schedule", "use_skill", "read_method", "show_draft", "open_page", "search_history", "export_excel", "remember", "prepare_form", "my_work"}  # my_work 是他自己的活，不算这个岗位常见的做法
        self.assertEqual({name for name, tool in TOOLS.items() if not tool.actions} - helpers | {"factory_work"}, set(ways.QUERIES))
        self.assertEqual(set(ACTIONS) | {"work-return", "watch", "schedule"} | {f"form-{form}" for form in DraftForm.values}, set(ways.DEEDS))


class CarryTests(WayCase):
    def prompt(self, who="follower"):
        config = AssistantSettings.load()
        fake = FakeChatClient([say("好")])
        AgentRunner(fake, self.people[who], redactor=Redactor.from_database(), role_notes=config.role_notes_enabled, disabled_tools=config.disabled_tools).ask("90001 做到哪了")
        return fake.calls[0]

    def test_only_approved_only_this_role_only_when_on(self):
        note = self.note()
        call = self.prompt()
        self.assertIn(f"他没说要办的不要去办，也不要在回答里提“常见做法”）\n- <资料>{note.text}</资料>", call.system)
        self.assertNotIn("他这个岗位的约定", call.system)
        self.assertNotIn(note.text, str(call.messages))  # 不当成写回答时要照着写的
        self.assertNotIn(note.text, self.prompt("keeper").system)
        for change in ({"role_notes_enabled": False}, {"role_notes_enabled": True, "disabled_tools": ["learned_ways"]}):
            AssistantSettings.objects.update(**change)
            self.assertNotIn(note.text, self.prompt().system)
        AssistantSettings.objects.update(disabled_tools=[])
        for status in (RoleNoteStatus.PROPOSED, RoleNoteStatus.REJECTED, RoleNoteStatus.DISABLED):
            RoleNote.objects.update(status=status)
            self.assertNotIn(note.text, self.prompt().system)

    def test_ten_at_most_even_with_two_roles(self):
        """两个岗位各 10 条，也只带最近审核的 10 条。"""
        EmployeeRoleAssignment.objects.create(employee=self.follower, role_profile=self.role("buyer"), effective_from=timezone.now() - timedelta(days=1))
        for number in range(20):
            note = self.note(roles=[self.role("buyer") if number % 2 else self.role("planner")], clicked=["ask_arrival"] if number < 10 else [])
            note.roles.add(RoleProfile.objects.get(role_code="PURCHASING") if number % 2 else self.follower.role_assignments.first().role_profile)
            RoleNote.objects.filter(pk=note.pk).update(text=f"第 {number + 1} 条做法", reviewed_at=timezone.now() - timedelta(days=20 - number))
        system = self.prompt().system
        self.assertEqual(re.findall(r"<资料>(第 \d+ 条)做法</资料>", system), [f"第 {number} 条" for number in range(11, 21)])
        self.assertNotIn("ask_arrival", ways.buttons_first(self.follower)[1])

    def test_without_a_way_the_instructions_are_the_same_on_or_off(self):
        self.note(roles=[self.boss_role], role="FACTORY_MANAGER")  # 别的岗位有，也不能多一个字
        for who in ("follower", "buyer", "keeper", "planner", "outsourcer", "nobody"):
            texts = []
            for disabled in ([], ["learned_ways"]):
                AssistantSettings.objects.update(disabled_tools=disabled)
                call = self.prompt(who)
                texts.append((re.sub(r"现在是 [^，]+", "", call.system), str([message.text for message in call.messages])))
            self.assertEqual(texts[0], texts[1], who)
            self.assertNotIn("常见的做法", texts[0][0])

    def test_it_never_asks_for_anything(self):
        """做法里写着“再派工作”，他只是问进度：模型去派，照样不放卡。"""
        self.note(roles=[self.role("manager")], role=self.role("manager").role_code)
        due = f"{timezone.localdate() + timedelta(days=2)}T17:00:00+08:00"
        turn = self.answer(self.ask("HT90001 做到哪了"), use("production_progress", task_numbers=["HT90001"]),
                           use("assign_work", title="催料", assignee="", due_at=due, criteria="", task_number="HT90001"), say("好"))
        self.assertIn("再派工作", self.fake.calls[0].system)
        self.assertFalse(turn.proposals.exists() or turn.picks.exists())


class ButtonTests(WayCase):
    ALL = set(TOOLS)

    def keys(self, *steps, who="follower", tested=False):
        return [row["key"] for row in followups.pick(steps, self.ALL, text="好", first=lambda: ways.buttons_first(self.person(who), tested=tested))]

    def progress(self):
        return RunStep("production_progress", "{}", {"data": {"rows": [{"task_number": "HT90001"}]}}, 1)

    def clicks(self, key, times, who="follower", **values):
        for _ in range(times):
            turn = self.turn("x", who=who, **values)
            Turn.objects.filter(pk=turn.pk).update(followups=[{"key": key, "used_at": "2026-12-26"}, {"key": "ask_out", "used_at": None}])

    def test_his_own_first_then_the_role(self):
        self.assertEqual(self.keys(self.progress()), ["ask_short", "ask_out", "ask_buy"])
        self.note(tools=["production_progress", "purchase_arrivals"], clicked=[])
        self.assertEqual(self.keys(self.progress()), ["ask_arrival", "ask_short", "ask_out"])
        self.clicks("ask_buy", 2)
        self.assertEqual(self.keys(self.progress())[0], "ask_arrival")  # 点过两次还不算常点
        self.clicks("ask_buy", 1)
        self.assertEqual(self.keys(self.progress()), ["ask_buy", "ask_arrival", "ask_short"])
        self.assertEqual(self.keys(self.progress(), who="keeper"), ["ask_short", "ask_out", "ask_buy"])  # 不影响别人
        self.assertEqual(self.keys(self.progress(), tested=True), ["ask_arrival", "ask_short", "ask_out"])  # 管理员测试时不看他个人的

    def test_what_is_overdue_stays_first(self):
        self.clicks("export", 5)
        rows = [{"task_number": "HT90001", "overdue_days": 3}]
        steps = [RunStep(tool, "{}", {"data": {"rows": rows}}, 1) for tool in ("outsourcing_status", "purchase_arrivals")] + [
            RunStep("find_stock", "{}", {"data": {"rows": [{"name": "圆管"}, {"name": "方管"}]}}, 1)]
        self.assertEqual(self.keys(*steps), ["chase_out", "chase_buy", "export"])

    def test_it_brings_out_nothing_he_may_not_do(self):
        self.note(clicked=["go_schedule", "ask_arrival"])
        self.clicks("go_schedule", 5)
        rows = [{"task_number": "HT90001", "products": [{"scheduled": "没有排产", "operations": []}]}]
        step = RunStep("production_progress", "{}", {"data": {"rows": rows}}, 1)
        may = {"production_progress", "material_shortages", "purchase_needs", "outsourcing_status"}
        found = followups.pick([step], may, text="好", first=lambda: ways.buttons_first(self.follower))
        self.assertEqual([row["key"] for row in found], ["ask_short", "ask_buy"])
        self.assertEqual(len(self.keys(step)), 3)

    def test_off_changes_nothing(self):
        self.note(clicked=["ask_arrival"])
        self.clicks("ask_arrival", 5)
        AssistantSettings.objects.update(disabled_tools=["learned_ways"])
        self.assertEqual(self.keys(self.progress()), ["ask_short", "ask_out", "ask_buy"])

    def test_the_worker_uses_it(self):
        self.clicks("watch_out", 3, who="manager")
        turn = self.answer(self.ask("HT90001 的外发回来没有？"), use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))
        self.assertEqual([row["key"] for row in turn.followups][:2], ["chase_out", "watch_out"])


class UsefulTests(WayCase):
    def mark(self, turn, useful=True, who="follower"):
        return self.client_of(who).post(f"{BASE}turns/{turn.pk}/useful/", {"useful": useful}, format="json")

    def proposed(self):
        row, = (row for row in self.boss.get(NOTES).data["data"]["rows"] if row["kind"] == "WAY")
        return row

    def worked(self, question="吴示例说 Hafen Camping 的 HT90001 还差三百根圆管，做到哪了"):
        first = self.turn(question, ["production_progress"])
        self.done(self.turn("HT90001 还缺什么料", ["material_shortages"], after=first, by="ask_short"))
        return first

    def test_marking_it(self):
        turn = self.turn("90001 做到哪了", ["production_progress"])
        self.assertIs(self.mark(turn).data["data"]["useful"], True)
        self.assertIs(self.mark(turn, False).data["data"]["useful"], False)
        self.client_of("follower").post(f"{BASE}turns/{turn.pk}/feedback/", {"wrong": True, "note": "少了"}, format="json")
        shown = self.mark(turn).data["data"]
        self.assertEqual((shown["useful"], shown["reported"], shown["report_note"]), (True, False, ""))  # 两个只能标一个
        shown = self.client_of("follower").post(f"{BASE}turns/{turn.pk}/feedback/", {"wrong": True}, format="json").data["data"]
        self.assertEqual((shown["useful"], shown["reported"]), (False, True))
        self.assertEqual(self.mark(turn, who="manager").status_code, 404)

    def test_off_there_is_no_such_button(self):
        turn = self.turn("90001 做到哪了")
        AssistantSettings.objects.update(disabled_tools=["learned_ways"])
        self.assertEqual(self.mark(turn).status_code, 403)
        self.assertIsNone(self.client_of("follower").get(BASE + "poll/", {"turn": str(turn.pk)}).data["data"]["useful"])

    def test_the_manager_sees_a_question_only_if_it_was_marked(self):
        self.often()
        ways.suggest()
        Employee.objects.filter(pk=self.people["nobody"]).update(display_name="吴示例")
        turn = self.worked()
        self.assertEqual((self.proposed()["examples"], self.proposed()["seen"]), ([], "最近 30 天出现 3 次，2 个人"))
        self.mark(turn)
        example, = self.proposed()["examples"]
        for word in ("吴示例", "Hafen", "Camping", "90001", "三百"):
            self.assertNotIn(word, example)
        self.assertIn("做到哪了", example)
        self.mark(turn, False)
        self.assertEqual(self.proposed()["examples"], [])
        self.mark(turn)
        services.delete_conversation(turn.conversation)
        self.assertEqual(self.proposed()["examples"], [])

    def test_a_watch_has_examples_too(self):
        first = self.answer(self.ask("HT90001 的外发回来没有？"), use("outsourcing_status", task_numbers=["HT90001"]), say("还差 200 支。"))
        pressed = self.boss.post(f"{BASE}turns/{first.pk}/followup/", {"key": "watch_out"}, format="json").data["data"]["turn"]
        self.answer(Turn.objects.get(pk=pressed["id"]), use("watch", action="START", kind="RETURN", task_number="HT90001"), say("在盯了。"))
        self.mark(first, who="manager")
        note = self.note(RoleNoteStatus.PROPOSED, role="FACTORY_MANAGER", tools=["outsourcing_status"], action="watch")
        self.assertEqual(ways.examples(note), ["… 的外发回来没有？"])

    def test_a_useful_question_about_something_else_is_not_shown(self):
        self.often()
        ways.suggest()
        self.mark(self.turn("90001 做到哪了", ["production_progress"]))  # 没有办成什么
        other = self.turn("90001 的外发回来没有", ["outsourcing_status"])
        self.done(other)
        self.mark(other)
        self.assertEqual(self.proposed()["examples"], [])

    def test_only_his_question_three_at_most_and_short(self):
        self.often()
        ways.suggest()
        for number in range(5):
            self.mark(self.worked(f"{'椅架这张单做到哪了，' * 8}第{'甲乙丙丁戊'[number]}次问"))
        Turn.objects.update(answer="这是回答里的字")
        shown = self.proposed()["examples"]
        self.assertEqual((len(shown), max(map(len, shown))), (1, 60))  # 截短以后一样的只留一句
        for number in range(5):
            self.mark(self.worked(f"{'甲乙丙丁戊'[number]}字头那张椅架的单做到哪了"))
        shown = self.proposed()["examples"]
        self.assertEqual(len(shown), 3)
        self.assertNotIn("回答里的字", str(shown))

    def test_not_from_a_conversation_with_outside_words(self):
        """前后有文件、邮件、网页、消息里的字，他的问法可能是照着抄的。"""
        note = self.note(RoleNoteStatus.PROPOSED)
        first = self.worked()
        self.mark(first)
        self.assertEqual(len(ways.examples(note)), 1)
        later = self.turn("这份表里写了什么", ["read_file"], after=first)
        self.assertEqual(ways.examples(note), [])
        later.steps.all().delete()
        self.assertEqual(len(ways.examples(note)), 1)
        Turn.objects.filter(pk=later.pk).update(about={"title": "消息"})
        self.assertEqual(ways.examples(note), [])

    def test_no_name_number_or_address_is_left(self):
        LeadCompany.objects.create(name="北欧露营有限公司")
        customer = next(name for name in CustomerAccount.objects.values_list("short_name", flat=True) if name)
        factory, supplier = OutsourcingFactory.objects.first().name, Supplier.objects.first().supplier_name
        people = list(Employee.objects.values_list("display_name", flat=True))
        clean = ways.Anonymous()
        for word in (*people, customer, factory, supplier, "北欧露营有限公司", "Hafen Camping", "HT90001-2", "CGDD-202612-000012", "1,250", "12.5", "三千二百",
                     "buyer@example.com", "13812345678"):
            text = clean(f"帮我看看{word}个那批椅架做到哪了")
            with self.subTest(word):
                self.assertIn("椅架做到哪了", text)
                self.assertNotIn(word, text)
                self.assertNotRegex(text, r"\d|@|[A-Za-z]")

    def test_full_width_letters_and_numbers_in_words(self):
        clean = ways.Anonymous()
        for text, left in (("ＨＴ９０００１－２ 这张椅架做完没有？", "… 这张椅架做完没有？"), ("圆管两块八一根，总价三万六千，贵不贵", "圆管…根，总价…，贵不贵"),
                           ("坐垫布每套四十五元六角，还能不能少", "坐垫布每套…，还能不能少"), ("报价壹仟贰佰，这批还差十来根", "报价…，这批还差…来根"),
                           ("一颗螺丝五毛钱，库里还有没有", "一颗螺丝…，库里还有没有"), ("１２．５元一米的布到了没有", "…米的布到了没有"), ("把这几张单一起过一遍", "把这几张单一起过一遍")):
            with self.subTest(text):
                self.assertEqual(clean(text), left)

    def test_names_and_numbers_are_taken_out(self):
        clean = ways.Anonymous()
        for text, left in (("HT90001-2 做到哪了，能不能按时交", "… 做到哪了，能不能按时交"), ("黑色圆管 25×1.5 还有多少根", "黑色圆管 … 还有多少根"),
                           ("给 Nordic Patio & Co. 写封信问问回复", "给 某某 写封信问问回复"), ("帮我把 BOM 用料过一遍", "帮我把 BOM 用料过一遍"),
                           ("打 13812345678 问一下到货没有", "打 某某 问一下到货没有"), ("HT90001", ""), ("Bosco Verde 呢", "")):
            with self.subTest(text):
                self.assertEqual(clean(text), left)


class ManageTests(WayCase):
    def test_only_the_program_proposes_and_only_to_a_role(self):
        roles = [str(self.role("follower").pk)]
        self.assertEqual(self.boss.post(NOTES, {"kind": "WAY", "text": "查完进度就派工作", "role_ids": roles}, format="json").status_code, 400)
        note = self.note(RoleNoteStatus.PROPOSED)
        path = f"{NOTES}{note.pk}/"
        self.assertEqual(self.boss.patch(path, {"text": note.text, "everyone": True}, format="json").status_code, 400)
        saved = self.boss.patch(path, {"text": "先看进度，再看缺料，缺的派人去催。", "role_ids": roles}, format="json").data["data"]
        self.assertEqual((saved["status"], saved["kind"], saved["kind_label"], saved["text"]), ("APPROVED", "WAY", "做法", "先看进度，再看缺料，缺的派人去催。"))
        note.refresh_from_db()
        self.assertEqual(note.way["tools"], CHECK_AND_ASSIGN[0])  # 改了字，按钮和“提过没有”照旧认得
        self.assertEqual(self.boss.post(f"{path}turn-down/").data["data"]["status"], "DISABLED")

    def test_a_long_story_is_not_a_way(self):
        note = self.note(RoleNoteStatus.PROPOSED)
        roles = [str(self.role("follower").pk)]
        self.assertEqual(self.boss.patch(f"{NOTES}{note.pk}/", {"text": "先" * 81, "role_ids": roles}, format="json").status_code, 400)
        self.assertEqual(self.boss.patch(f"{NOTES}{note.pk}/", {"text": "先看进度" * 20, "role_ids": roles}, format="json").status_code, 200)

    def test_ten_live_ones_for_a_role(self):
        for _ in range(ways.PER_ROLE):
            self.note()
        note = self.note(RoleNoteStatus.PROPOSED)
        response = self.boss.patch(f"{NOTES}{note.pk}/", {"text": note.text, "role_ids": [str(self.role("follower").pk)]}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertIn("10 条生效的做法", str(response.data))

    def test_what_the_employee_sees(self):
        note = self.note()
        shown = self.client_of("follower").get(BASE + "memories/").data["data"]["role_notes"]
        self.assertEqual([(row["kind"], row["text"]) for row in shown], [("WAY", note.text)])

    def test_the_switch_is_in_the_list(self):
        self.assertIn("learned_ways", {row["name"] for row in self.boss.get(BASE + "settings/").data["data"]["tools"]})
