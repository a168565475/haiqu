"""他说的单号对成完整的：只说 90001 也认得；说了、模型没带上的，程序从他这一问里补。宁可放选项卡，也不能填错单。"""
import json
from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from apps.assistant import task_numbers
from apps.assistant.memory import Said
from apps.assistant.models import Draft, Pick, Proposal, Watch
from apps.assistant.tools import execute_tool
from apps.production_tasks.models import ProductionTask

from .test_asks import PickCase


class NumberCase(PickCase):
    def go(self, tool, words, who="manager", *, picks=True, on_page="", mask=lambda text: text, **args):
        words = (words,) if isinstance(words, str) else words
        return execute_tool(self.people[who], tool, json.dumps(args, ensure_ascii=False), said=Said(mask, words, page=on_page), picks=picks).result

    def pause(self, words, who="manager", **args):
        return self.go("change_task", words, who, change="PAUSE", **{"reason": words if isinstance(words, str) else words[-1], **args})

    def options(self, field="task_numbers"):
        return [row["value"] for row in next(row for row in Pick.objects.latest("created_at").fields if row["name"] == field)["rows"]]


class OnlyDigitsTests(NumberCase):
    """模型照抄了 90001。"""

    def test_queries_take_the_digits(self):
        for tool, who, number in (("outsourcing_status", "outsourcer", "HT90001"), ("purchase_arrivals", "buyer", "HT90002"), ("material_shortages", "manager", "HT90001"),
                                  ("bom_lines", "planner", "HT90001"), ("purchase_needs", "buyer", "HT90002"), ("production_progress", "planner", "HT90001")):
            with self.subTest(tool):
                full, digits = (self.go(tool, "看一下", who, task_numbers=[text]) for text in (number, number[2:]))
                self.assertEqual({**full, "as_of": ""}, {**digits, "as_of": ""})
                self.assertNotIn("没有查到生产任务", str(digits))

    def test_both_parts_of_a_split_order_are_looked_up(self):
        result = self.go("production_progress", "90003 做到哪了", "planner", task_numbers=["90003"])
        self.assertEqual({row["task_number"] for row in result["data"]}, {"HT90003-1", "HT90003-2"})

    def test_what_he_cannot_see_stays_not_found(self):
        """外协看不到 90002：和没有这张单说得一样，不能透露有。"""
        hidden, unknown = (str(self.go("outsourcing_status", "看一下", "outsourcer", task_numbers=[text])).replace(text, "X") for text in ("90002", "98765"))
        self.assertEqual(hidden.split("'as_of'")[1][25:], unknown.split("'as_of'")[1][25:])
        self.assertIn("没有查到生产任务", hidden)

    def test_the_whole_number_has_to_match(self):
        for text in ("0001", "9000", "900011"):
            self.assertIn(f"没有查到生产任务 {text}", str(self.go("production_progress", "看一下", "planner", task_numbers=[text])), text)

    def test_two_orders_with_the_same_digits_are_left_alone(self):
        ProductionTask.objects.filter(task_number="HT90002").update(task_number="HQ90001")
        self.assertIn("没有查到生产任务 90001", str(self.go("production_progress", "90001 做到哪了", "planner", task_numbers=["90001"])))

    def test_deeds_take_the_digits(self):
        self.assertEqual(self.pause("90001 先暂停，等螺丝", task_numbers=["90001"], reason="等螺丝")["data"]["card"], "暂停生产任务 HT90001")
        self.assertEqual(self.go("prepare_form", "90001 开金工的领料单", form="ISSUE", workshop="METAL", task_number="90001")["data"]["task_number"], "HT90001")
        self.assertEqual(self.go("watch", "90001 喷塑回齐了喊我", "outsourcer", action="START", kind="RETURN", task_number="90001")["data"]["watching"][:7], "HT90001")

    def test_a_number_he_never_said_is_still_refused(self):
        """补了 HT，也要照他说的数字比：他没说过的照旧不算。"""
        result = self.pause("那张单先暂停，等螺丝", task_numbers=["90001"], reason="等螺丝")
        self.assertIn("他没有说过 HT90001", result["data"]["why"])
        self.assertFalse(Proposal.objects.exists())

    def test_opening_a_record_by_its_digits(self):
        for page, who in (("生产任务单", "manager"), ("外发单", "outsourcer"), ("采购单", "buyer")):
            number = "HT90002" if page == "采购单" else "HT90001"
            with self.subTest(page):
                full, digits = (self.go("open_page", f"打开 {number[2:]}", who, page=page, number=text)["data"] for text in (number, number[2:]))
                self.assertEqual(full, digits)
        listed = self.go("open_page", "看 90001 的计划排产", page="计划排产", search="90001", now=True)["data"]
        self.assertIn("90001", listed["page"])
        self.assertNotIn("HT", listed["page"])  # 清单页的搜索词原样交过去

    def test_typing_only_digits_on_the_card(self):
        _, pick = self.asked("有张单先暂停，等螺丝", "change_task", change="PAUSE", reason="等螺丝", his_words="有张单先暂停")
        self.assertEqual(self.choose(pick, task_numbers={"text": "90001"}).status_code, 200)
        self.assertEqual([row.title for row in Proposal.objects.latest("created_at").items.all()], ["HT90001"])


class LeftOutTests(NumberCase):
    """他说了，模型没有带给工具。"""

    def test_the_number_in_his_words_is_used(self):
        for words, reason in (("螺丝都晚五天了，折叠椅90001先搁一搁，别往下做了", "螺丝都晚五天了"), ("折叠椅那张90001，给我转成暂停，缺螺丝", "缺螺丝"), ("HT90001 先停工，缺螺丝", "缺螺丝"),
                              ("９０００１先停一停，缺螺丝", "缺螺丝"), ("90001给我按个暂停，得等那批喷塑件", "得等那批喷塑件")):
            with self.subTest(words):
                self.assertEqual(self.pause(words, reason=reason, his_words=words[:20])["data"].get("card"), "暂停生产任务 HT90001", words)
        for words, workshop in (("折叠椅HT90001，金工那份料开个单，我去仓库领", "METAL"), ("90001金工这边照计划领，给我开张领料的条子", "METAL")):
            self.assertEqual(self.go("prepare_form", words, form="ISSUE", workshop=workshop, his_words=words)["data"]["task_number"], "HT90001")
        self.assertEqual(self.go("watch", "90002那600米坐垫布一到仓库就跟我说一声", "buyer", action="START", kind="ARRIVAL", material="坐垫布")["data"]["watching"][:7], "HT90002")

    def test_every_deed_with_a_number(self):
        today = timezone.localdate()
        spray = self.go("create_tube_order", "明天送后天收，90008前脚管跟后脚管交给示例明亮喷塑厂喷，给我录一单", "outsourcer", his_words="给我录一单",
                        parts=[{"name": "前脚管"}, {"name": "后脚管"}], factory="示例明亮喷塑厂", dispatch_date=(today + timedelta(days=1)).isoformat(), return_date=(today + timedelta(days=2)).isoformat())
        self.assertEqual(spray["data"].get("card"), "建喷塑外发单 HT90008", spray)
        plan = self.go("create_schedule", "90006给我排进去，先金工再装配", "planner", crafts=["金工", "装配"], his_words="90006给我排进去")
        self.assertNotIn("哪张单", plan["data"]["asks"])
        self.assertEqual(Pick.objects.latest("created_at").given["task_number"], "HT90006")

    def test_what_cannot_be_done_is_said_at_once(self):
        """已经停了的还叫停：直接说已经停了，不拿别的单给他选。"""
        self.assertIn("HT90004 已经暂停了", self.pause("90004 先停一停，等客户", reason="等客户")["error"])
        self.assertFalse(Pick.objects.exists())

    def test_not_asking_for_it_still_gives_no_card(self):
        for words in ("90001 停了没有", "90001都超三天了还停啥呀，照原计划往下干", "90001 要不要先停"):
            self.assertIn("没有明说", str(self.pause(words)), words)
        self.assertFalse(Pick.objects.exists() or Proposal.objects.exists())

    def test_two_numbers_are_not_guessed(self):
        for words in ("90001 缺螺丝，先把 90002 停了", "HT90001 和 90002 挑一张先停，缺螺丝"):
            self.assertIn("哪几张", self.pause(words, reason="缺螺丝")["data"]["asks"], words)
            self.assertIn("HT90002", self.options())

    def test_a_number_that_is_not_the_one(self):
        for words in ("不是90001，是另外那张先停，缺螺丝", "除了90001都先停，缺螺丝", "照90001那样也先停一张，缺螺丝", "跟90001一样，再停一张，缺螺丝", "从90001挪点螺丝过来，先暂停，缺螺丝"):
            self.assertNotIn("card", self.pause(words, reason="缺螺丝").get("data", {}), words)
        self.assertFalse(Proposal.objects.exists())

    def test_the_number_is_only_the_reason(self):
        """单号说的是原因，要办的是另一张：按品名、客户名指的，或者说“那单、另一张”。"""
        for words in ("90001 缺螺丝做不了，先把藤编沙发那单停了", "90001 缺螺丝做不了，先把沙发停了", "90001 缺螺丝做不了，Lakeview 的先停了", "90001那批货占着喷塑线，先把休闲桌停了",
                      "90001那单的料还没到，另一张先停了", "90001的螺丝还没来，先把那张停了", "90001还在等喷塑，先把那批货停了", "90001那单的料先不管，剩下的那张停了"):
            with self.subTest(words):
                result = self.pause(words, reason="缺螺丝" if "缺螺丝" in words else words.split("，")[0])
                self.assertNotIn("card", result.get("data", {}))
        self.assertFalse(Proposal.objects.exists())

    def test_the_half_that_asks_has_an_object_of_its_own(self):
        """单号在前半句当原因，要停的在后半句自己说了是哪张：没有品名，也没有“那张、另一张”。"""
        for words in ("90001 缺螺丝做不了，先把明天要交的停一下", "90001 缺螺丝做不了，先把灰色的停了", "90001 缺螺丝做不了，最急的先停", "90001 缺螺丝做不了，先停明天要交的",
                      "90001 缺螺丝做不了，先把新来的停一停", "90001 缺螺丝做不了，把大的停了", "90001 缺螺丝做不了，先把客户催的停了", "90001 缺螺丝做不了，明天要交的，先停",
                      "先把明天要交的停一下，90001 缺螺丝做不了", "明天要交的先停，90001 那边缺螺丝", "90001缺螺丝做不了先把明天要交的停一下", "90001 缺螺丝 先停下周要出货的",
                      "90001 缺螺丝做不了，先把外贸订单停了", "90001 缺螺丝做不了，先把缺布的停了", "90001 缺螺丝做不了，灰色先停一停", "90001 缺螺丝做不了，先把数量少的停产", "90001 要插队，别的都先停，缺螺丝", "为了90001赶交期，先把月底交的放一放"):
            with self.subTest(words):
                self.assertNotIn("card", self.pause(words, reason="缺螺丝").get("data", {}))
        for words in ("90001 缺布做不了，先给明天要交的开领料单，领金工的料", "90001 先不管，把灰色的金工料领了", "90001 缺布，先把缺布的都领了金工料"):
            with self.subTest(words):
                self.assertNotIn("page", self.go("prepare_form", words, form="ISSUE", workshop="METAL", his_words=words).get("data", {}))
        for words in ("90006 先放放，明天要交的给我排上，先金工再装配", "90006 先放放，把客户催的排进去，先金工再装配"):
            with self.subTest(words):
                self.assertIn("哪张单", self.go("create_schedule", words, "planner", crafts=["金工", "装配"], his_words=words).get("data", {}).get("asks", ["哪张单"]))
        words = "90008 先不送，把明天要用的灰色脚管送去喷"
        self.assertIn("哪张单", self.go("create_tube_order", words, "outsourcer", his_words=words).get("data", {}).get("asks", ["哪张单"]))
        self.assertNotIn("watching", self.go("watch", "90001 等螺丝，明天要交的料到了喊我", "buyer", action="START", kind="ARRIVAL").get("data", {}))
        self.assertFalse(Proposal.objects.exists() or Watch.objects.exists())

    def test_a_loose_word_for_the_same_order_is_filled_in(self):
        """后半句说的是“它、这单、单子、生产”，还是前面那张。"""
        for words in ("90001 缺螺丝做不了，先把它停一下", "90001 缺螺丝做不了，先把这单停一下", "90001 缺螺丝做不了，这张先停了", "90001 缺螺丝做不了，先把单子停了", "90001 缺螺丝做不了，先把生产停了",
                      "90001 缺螺丝做不了，先停几天吧", "90001 缺螺丝做不了，这批先停一停", "90001 缺螺丝，麻烦帮我先停两天", "90001 缺螺丝，今天先停工，别往下做了",
                      "90001 缺螺丝，金工和装配都先停", "90001缺螺丝，这个单子先放一放", "90001 先停下来等螺丝，缺螺丝"):
            with self.subTest(words):
                self.assertEqual(self.pause(words, reason="缺螺丝")["data"].get("card"), "暂停生产任务 HT90001")
        for words in ("HT90004 不用再等颜色了，客户刚给了准话，把单子转回在产", "吊篮椅那张HT90004把停工撤了，改色的事谈妥了", "90004给我接着做，客户说按原来的颜色来"):
            with self.subTest(words):
                result = self.go("change_task", words, change="RESUME", reason=words.split("，")[1], his_words=words.split("，")[-1] if "转回" in words else words.split("，")[0])
                self.assertEqual(result["data"].get("card"), "恢复生产任务 HT90004", result)
        result = self.go("change_task", "吊篮椅HT90004从停着的里面放出来，继续做", change="RESUME", reason="继续做", his_words="吊篮椅HT90004从停着的里面放出来")
        self.assertEqual((result["data"]["asks"], Pick.objects.latest("created_at").given["task_numbers"]), (["原因"], ["HT90004"]))  # 没说原因：只问原因，不再问是哪张
        for words in ("90001 的料，把缺的都领了，金工的", "90001 金工要用的料领一下", "90001，把金工没领的料开张领料的条子", "90001，给我开张买料的单，不对，是领料的单，金工的"):
            with self.subTest(words):
                self.assertEqual(self.go("prepare_form", words, form="ISSUE", workshop="METAL", his_words=words)["data"].get("task_number"), "HT90001")
        self.assertIn("watching", self.go("watch", "90001在示例明亮喷塑厂剩的200支，回齐了喊我", "outsourcer", action="START", kind="RETURN")["data"])
        self.assertIn("watching", self.go("watch", "折叠椅90001等的六角螺丝，仓库一收就提醒我", "buyer", action="START", kind="ARRIVAL")["data"])

    def test_this_one_means_the_page_he_has_open(self):
        words = "90001 缺螺丝做不了，先把这单停一下"
        self.assertNotIn("card", self.pause(words, reason="缺螺丝", on_page="生产任务单 HT90002").get("data", {}))
        self.assertEqual(self.pause(words, reason="缺螺丝", on_page="生产任务单 HT90001")["data"].get("card"), "暂停生产任务 HT90001")

    def test_customers_are_known_by_their_code_name(self):
        """给模型看的话里客户名换成了代号，他的原话也是换过再比的。"""
        result = self.pause("90001 缺螺丝做不了，客户#2 的先停了", reason="缺螺丝", mask=lambda text: text.replace("Lakeview", "客户#2"))
        self.assertNotIn("card", result.get("data", {}))

    def test_the_name_of_the_same_order_is_no_reason_to_ask(self):
        for words in ("折叠椅90001先停一停，缺螺丝", "北岸花园的90001先停一停，缺螺丝", "90001 铝合金折叠椅缺螺丝，先停了"):
            self.assertEqual(self.pause(words, reason="缺螺丝")["data"].get("card"), "暂停生产任务 HT90001", words)

    def test_amounts_sizes_and_dates_are_not_order_numbers(self):
        for words in ("90001 先停，还差 1440 个螺丝", "90001 先停，20*1.0*6000 的管没到", "90001 先停，等到 2027-01-05，缺螺丝", "90001 先停，1200把椅子等螺丝"):
            self.assertEqual(self.pause(words, reason=words.split("，")[-1])["data"].get("card"), "暂停生产任务 HT90001", words)
        ProductionTask.objects.filter(task_number="HT90002").update(task_number="HT1440")
        self.assertIn("哪几张", self.pause("先停一张，还差 1440 个螺丝", reason="还差 1440 个螺丝")["data"]["asks"])

    def test_a_split_order_lists_only_its_parts(self):
        result = self.pause("90003 先停一停，缺螺丝", reason="缺螺丝")
        self.assertIn("哪几张", result["data"]["asks"])
        self.assertEqual(self.options(), ["HT90003-1", "HT90003-2"])
        self.assertIn("HT90003 有 2 张", Pick.objects.latest("created_at").fields[0]["hint"])
        self.pause("HT90003 先停一停，缺螺丝", reason="缺螺丝", task_numbers=["HT90003"])  # 模型带了大单号的也一样
        self.assertEqual(self.options(), ["HT90003-1", "HT90003-2"])

    def test_the_only_part_left_is_the_one(self):
        ProductionTask.objects.filter(task_number="HT90003-2").update(task_number="HT80003")
        result = self.pause("90003 先停一停，缺螺丝", reason="缺螺丝")
        self.assertEqual(result["data"].get("card"), "暂停生产任务 HT90003-1", result)

    def test_parts_that_cannot_be_done_say_why(self):
        ProductionTask.objects.filter(task_number__startswith="HT90003").update(status="PAUSED", status_reason="等客户")
        result = self.pause("90003 先停一停，缺螺丝", reason="缺螺丝")
        self.assertIn("HT90003-1 已经暂停了", result["error"])
        self.assertIn("HT90003-2 已经暂停了", result["error"])

    def test_choosing_on_a_narrowed_card(self):
        _, pick = self.asked("90003 先停一停，缺螺丝", "change_task", change="PAUSE", reason="缺螺丝", his_words="先停一停")
        ProductionTask.objects.filter(task_number="HT90003-2").update(status="COMPLETED")
        self.assertEqual(self.choose(pick, task_numbers=["HT90003-2"]).status_code, 409)  # 选项换成现在的，仍只列这一单的
        self.assertEqual(self.options(), ["HT90003-1"])
        self.assertEqual(self.choose(pick, task_numbers=["HT90003-1"]).status_code, 200)

    def test_only_this_question_counts(self):
        self.assertIn("哪几张", self.pause(("90001 做到哪了", "先停一张，缺螺丝"), reason="缺螺丝")["data"]["asks"])

    def test_what_he_cannot_see_is_not_filled_in(self):
        result = self.go("watch", "90002的喷塑回齐了喊我", "outsourcer", action="START", kind="RETURN")
        self.assertNotIn("HT90002", str(result))
        self.assertFalse(Watch.objects.exists())

    def test_stopping_a_watch(self):
        self.go("watch", "90001 喷塑回齐了喊我", "outsourcer", action="START", kind="RETURN", task_number="HT90001")
        self.assertIn("stopped", self.go("watch", "90001不用盯了", "outsourcer", action="STOP")["data"])

    def test_work_orders_do_not_get_a_number_added(self):
        result = self.go("assign_work", "安排吴示例今天下班前数清楚90008前脚管有多少支", "director", title="数清楚90008前脚管有多少支", assignee="吴示例",
                         due_date=self.day(0), his_words="安排吴示例")
        self.assertNotIn("HT90008", str(result))

    def test_nothing_is_looked_up_without_need(self):
        with patch.object(task_numbers, "matching") as looked:
            self.go("find_tasks", "看一下", keyword="90001")
            self.go("production_progress", "看一下", task_numbers=["HT90001"])
        looked.assert_not_called()
        self.assertFalse(Draft.objects.exists())
