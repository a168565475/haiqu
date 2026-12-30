"""手机上批工价要看的：等我批的一行一份，点开是一份。谁能批、轮到谁，和工价方案页是同一套。"""
import uuid
from copy import copy
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ..models import WageScheme, WageSchemeEvent
from .test_wage_final_approval import API, WageApprovalCase


class ApprovalCardCase(WageApprovalCase):
    def person_who(self, code, name, *actions):
        """不是超级管理员，只有这几项工价权限的人。"""
        user, _ = self.person(code, name)
        get_user_model().objects.filter(pk=user.pk).update(is_superuser=False)
        user = get_user_model().objects.get(pk=user.pk)
        user.user_permissions.set(Permission.objects.filter(content_type__app_label="workshop_reporting", codename__in=actions))
        return user

    def get(self, user, path, expected=200):
        self.client.force_authenticate(user)
        response = self.client.get(f"{API}{path}/")
        self.assertEqual(response.status_code, expected, response.data)
        return response.data["data"] if expected == 200 else response.data["error"]

    def inbox(self, user):
        return self.get(user, "approval-inbox")

    def waiting(self, user):
        data = self.inbox(user)
        self.assertEqual(data["count"], len(data["rows"]))
        return [row["id"] for row in data["rows"]]

    def card(self, user, pk=None):
        return self.get(user, f"{pk or self.pk}/approval-card")

    def duplicate(self, instance, **fields):
        other = copy(instance)
        other.pk = uuid.uuid4()
        for field, value in fields.items():
            setattr(other, field, value)
        other.save(force_insert=True)
        return other

    def sibling(self, name, quantity=100):
        """同一张任务单再来一款产品：(任务单行, 排产, BOM 分区)。"""
        number = self.product_line.production_task.products.count() + 1
        line = self.duplicate(self.product_line, line_number=number, color_name_snapshot="藏青", quantity=quantity, product_name_snapshot=name)
        plan = self.duplicate(self.schedule_product, product_line=line, line_number=number, planned_quantity=quantity,
                              source_quantity_snapshot=quantity)
        self.duplicate(self.schedule_product.crafts.get(), schedule_product=plan)
        bom = self.duplicate(self.bom, bom_number=f"BOM-WG-{number}", product_line=line, order_quantity=quantity)
        return line, plan, self.duplicate(self.metal_bom_line.section, bom=bom)

    def another(self, name):
        """再来一款产品，自己一份工价。"""
        self.client.force_authenticate(self.user)
        line, plan, section = self.sibling(name)
        pipe = self.duplicate(self.metal_bom_line, section=section, component_identity=uuid.uuid4())
        payload = dict(self.scheme_payload(), product_line_id=str(line.pk), schedule_product_id=str(plan.pk))
        payload["lines"][0]["bom_line_id"] = str(pipe.pk)
        created = self.client.post(API, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.pk = created.data["data"]["id"]
        self.assertEqual(self.act(self.user, "submit").status_code, 200)
        return self.pk

    def whole_order(self):
        """两个款色一起定价，共用一道切管，第二款多一道短管。返回整单那一份、另一款那一份。"""
        self.product_line.__class__.objects.filter(pk=self.product_line.pk).update(product_name_snapshot="月亮椅")
        _, plan, section = self.sibling("露营椅", 150)
        self.duplicate(self.metal_bom_line, section=section, component_identity=uuid.uuid4())
        short = self.duplicate(self.metal_bom_line, section=section, line_number=2, cutting_length_mm=460, component_identity=uuid.uuid4())
        context = self.client.get("/api/v1/workshop-reporting/context/", {
            "task_scope": "1", "schedule_product_id": plan.pk, "craft_id": self.craft.pk}).data["data"]
        payload = dict(self.scheme_payload(), task_scope=True, task_member_ids=context["task_member_ids"])
        payload["lines"].append(dict(payload["lines"][0], bom_line_id=str(short.pk), declared_price="1.0000"))
        created = self.client.post(API, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.pk = created.data["data"]["id"]
        self.assertEqual(self.act(self.user, "submit").status_code, 200)
        return self.pk, str(WageScheme.objects.filter(task_column__group_id=self.pk).exclude(pk=self.pk).get().pk)


class ApprovalInboxTests(ApprovalCardCase):
    def test_a_row_says_what_he_needs_to_recognise_it(self):
        self.submitted(unit_price="0.04", times_per_product=3)
        self.assertEqual(self.inbox(self.factory_manager()), {"count": 1, "rows": [{
            "id": self.pk, "product_name": "工价测试产品", "workshop_name": "金工车间", "task_number": "HT-WG-001",
            "submitted_by": "工价测试管理员", "submitted_on": str(timezone.localdate()), "per_piece_total": "0.12", "is_change": False}]})

    def test_each_one_sees_what_waits_for_him_and_only_that(self):
        self.appoint()
        self.submitted()
        self.demote(self.boss_user)
        boss = get_user_model().objects.get(pk=self.boss_user.pk)
        manager, director = self.factory_manager(), self.person_who("wage-director", "车间主任", "view_wagescheme", "view_all_wagescheme")

        def seen():
            return [self.waiting(user) for user in (manager, boss, director, self.other_user)]
        self.assertEqual(seen(), [[self.pk], [], [], [self.pk]])
        self.act(manager, "approve")
        self.assertEqual(seen(), [[], [self.pk], [], [self.pk]])
        self.act(boss, "approve")
        self.assertEqual(seen(), [[], [], [], []])

    def test_he_is_shown_only_what_he_can_really_approve(self):
        """指定了终审人、却没给他审批工价的权限：批准那个接口不让他办，这里就不列给他。"""
        self.appoint()
        self.submitted()
        self.act(self.user, "approve")
        self.boss_user.__class__.objects.filter(pk=self.boss_user.pk).update(is_superuser=False)
        boss = get_user_model().objects.get(pk=self.boss_user.pk)
        boss.user_permissions.set(Permission.objects.filter(content_type__app_label="workshop_reporting",
                                                            codename__in=("view_wagescheme", "view_all_wagescheme")))
        self.assertEqual(self.waiting(boss), [])
        self.assertFalse(self.card(boss)["can_decide"])
        self.assertEqual(self.act(boss, "approve").status_code, 403)

    def test_the_earliest_submitted_comes_first(self):
        first, second, third = self.submitted()["id"], self.another("打弯"), self.another("冲孔")
        for pk, days in ((first, 1), (second, 3), (third, 2)):
            WageSchemeEvent.objects.filter(scheme_id=pk, action="SUBMITTED").update(created_at=timezone.now() - timedelta(days=days))
        self.assertEqual(self.waiting(self.user), [second, third, first])
        # 退回来重新交的，按最近那一次交的算
        self.pk = second
        self.act(self.user, "return", {"comment": "高了"})
        self.act(self.user, "submit")
        self.assertEqual(self.waiting(self.user), [third, first, second])

    def test_a_whole_order_is_one_row(self):
        leader, _ = self.whole_order()
        row, = self.inbox(self.user)["rows"]
        self.assertEqual((row["id"], row["product_name"], row["per_piece_total"]), (leader, "月亮椅、露营椅", "3.345"))
        self.assertEqual(Decimal(self.get(self.user, leader)["declared_total"]), Decimal(row["per_piece_total"]))

    def test_a_change_is_marked(self):
        self.submitted()
        self.act(self.user, "approve")
        payload = self.scheme_payload()
        payload["lines"][0].update(previous_price="2.3450", declared_price="2.5000")
        etag = self.client.get(f"{API}{self.pk}/")["ETag"]
        changed = self.client.post(f"{API}{self.pk}/change/", payload, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(changed.status_code, 201, changed.data)
        self.pk = changed.data["data"]["id"]
        self.act(self.user, "submit")
        row, = self.inbox(self.user)["rows"]
        self.assertEqual((row["is_change"], row["per_piece_total"]), (True, "2.50"))
        card = self.card(self.user)
        self.assertEqual((card["is_change"], card["lines"][0]["previous_price"], card["lines"][0]["price"]), (True, "2.345", "2.50"))

    def test_more_schemes_do_not_mean_more_queries(self):
        def queries():
            self.inbox(self.user)
            with CaptureQueriesContext(connection) as seen:
                self.inbox(self.user)
            return len(seen)
        self.whole_order()
        one = queries()
        for name in ("打弯", "冲孔", "焊接"):
            self.another(name)
        self.assertEqual(len(self.waiting(self.user)), 4)
        self.assertEqual(queries(), one)

    def test_looking_is_needed_first(self):
        nobody = self.person_who("wage-nobody", "没权限的人")
        self.submitted()
        self.get(nobody, "approval-inbox", 403)
        self.get(nobody, f"{self.pk}/approval-card", 403)


class ApprovalCardTests(ApprovalCardCase):
    def test_the_card_says_everything_and_its_etag_approves(self):
        self.submitted(unit_price="0.6", times_per_product=2)
        card = self.card(self.user)
        event, = card.pop("events")
        line, = card.pop("lines")
        etag = card.pop("etag")
        today = str(timezone.localdate())
        self.assertEqual(card, {"id": self.pk, "can_decide": True, "standing": "", "product_name": "工价测试产品",
            "workshop_name": "金工车间", "task_number": "HT-WG-001", "submitted_by": "工价测试管理员", "submitted_on": today,
            "remark": "测试方案", "is_change": False, "per_piece_total": "1.20", "order_total": "240"})
        detail = self.get(self.user, self.pk)
        row, = detail["lines"]
        self.assertEqual(line, {"id": row["id"], "name": "切管", "price": "1.20", "unit_price": "0.60", "times": 2, "previous_price": "2.00",
            "note": f"{row['display_label']} · 按定位线精准下料 · 首件确认后批量制作"})
        self.assertEqual({key: event[key] for key in ("actor", "action", "on", "comment")},
                         {"actor": "工价测试管理员", "action": "提交", "on": today, "comment": ""})
        self.assertEqual(self.client.get(f"{API}{self.pk}/")["ETag"], etag)
        approved = self.client.post(f"{API}{self.pk}/approve/", {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(self.client.post(f"{API}{self.pk}/approve/", {}, format="json", HTTP_IF_MATCH=etag).status_code, 412)

    def test_money_drops_the_extra_zeros(self):
        self.submitted()
        for price, shown, order in (("0.6", "0.60", "120"), ("4.65", "4.65", "930"), ("0.125", "0.125", "25"), ("3", "3.00", "600"),
                                    ("0.0375", "0.0375", "7.5"), ("120", "120.00", "24000")):  # 100 件，每件 2 根
            with self.subTest(price=price):
                self.line().update(declared_price=price, previous_price=price)
                card = self.card(self.user)
                line, = card["lines"]
                self.assertEqual((line["price"], line["times"], card["per_piece_total"], card["order_total"]), (shown, 1, shown, order))
                self.assertIsNone(line["previous_price"])  # 和现价一样，不算改过

    def line(self):
        from ..models import WageSchemeLine
        return WageSchemeLine.objects.filter(scheme_id=self.pk)

    def test_an_order_total_that_cannot_be_worked_out_is_left_empty(self):
        self.submitted()
        self.line().update(required_quantity_snapshot=None)
        self.assertIsNone(self.card(self.user)["order_total"])

    def test_a_job_no_longer_used_is_not_listed(self):
        self.submitted()
        line = self.line().get()
        self.duplicate(line, line_number=2, status="VOID", declared_price=Decimal("9"),
                       work_item=self.duplicate(line.work_item, identity_key="void", display_name="作废的"))
        card = self.card(self.user)
        self.assertEqual((len(card["lines"]), card["per_piece_total"]), (1, "2.345"))

    def test_any_colour_opens_the_same_whole_order_and_one_approval_settles_all(self):
        leader, member = self.whole_order()
        card = self.card(self.user, member)
        self.assertEqual(card, self.card(self.user, leader))
        self.assertEqual((card["id"], card["product_name"], [line["price"] for line in card["lines"]], card["per_piece_total"]),
                         (leader, "月亮椅、露营椅", ["2.345", "1.00"], "3.345"))
        approved = self.client.post(f"{API}{card['id']}/approve/", {}, format="json", HTTP_IF_MATCH=card["etag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(set(WageScheme.objects.values_list("status", flat=True)), {"APPROVED"})
        self.assertEqual(self.waiting(self.user), [])

    def test_it_says_where_it_stands_when_it_is_not_his_turn(self):
        self.appoint()
        self.submitted()
        manager = self.factory_manager()
        looker = self.person_who("wage-looker", "看的人", "view_wagescheme", "view_all_wagescheme")

        def standing(user):
            card = self.card(user)
            return card["can_decide"], card["standing"]
        self.assertEqual(standing(looker), (False, "等厂长批准"))
        self.act(manager, "approve")
        self.assertEqual(standing(manager), (False, "等总经理批准"))
        self.act(self.boss_user, "return", {"comment": "单价高了"})
        self.assertEqual(standing(manager), (False, "已退回"))
        self.act(self.user, "submit")
        self.act(self.user, "withdraw")
        self.assertEqual(standing(manager), (False, "已撤回"))
        self.act(self.user, "submit")
        self.act(manager, "approve")
        self.act(self.boss_user, "approve")
        self.assertEqual(standing(manager), (False, "已批准"))

    def test_the_record_is_newest_first_with_the_reason(self):
        """只记送审以来的几步：建单、改单不列。"""
        self.appoint()
        self.submitted()
        manager = self.factory_manager()
        self.act(manager, "approve")
        self.act(self.boss_user, "return", {"comment": "单价高了"})
        self.assertEqual([(row["actor"], row["action"], row["comment"]) for row in self.card(manager)["events"]], [
            ("测试总经理", "退回", "单价高了"), ("测试厂长", "批准", ""), ("工价测试管理员", "提交", "")])

    def test_dates_are_local(self):
        self.submitted()
        late = datetime(2026, 12, 28, 23, 30, tzinfo=timezone.get_current_timezone())
        WageSchemeEvent.objects.filter(scheme_id=self.pk, action="SUBMITTED").update(created_at=late)
        card = self.card(self.user)
        self.assertEqual((card["submitted_on"], card["events"][0]["on"], self.inbox(self.user)["rows"][0]["submitted_on"]), ("2026-12-28",) * 3)
