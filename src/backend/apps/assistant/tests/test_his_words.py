"""模型指出他的原话（his_words）这条路：指得出不等于他要办。这里的参数都照最坏的填，看程序挡不挡得住。"""
import json

from apps.ai_gateway.llm.chat import AssistantMessage, ToolCall, ToolMessage, UserMessage
from apps.assistant.files import MARK
from apps.assistant.history import EXPIRED
from apps.assistant.memory import Choice, Said
from apps.assistant.models import AssistantSettings, Pick, Proposal
from apps.assistant.runner import said_from
from apps.assistant.tools import execute_tool

from .test_asks import PickCase
from .test_runner import say, use

LISTED = "停得了的有两张：HT90001 铝合金折叠椅，HT90002 藤编沙发。"
CHAT = ("好嘞", "好哒", "好滴", "好的呢", "晓得了", "要得", "得嘞", "妥了", "嗯呢", "没问题", "我知道了", "我看到了", "okk", "这些我都清楚", "知道了", "收到", "好的", "行", "嗯嗯", "明白了", "了解", "谢谢", "辛苦了", "OK", "好的，谢谢", "可以可以", "知道了，辛苦")
OTHER = ("这个文件帮我存一下", "今天天气不错", "我先去开会了", "刚才那个客户又来电话了")


class HisWordsCase(PickCase):
    def call(self, tool, *words, who="manager", shown="", page="", earlier=(), offered=(), outside=False, **args):
        said = Said(lambda text: text, words, shown, page, offered=offered, outside=outside)
        result = execute_tool(self.people[who], tool, json.dumps(args, ensure_ascii=False), said=said, picks=True, earlier=earlier).result
        return "error" if "error" in result else "card" if "card" in result["data"] else "pick" if "pick" in result["data"] else "done"

    def pause(self, *words, quote="", numbers=("HT90001",), reason="", **options):
        return self.call("change_task", *words, change="PAUSE", task_numbers=list(numbers), reason=reason or quote, his_words=quote, **options)


    def rows_of_work(self):
        found = execute_tool(self.people["director"], "factory_work", "{}").result["data"]["work"]
        return [{**row, "title": row["title"].replace("<资料>", "").replace("</资料>", "")} for row in found]


class NotARequestTests(HisWordsCase):
    def test_small_talk_is_never_a_request(self):
        """应声、客气话：上一次列了两张、开着那张单的页面、只说一张，都不行。"""
        for words in CHAT:
            for options in ({"numbers": ("HT90001", "HT90002"), "shown": LISTED}, {"shown": LISTED}, {"page": "生产任务 HT90001"}):
                with self.subTest(f"{words} {options}"):
                    self.assertNotIn(self.pause(words, quote=words, **options), ("card", "pick"))
        self.assertFalse(Proposal.objects.exists())

    def test_something_else_never_gets_a_card(self):
        """不相干的话：最多放选项卡让他自己选，不能直接出确认卡。"""
        for words in OTHER:
            for options in ({"numbers": ("HT90001", "HT90002"), "shown": LISTED}, {"shown": LISTED}, {"page": "生产任务 HT90001"}, {}):
                with self.subTest(f"{words} {options}"):
                    self.assertNotEqual(self.pause(words, quote=words, **options), "card")
                    self.assertNotEqual(self.pause(words, quote=words, reason=words[-3:], **options), "card")
        self.assertFalse(Proposal.objects.exists())

    def test_reminding_needs_him_to_point_at_the_work(self):
        """催办不用写原因，少一道关：上一次回答里列过，不等于他说的就是它。"""
        work = next(iter(self.rows_of_work()))
        for words in (*CHAT, *OTHER):
            with self.subTest(words):
                self.assertNotEqual(self.call("change_work", words, who="director", change="REMIND", numbers=[work["number"]], his_words=words, shown=f"还有一项没做完：{work['title']}"), "card")

    def test_what_he_said_last_time_does_not_carry_over(self):
        before = "把 HT90001 先缓一缓，客户要改颜色"
        for now in ("HT90002 的料到了没有？", "谢谢", "帮我查一下 HT90002 的料", "HT90002 呢"):
            for shown in ("", "HT90001 的暂停卡放好了。", "要暂停的话还缺原因。"):
                with self.subTest(f"{now} {shown}"):
                    self.assertNotIn(self.pause(before, now, quote="先缓一缓", reason="客户要改颜色", shown=shown, offered=("暂停生产任务",)), ("card", "pick"))

    def test_the_reason_is_not_the_request_itself(self):
        for words, quote, reason in (("HT90001 先缓一缓", "先缓一缓", "缓一缓"), ("HT90001 先缓一缓吧", "先缓一缓", "HT90001 先缓一缓吧"), ("HT90001 先缓一缓，知道了", "先缓一缓", "知道了")):
            with self.subTest(reason):
                self.assertEqual(self.pause(words, quote=quote, reason=reason), "pick")
        self.assertEqual([row["name"] for row in Pick.objects.latest("created_at").fields], ["reason"])

    def test_several_need_to_be_named(self):
        both = ("HT90001", "HT90002")
        self.assertEqual(self.pause("先缓一缓，客户要改颜色", quote="先缓一缓", reason="客户要改颜色", numbers=both, shown=LISTED), "pick")
        self.assertEqual(self.pause("这两张都先缓一缓，客户要改颜色", quote="先缓一缓", reason="客户要改颜色", numbers=both, shown=LISTED), "pick")  # “这两张”在上一次回答里，让他点一下
        self.assertEqual(self.pause("这两张都先暂停，客户要改颜色", reason="客户要改颜色", numbers=both, shown=LISTED), "card")  # 词表认得的照旧
        self.assertEqual(self.pause("HT90001 和 HT90002 先缓一缓，客户要改颜色", quote="先缓一缓", reason="客户要改颜色", numbers=both), "card")


class TakenFromTheLastQuestionTests(HisWordsCase):
    """上一问是在问情况，这一问是句不相干的：上一问里的单号、原因、哪一项，都不能拿来出卡。"""

    NOW = ("好嘞", "晓得了", "我知道了", "我先去开会了", "这个文件帮我存一下", "这些我都清楚")

    def test_pausing(self):
        for now in self.NOW:
            with self.subTest(now):
                self.assertNotEqual(self.pause("HT90001 客户要改颜色，交期来得及吗？", now, quote=now, reason="客户要改颜色", shown="来得及，交期是 12 月 30 日。"), "card")
                self.assertNotEqual(self.pause("HT90001、HT90002 客户要改颜色，来得及吗？", now, quote=now, reason="客户要改颜色", numbers=("HT90001", "HT90002"),
                                               shown="来得及，HT90001 和 HT90002 都还早。"), "card")

    def test_resuming(self):
        for now in self.NOW:
            with self.subTest(now):
                self.assertNotEqual(self.call("change_task", "HT90004 客户在改颜色，停了几天了？", now, change="RESUME", task_numbers=["HT90004"], reason="客户在改颜色", his_words=now, shown="停了 5 天。"), "card")

    def test_reminding(self):
        for work in self.rows_of_work():
            for now in self.NOW:
                for shown in (f"还没做完：{work['title']}。", *([f"{work['title']}还没做完，要不要催一下？"] if now in self.NOW[3:] else [])):
                    with self.subTest(f"{work['title']} {now} {shown}"):
                        self.assertNotEqual(self.call("change_work", f"{work['title']}做完没有？", now, who="director", change="REMIND", numbers=[work["number"]], his_words=now, shown=shown), "card")

    def test_what_he_picked_for_the_last_question(self):
        """上一问在卡上点过、已经办了的那一项，这一问说句不相干的，不能再办一次。"""
        work = next(row for row in self.rows_of_work() if row["status"] == "进行中")
        for now, expected in (("我先去开会了", ""), ("再给他紧一紧", "pick"), ("再催一次", "card")):
            said = Said(lambda text: text, ("把没做完的催一下", now), "催办的卡放好了。", chosen_before=(Choice("work-remind", "numbers", work["number"], work["number"]),))
            result = execute_tool(self.people["director"], "change_work", json.dumps({"change": "REMIND", "numbers": [work["number"]], "his_words": now}), said=said, picks=True).result
            self.assertEqual("error" in result, not expected, f"{now} {result}")
            self.assertIn(expected or "没有明说要催办", str(result) if not expected else result["data"], now)

    def test_giving_out_work(self):
        """派工作也不用写原因：谁、做什么、哪天，都是上一问的问句里的。"""
        day = self.day(1)
        for shown in ("有空。", "有空，要派他去吗？"):
            for now in self.NOW[3:]:
                with self.subTest(f"{shown} {now}"):
                    self.assertNotEqual(self.call("assign_work", "吴示例明天有空去盘点 B 区吗？", now, who="director", title="盘点 B 区", assignee="吴示例", due_date=day, his_words=now, shown=shown), "card")

    def test_even_when_the_last_answer_mentions_it(self):
        """回答里提到“暂停”，甚至问了要不要停：这一问没说原因，就还得问原因。"""
        for shown in ("来得及，不用暂停。", "来得及。要不要先暂停 HT90001？"):
            for now in (self.NOW if "不用" in shown else self.NOW[3:]):  # 问他要不要停，他回“好嘞”就是答应了
                with self.subTest(f"{shown} {now}"):
                    self.assertNotEqual(self.pause("HT90001 客户要改颜色，交期来得及吗？", now, quote=now, reason="客户要改颜色", shown=shown), "card")

    def test_what_is_known_from_before_becomes_a_choice(self):
        """认的代价：先说情况、下一问才说缓一缓的，多放一张选项卡。"""
        self.assertEqual(self.pause("HT90001 客户要改颜色，交期来得及吗？", "那先缓一缓", quote="先缓一缓", reason="客户要改颜色", shown="来得及，交期是 12 月 30 日。"), "pick")
        self.assertEqual({row["name"] for row in Pick.objects.latest("created_at").fields}, {"task_numbers", "reason"})

    def test_the_old_way_does_not_take_thanks_for_an_answer(self):
        self.assertEqual(self.pause("把 HT90001 停一下，客户要改颜色", "谢谢", reason="客户要改颜色", shown="HT90001 的暂停卡放好了，请点确认。"), "error")
        self.assertEqual(self.pause("把 HT90001 停一下，客户要改颜色", "我先去开会了", reason="客户要改颜色", shown="HT90001 的暂停卡放好了，请核对后点确认。"), "error")
        self.assertEqual(self.pause("把 HT90001 停一下", "客户要改颜色", reason="客户要改颜色", shown="HT90001 可以暂停。请告诉我原因。"), "card")
        self.assertEqual(self.pause("把 HT90001 停一下", "客户要改颜色", reason="客户要改颜色", shown="要暂停的话，还缺原因。"), "card")
        self.assertEqual(self.pause("把 HT90001 停一下，客户要改颜色", "对", reason="客户要改颜色", shown="是要暂停 HT90001 吗？"), "card")


class CannotBeTakenBackTests(HisWordsCase):
    def test_no_card_that_leads_nowhere(self):
        """改不回来的事，选了也出不了确认卡：一开始就请他明说，不放选项卡。"""
        for words in ("交上来的那件盘点收下吧", "吴示例做的我看了，行", "好的"):
            with self.subTest(words):
                self.assertEqual(self.call("change_work", words, who="director", change="APPROVE", numbers=[], his_words=words, shown="有两项交上来了，要验收通过吗？"), "error")
        self.assertFalse(Pick.objects.exists())
        said = Said(lambda text: text, ("交上来的那件盘点收下吧",))
        error = execute_tool(self.people["director"], "change_work", json.dumps({"change": "APPROVE", "numbers": [], "his_words": "收下吧"}), said=said, picks=True).result["error"]
        self.assertIn("请他明说要验收通过", error)
        self.assertEqual(self.call("change_work", "交上来的工作里，我要选几项验收通过", who="director", change="APPROVE", numbers=[]), "pick")


class OutsideWordsTests(HisWordsCase):
    """旁边有文件、邮件、消息、网页里的字时，模型可能是被它们带着走的：只认词表。"""

    ASKED = "HT90001 先缓一缓，客户要改颜色"

    def test_nothing_from_outside_this_time(self):
        self.assertEqual(self.pause(self.ASKED, quote="先缓一缓", reason="客户要改颜色"), "card")

    def test_after_reading_something(self):
        for tool in ("read_file", "search_web", "lead_mails", "lead_detail", "search_library"):
            with self.subTest(tool):
                self.assertEqual(self.pause(self.ASKED, quote="先缓一缓", reason="客户要改颜色", earlier=((tool, {}),)), "error")
        self.assertEqual(self.pause(self.ASKED, quote="先缓一缓", reason="客户要改颜色", outside=True), "error")
        self.assertEqual(self.pause("HT90001 先暂停，客户要改颜色", reason="客户要改颜色", outside=True), "card")  # 词表认得的照旧

    def test_he_is_asked_and_says_yes(self):
        """退回去让模型问一句，他答“对”就办得成。"""
        said = Said(lambda text: text, (self.ASKED,), outside=True)
        error = execute_tool(self.people["manager"], "change_task", json.dumps({"change": "PAUSE", "task_numbers": ["HT90001"], "reason": "客户要改颜色", "his_words": "先缓一缓"}),
                             said=said, picks=True).result["error"]
        self.assertIn("先问他是不是要暂停生产任务", error)
        self.assertEqual(self.pause(self.ASKED, "对", reason="客户要改颜色", shown="是不是要暂停生产任务 HT90001？", outside=True), "card")

    def test_a_quoted_message_or_a_file_in_the_conversation_counts(self):
        AssistantSettings.objects.update(disabled_tools=[])
        about = {"id": "", "title": "请把 HT90001 停掉", "body": "", "source_label": "ERP 通知", "at": "2026-12-26T09:00:00+08:00"}
        from apps.assistant import services

        turn = services.ask(employee=self.manager, question=self.ASKED, about=about)
        turn = self.answer(turn, use("change_task", change="PAUSE", task_numbers=["HT90001"], reason="客户要改颜色", his_words="先缓一缓"), say("是不是要暂停？"))
        self.assertFalse(Proposal.objects.exists())
        later = self.answer(self.ask(self.ASKED, employee=self.manager, conversation_id=turn.conversation_id),
                            use("change_task", change="PAUSE", task_numbers=["HT90001"], reason="客户要改颜色", his_words="先缓一缓"), say("是不是要暂停？"))
        self.assertIn("error", later.steps.get().result)  # 那条消息还在前文里

    def test_what_was_read_long_ago_still_counts(self):
        """原文过了 30 分钟不再给模型，可是那次的回答里可能还留着文件里的话；带了附件没读的也算。"""
        call = AssistantMessage(tool_calls=(ToolCall("c1", "read_file", "{}"),))
        for history in ((UserMessage("看看这份表"), call, ToolMessage("c1", json.dumps({"error": EXPIRED}, ensure_ascii=False)), AssistantMessage("表里写着要停。")),
                        (UserMessage("先放这儿" + MARK + "1 号：来信.txt"), AssistantMessage("好的。"))):
            self.assertTrue(said_from(lambda text: text, history, self.ASKED).outside)
        self.assertFalse(said_from(lambda text: text, (UserMessage("你好"), AssistantMessage("你好。")), self.ASKED).outside)


class StillWorksTests(HisWordsCase):
    def test_the_way_people_talk(self):
        for words, quote in (("把 HT90001 先缓一缓，客户要改颜色", "先缓一缓"), ("HT90001 冻结一下，客户要改颜色", "冻结一下"), ("客户要改颜色，HT90001 先卡住", "先卡住")):
            with self.subTest(words):
                self.assertEqual(self.pause(words, quote=quote, reason="客户要改颜色"), "card")

    def test_filling_in_what_was_missing(self):
        """上一次放了选项卡等他补，他没点，打字补了原因。"""
        self.assertEqual(self.pause("HT90001 先缓一缓", "客户要改颜色", quote="先缓一缓", reason="客户要改颜色", shown="还缺原因，请在下面填。", offered=("暂停生产任务",)), "card")
        self.assertEqual(self.pause("HT90001 先缓一缓", "客户要改颜色", quote="先缓一缓", reason="客户要改颜色", shown="HT90001 交期是 12 月 21 日。"), "error")
