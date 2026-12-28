from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant.conventions import read_rules
from apps.assistant.models import Memory
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner

from .test_role_notes import RoleCase
from .test_runner import say, use

LOW = "说到管材库存，低于 100 根的后面写上“快没了”"


class ReadTests(RoleCase):
    def test_which_sentences_the_program_can_keep(self):
        for text, expected in (
                (LOW, ("管材", 100, "根", "快没了")), ("说到管材，低于100根的写上「快没了」", ("管材", 100, "根", "快没了")),
                ("库存不到 50 个的，注明“要补货”", ("", 50, "个", "要补货")), ("圆管少于 30.5 米时标上“缺”", ("圆管", 30.5, "米", "缺"))):
            with self.subTest(text):
                rule = read_rules([text])[0]
                self.assertEqual((rule.what, float(rule.below), rule.unit, rule.word), expected)
        for text in ("说库存先说总数，再分库区说", "库存低于 100 根的先列出来", "超期的排最前，并写超了几天", "说到北岸花园的管材，低于 100 根的写上“快没了”"):
            with self.subTest(text):  # 不是“低于多少就写哪几个字”，或者要认客户，照旧由模型对着做
                self.assertEqual(read_rules([text]), [])


class MarkTests(RoleCase):
    def ask(self, question, *answers, who="keeper"):
        self.fake = FakeChatClient(answers)
        return AgentRunner(self.fake, self.people[who], redactor=Redactor.from_database(), role_notes=True).ask(question)

    def rows(self, result):
        return {(row["name"], row["zone"], row["quantity"]): row.get("mark") for step in result.steps for row in step.result["data"]["rows"]}

    def test_the_low_rows_are_marked_in_the_result(self):
        self.note(LOW, roles=[self.warehouse])
        result = self.ask("黑色圆管还有多少？", use("find_stock", keyword="黑色 圆管"), say("共 320 根：A区 260 根，B区 60 根（快没了）。"))
        rows = self.rows(result)
        self.assertEqual({zone: mark for (name, zone, _), mark in rows.items() if name == "圆管"}, {"A区": None, "B区": "快没了"})
        self.assertIn('"mark":"快没了"', self.fake.calls[1].messages[-1].output)
        self.assertEqual(result.text.count("快没了"), 1)  # 写了就不再补

    def test_what_was_left_out_is_added_at_the_end(self):
        self.note(LOW, roles=[self.warehouse])
        for answer in ("黑色方管共 80 根，在 A区。", "| 管材 | 数量 |\n|---|---:|\n| 黑色方管 | **80** 根 |", "| 管材 | 根数 |\n|---|---:|\n| 黑色方管 | 80 |"):
            with self.subTest(answer):
                result = self.ask("方管还有多少？", use("find_stock", keyword="方管"), say(answer))
                self.assertTrue(result.text.startswith(answer))
                self.assertIn("快没了：黑色方管", result.text[len(answer):])
                self.assertIn("80 根", result.text[len(answer):])
                self.assertEqual(result.messages[-1].text, result.text)  # 下一问看到的和他看到的一样
                self.assertEqual(result.unverified, [])

    def test_nothing_is_added_when_it_was_not_about_them(self):
        self.note(LOW, roles=[self.warehouse])
        result = self.ask("A区的黑色圆管有多少根？", use("find_stock", keyword="黑色 圆管"), say("A区有 260 根。"))
        self.assertEqual(result.text, "A区有 260 根。")
        plain = self.ask("方管还有多少？", use("find_stock", keyword="方管"), say("80 根。"), who="manager")  # 不是仓管，没有这条约定
        self.assertEqual((plain.text, set(self.rows(plain).values())), ("80 根。", {None}))

    def test_his_own_habit_comes_first(self):
        self.note(LOW, roles=[self.warehouse])
        Memory.objects.create(employee_id=self.people["keeper"], text="以后管材低于 50 根的写上“要补货”")
        result = self.ask("方管还有多少？", use("find_stock", keyword="方管"), say("80 根。"))
        self.assertEqual(result.text, "80 根。")
