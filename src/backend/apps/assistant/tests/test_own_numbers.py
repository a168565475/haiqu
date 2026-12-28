"""回答里不念 TASK 编号，去掉以后还认得出是哪一项。"""
from django.test import SimpleTestCase

from apps.assistant import own_numbers
from apps.assistant.models import Proposal, Turn
from apps.assistant.worker import visible_text
from apps.assistant.redactor import Redactor

from .test_runner import say, use
from .test_work_cards import WorkCase

ONE, TWO = "TASK-2026-0777", "TASK-2026-0778"
TITLES = {ONE: "盘点 A 区圆管", TWO: "核对下周要交的单"}


class HideTests(SimpleTestCase):
    def test_the_sentence_still_reads_well(self):
        for text, expected in (
                (f"- 吴示例（{ONE}）：盘点 A 区圆管。", "- 吴示例：盘点 A 区圆管。"), (f"- {ONE} 盘点 A 区圆管（吴示例交的）", "- 盘点 A 区圆管（吴示例交的）"), (f"- **{ONE}**｜盘点 A 区圆管", "- 盘点 A 区圆管"),
                (f"{ONE}（吴示例 · 盘点 A 区圆管）的退回卡已经备好", "吴示例 · 盘点 A 区圆管的退回卡已经备好"), (f"“盘点 A 区圆管”（{ONE}，明天到期）", "“盘点 A 区圆管”（明天到期）"),
                (f"这项工作的编号是 {ONE}，标题是“盘点 A 区圆管”", "标题是“盘点 A 区圆管”"), ("HT90001 做完了", "HT90001 做完了")):
            with self.subTest(text):
                self.assertEqual(own_numbers.hide(text, TITLES), expected)

    def test_a_table_keeps_its_shape(self):
        head, line = "| 编号 | 内容 | 负责人 |", "|---|---|---|"
        rows = f"| {ONE} | 盘点 A 区圆管 | 吴示例 |\n| **{TWO}** | 核对下周要交的单 | 冯示例 |"
        self.assertEqual(own_numbers.hide(f"等你验收：\n\n{head}\n{line}\n{rows}\n\n一共 2 项", TITLES), "等你验收：\n\n| 内容 | 负责人 |\n|---|---|\n| 盘点 A 区圆管 | 吴示例 |\n| 核对下周要交的单 | 冯示例 |\n\n一共 2 项")
        mixed = own_numbers.hide(f"{head}\n{line}\n| {ONE} | 盘点 A 区圆管 | 吴示例 |\n| HT90001 | 催喷塑 | 郑示例 |", TITLES)  # 不是整列都是，那一格留空
        self.assertEqual([row.count("|") for row in mixed.split("\n")], [4, 4, 4, 4])
        self.assertIn("| HT90001 | 催喷塑 |", mixed)
        inside = own_numbers.hide(f"| 内容 | 负责人 |\n|---|---|\n| 盘点 A 区圆管（{ONE}） | 吴示例 |", TITLES)
        self.assertIn("| 盘点 A 区圆管 | 吴示例 |", inside)
        partial = own_numbers.hide_while_answering(f"{head}\n{line}\n| {ONE} | 盘点 A")
        self.assertFalse("TASK" in partial or "编号" in partial)  # 表头写着编号的，一开始就不显示那一列
        self.assertEqual(partial.split("\n")[-1], "| 盘点 A")

    def test_addresses_and_code_are_left_alone(self):
        for text in (f"看 https://erp.example.com/work/{ONE}", f"[盘点 A 区圆管](/work/{ONE})", f"```\n{ONE} 盘点 A 区圆管\n```"):
            self.assertEqual(own_numbers.hide(text, TITLES), text)

    def test_the_sentence_that_only_gives_the_number_goes(self):
        self.assertEqual(own_numbers.hide(f"“盘点 A 区圆管”还没交。这项工作的编号是 {ONE}。", TITLES), "“盘点 A 区圆管”还没交。")
        self.assertEqual(own_numbers.hide(f"这项工作的编号是 {ONE}，还没交。标题是盘点。", TITLES), "还没交。标题是盘点。")

    def test_without_the_title_it_is_put_in(self):
        self.assertEqual(own_numbers.hide(f"{ONE} 的退回卡已经备好。", TITLES), "“盘点 A 区圆管”的退回卡已经备好。".replace("”的", "” 的"))
        self.assertEqual(own_numbers.hide(f"{ONE} 的退回卡已经备好。", {}), f"{ONE} 的退回卡已经备好。")  # 标题也不知道的留着，不然看不出是哪一项

    def test_only_when_he_asks_for_it(self):
        self.assertTrue(all(map(own_numbers.wanted, ("TASK-2026-0777 怎么样了", "这活的工作编号是多少", "任务编号给我", "这项工作的编号是多少", "编号是啥"))))
        self.assertFalse(any(map(own_numbers.wanted, ("单号多少", "HT90001 的单号对吗", "哪些活等我验收"))))  # 厂里说单号是生产任务单号

    def test_nothing_flashes_by_while_answering(self):
        table = f"\n\n| 编号 | 内容 |\n|---|---|\n| {ONE} | 盘点 A 区圆管 |\n| {TWO} | 核对下周要交的单 |\n\n一共 2 项。"
        for whole, last in ((f"等你验收的有：吴示例（{ONE}）：盘点 A 区圆管。", "等你验收的有：吴示例：盘点 A 区圆管。"), (f"还没交。这项工作的编号是 {ONE}，标题是盘点。", "还没交。标题是盘点。"), ("等你验收：" + table, None)):
            seen = [visible_text(Redactor(), whole[:end]) for end in range(1, len(whole) + 1)]
            self.assertFalse([text for text in seen if "TAS" in text or text.endswith(("（", "T"))])
            shrunk = [(one, two) for one, two in zip(seen, seen[1:]) if len(two.rstrip(" |")) < len(one.rstrip(" |")) - 1]
            self.assertFalse(shrunk)  # 显示出来的不缩回去
            self.assertEqual(seen[-1], last or own_numbers.hide(whole, TITLES))
        whole = f"等你验收的有：吴示例（{ONE}）：盘点 A 区圆管。"
        self.assertIn(ONE, visible_text(Redactor(), whole, numbers=True))


class NextQuestionTests(WorkCase):
    """去掉编号以后接着问，照旧找得到是哪几项。"""

    def listed(self, question="交上来的活有哪些"):
        text = f"等你验收的有 2 项：\n1. 吴示例（{self.number('盘点 A 区')}）：盘点 A 区圆管\n2. 冯示例（{self.number('下周要交的单')}）：核对下周要交的单"
        return self.answer(self.ask(question, employee=self.director), use("factory_work", status="SUBMITTED"), say(text))

    def next(self, turn, question, titles):
        numbers = [self.number(title) for title in titles]
        return self.answer(self.ask(question, employee=self.director, conversation_id=turn.conversation_id), use("change_work", change="APPROVE", numbers=numbers), say("卡放好了。"))

    def test_by_place_and_all_of_them(self):
        turn = self.listed()
        self.assertNotIn("TASK-", turn.answer)
        self.next(turn, "第一项验收通过", ["盘点 A 区"])
        self.assertEqual([item.title for item in Proposal.objects.get().items.all()], ["盘点 A 区圆管"])
        self.next(self.listed(), "这两项都验收通过", ["盘点 A 区", "下周要交的单"])
        self.assertEqual(sorted(item.title for item in Proposal.objects.latest("created_at").items.all()), ["核对下周要交的单", "盘点 A 区圆管"])
        wrong = self.next(self.listed(), "第一项验收通过", ["下周要交的单"])
        self.assertIn("不是这几条", wrong.steps.get().result["error"])

    def test_the_number_is_given_when_asked_for(self):
        self.assertIn("TASK-", self.listed("交上来的活有哪些，工作编号也给我").answer)

    def test_the_card_keeps_its_own(self):
        turn = self.listed()
        self.assertIn("TASK-", str(turn.steps.get().result))  # 查询结果原样留着，办事要用
        self.assertEqual(Turn.objects.count(), 1)
