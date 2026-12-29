"""是不是叫它现在就办。句子在 ``sentences_now.json``：``yes`` 该认出来，``no`` 不能放过，
``ask`` 是他要办、但说得不够清楚，反问一句的，``leak`` 是程序还拦不住、靠模型自己判断的。
``next`` 是连着两问：上一问要办，上一次回答正等他补，这一问却不是在补；``next_leak`` 同上，还拦不住的。

``no`` 里的句子，词表认不得，模型换着指哪一小句也不行。
"""
import json
import time
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.assistant import action_tools, lead_tools, schedule_tools, wage_tools, work_tools
from apps.assistant.asking_now import CLAUSE, requests, why_not
from apps.assistant.memory import Said
from apps.assistant.models import Pick, Proposal
from apps.assistant.names import _load
from apps.assistant.spoken import asked, pointed
from apps.assistant.work_tools import ASSIGN
from apps.organizations.models import Employee
from apps.product_catalog.models import ProductCatalogCategory, ProductCatalogName

from .test_asks import PickCase

SENTENCES = json.loads((Path(__file__).parent / "sentences_now.json").read_text("utf-8"))
INTENTS = {
    "暂停": action_tools.CHANGES["PAUSE"], "恢复": action_tools.CHANGES["RESUME"], "派工作": work_tools.ASSIGN, "改安排": work_tools.CHANGES["UPDATE"], "催办": work_tools.CHANGES["REMIND"],
    "验收": work_tools.CHANGES["APPROVE"], "退回": work_tools.CHANGES["RETURN"], "排产": schedule_tools.CREATE, "审工价": wage_tools.REVIEW,
    "开发信": lead_tools.SIGN_OFF, "不合适": lead_tools.MARK["UNFIT"], "恢复客户": lead_tools.MARK["RESTORE"], "写信": lead_tools.WRITE, "搜索": lead_tools.SEARCH,
}
RETIRED = {"外发"}  # 建喷塑外发单 2026-12-29 起带去页面填，不再在对话里认；句子原样留着
KEPT = {name: groups for name, groups in SENTENCES.items() if name not in RETIRED}


def passes(intent, *words: str) -> bool:
    """和 ``action_tools.requested`` 一样判，模型指哪一小句都试一遍。改不回来的不听模型的。"""
    waiting = {"shown": f"要{intent.verb}的话，还缺一项，请告诉我。", "offered": (intent.verb,)} if len(words) > 1 else {}
    said = Said(lambda text: text, words, **waiting)
    if asked(said, intent.wants, listed_only=True, unless=intent.unless, **intent.how):
        return True
    return not intent.final and any(pointed(said, quote, intent.wants, intent.unless, intent.verb, dated=intent.dated, blames=intent.blames) for text in words for quote in {text, *CLAUSE.split(text)} if quote.strip())


class SentenceTests(SimpleTestCase):
    def test_every_sentence(self):
        for name, groups in KEPT.items():
            for group, expected in (("yes", True), ("no", False), ("ask", False), ("leak", True)):
                for text in groups[group]:
                    with self.subTest(f"{name} {group}：{text}"):
                        self.assertEqual(passes(INTENTS[name], text), expected)

    def test_the_next_thing_he_says_must_add_to_it(self):
        for name, groups in KEPT.items():
            for group, expected in (("next", False), ("next_leak", True)):
                for first, second in groups[group]:
                    with self.subTest(f"{name} {group}：{first} ／ {second}"):
                        self.assertEqual(passes(INTENTS[name], first, second), expected)
        for name, first, second in (("暂停", "HT90001 先暂停", "客户要改颜色"), ("派工作", "派个人去盘点 B 区", "吴示例，后天要"), ("验收", "验收通过", "盘点那项"), ("开发信", "把开发信通过", "Alpenhof 那组"), ("不合适", "Hafen Camping 标不合适", "规模太小")):
            with self.subTest(f"{name}：{first} ／ {second}"):
                self.assertTrue(passes(INTENTS[name], first, second))

    def test_known_names_are_not_read_as_words(self):
        """国家、料名、人名里的字不当成别的意思。"""
        for name, text in (("不合适", "肯尼亚那两家都标成不合适"), ("写信", "给越南那几家写开发信"), ("开发信", "肯尼亚那组放行"), ("派工作", "让冯示例去点一下不锈钢管还剩几根")):
            with self.subTest(text):
                self.assertTrue(passes(INTENTS[name], text))
        remind = INTENTS["催办"]
        for names, expected in (((), False), (("连小总",), True)):
            said = Said(lambda words: words, ("连小总那边催一下",), names=names)
            self.assertEqual(asked(said, remind.wants, listed_only=True, unless=remind.unless, **remind.how), expected)

    def test_nothing_leaks_that_cannot_be_undone(self):
        for name, intent in INTENTS.items():
            if intent.final:
                self.assertEqual((SENTENCES[name]["leak"], SENTENCES[name]["next_leak"]), ([], []), name)

    def test_it_can_say_what_it_sounds_like(self):
        for text, like in (("HT90001 要暂停吗", "在问"), ("HT90001 昨天已经暂停了", "在说以前"), ("我打算下周再暂停 HT90001", "在说以后"), ("要是 HT90001 暂停了，工人就没活干", "在说如果"), ("经理说要暂停 HT90001", "在转述别人的话"),
                           ("HT90001 用不着暂停", "说不要"), ("暂停的那几张都在哪", "在问"), ("一般暂停都是缺料", "在评论"), ("HT90001 暂停，我还没想好", "还没拿定主意"), ("这也能暂停", "不赞成"), ("HT90001 暂停", ""), ("布到了没有", None)):
            with self.subTest(text):
                self.assertEqual(why_not(text, INTENTS["暂停"].wants), like)

    def test_what_cannot_be_undone_must_be_a_plain_order(self):
        for name, plain, more in (("验收", "圆管那项验收通过", "圆管那项点得又快又准验收通过"), ("开发信", "Alpenhof 那组放行", "Alpenhof 那组写得比上回强放行")):
            self.assertTrue(passes(INTENTS[name], plain))
            self.assertFalse(passes(INTENTS[name], more))


    def test_long_text_does_not_hang(self):
        """嵌套的正则碰上一长串虚字会反复回头，几十个字就能卡住后台程序。"""
        for unit in ("那就把都给我一下的直接可以", "那几个活信报告单子", "通过那几个的报告", "好的先都，"):
            for length in (30, 300, 2000):
                text = f"{(unit * 400)[:length]}通过没"
                started = time.monotonic()
                for intent in INTENTS.values():
                    for words in ((text,), ("先暂停，通过", text), (text, "通过")):
                        said = Said(lambda words: words, words, "还缺一项，请告诉我。", offered=(intent.verb,))
                        asked(said, intent.wants, listed_only=True, unless=intent.unless, **intent.how)
                        pointed(said, text[:20], intent.wants, intent.unless, intent.verb, dated=intent.dated, blames=intent.blames)
                self.assertLess(time.monotonic() - started, 5, f"{unit} {length}")


class NameTests(PickCase):
    def test_names_come_from_the_records(self):
        """人名、厂名整个认；料名只认“不、太”这些字起头的那一小截，他很少把料名说全。"""
        Employee.objects.filter(pk=self.people["keeper"]).update(display_name="连小总")
        ProductCatalogName.objects.create(category=ProductCatalogCategory.objects.create(name="架子"), name="加厚太空不锈钢架")
        names = _load()
        self.assertLessEqual({"连小总", "太空", "太空不", "不锈钢", "不锈"}, names)
        self.assertNotIn("加厚", names)

    def test_a_name_does_not_stand_in_his_way(self):
        with patch("apps.assistant.tools.known_names", return_value=frozenset({"太空"})):
            self.asked("HT90001 太空那款先停一下，等客户确认颜色", "change_task", change="PAUSE", task_numbers=["HT90001"], reason="等客户确认颜色", his_words="先停一下")
            self.assertIn("card", self.step.result["data"], self.step.result)
        with patch("apps.assistant.tools.known_names", return_value=frozenset()):
            self.asked("HT90001 太空那款先停一下，等客户确认颜色", "change_task", change="PAUSE", task_numbers=["HT90001"], reason="等客户确认颜色", his_words="HT90001")
            self.assertIn("没有明说要暂停生产任务", self.step.result["error"])


class ErrandTests(SimpleTestCase):
    def test_finding_something_out_is_an_errand(self):
        """后半句像在问，其实是派他去弄清楚的事。"""
        ordered = ("让王示例今天中午前问准了，示例永固五金的六角螺丝到底哪天到", "给吴示例记个活，今天下班前数清楚90008前脚管有多少支", "给郑示例添个活，问清楚90008的脚管送去喷塑得做几天",
                   "给冯示例加件事，明天把工序理清楚", "让冯示例算算这张单要多少布", "叫郑示例打听一下喷塑厂几号开工")
        for text in ordered:
            with self.subTest(text):
                self.assertTrue(requests(text, ASSIGN.wants, ASSIGN.unless, dated=True))
        for text in ("让王示例问准了没有", "王示例问准了吗", "让王示例联系过厂家了吗", "给王示例加个活合适吗", "给我加个活", "吴示例说给他加了个活", "别给吴示例记活了", "给客户加点东西"):
            with self.subTest(text):
                self.assertFalse(requests(text, ASSIGN.wants, ASSIGN.unless, dated=True))


class OtherThingOnHoldTests(PickCase):
    def test_holding_a_wage_form_does_not_stop_production(self):
        """“调价那份先压一压”说的是那份工价，不是停这张单。"""
        for text in ("HT90001 调价那份先压一压，等这批货做完再说", "HT90001 的工价先放一放", "HT90001 工价这张先搁着"):
            for quote in ("", "先压一压", "先放一放"):
                with self.subTest(f"{text} {quote}"):
                    self.asked(text, "change_task", change="PAUSE", task_numbers=["HT90001"], reason="等这批货做完再说", **({"his_words": quote} if quote else {}))
                    self.assertIn("error", self.step.result)
        self.asked("HT90001 工价还没谈好，先停一停", "change_task", change="PAUSE", task_numbers=["HT90001"], reason="工价还没谈好")
        self.assertIn("card", self.step.result["data"], self.step.result)


class TellHimTests(PickCase):
    def test_the_model_is_told_to_ask_him(self):
        for asked_, quote in (("HT90001 昨天已经暂停了，等客户确认颜色", "等客户确认颜色"), ("客户说让我们把 HT90001 暂停", "把 HT90001 暂停"), ("HT90001 要暂停吗", "暂停")):
            for his_words in (quote, asked_, "HT90001"):  # 换着指别的字也不行
                with self.subTest(f"{asked_} {his_words}"):
                    self.asked(asked_, "change_task", change="PAUSE", task_numbers=["HT90001"], reason="等客户确认颜色", his_words=his_words)
                    self.assertIn("先问他一句“是不是要现在暂停生产任务”", self.step.result["error"])
        self.assertFalse(Pick.objects.exists() or Proposal.objects.exists())

    def test_he_says_yes_when_asked(self):
        first = self.answer(self.ask("HT90001 要暂停吗，客户要改颜色"), self.say_so("是不是要现在暂停 HT90001？"))
        turn, _ = self.asked("对", "change_task", conversation=first.conversation_id, change="PAUSE", task_numbers=["HT90001"], reason="客户要改颜色")
        self.assertIn("card", self.step.result["data"], self.step.result)
        self.assertEqual(turn.proposals.count(), 1)

    def test_a_question_about_what_cannot_be_undone_gets_no_options(self):
        for text in ("能验收通过吗", "交上来的哪些可以验收通过", "昨天已经验收通过了"):
            with self.subTest(text):
                self.asked(text, "change_work", "director", change="APPROVE", his_words="验收通过")
                self.assertIn("他只回“好”不算", self.step.result["error"])
        self.assertFalse(Pick.objects.exists())

    @staticmethod
    def say_so(text):
        from .test_runner import say

        return say(text)
