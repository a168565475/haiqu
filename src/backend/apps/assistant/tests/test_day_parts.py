"""派活时说的“明早、中午前、下班前”是几点：程序按一张表填，不让模型填。"""
from datetime import date, time
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.assistant import day_parts
from apps.assistant.day_parts import DAY_END, EARLY, NIGHT, NOON, said_clock
from apps.assistant.other_order import _left
from apps.assistant.spoken import said_dates
from apps.assistant.tools import TOOLS

from .test_asking_now import INTENTS, passes
from .test_work_cards import WorkCase

MONDAY = date(2026, 12, 28)


class SaidClockTests(SimpleTestCase):
    def said(self, *texts, day=None):
        return said_clock(texts, day or date(2026, 12, 29), MONDAY)

    def clock(self, *texts, day=None):
        found = self.said(*texts, day=day)
        self.assertFalse(found and found.ask, found)
        return found.clock if found else None

    def asked(self, *texts, **options):
        found = self.said(*texts, **options)
        return found.ask if found else ""

    def test_the_table(self):
        self.assertEqual((EARLY, NOON, DAY_END, NIGHT), (time(10), time(12), time(18), time(21)))
        for words, expected in (
                ("明早重盘了交", EARLY), ("明天早上交", EARLY), ("明天一早给我", EARLY), ("明天一大早要", EARLY), ("明天上午弄完", NOON), ("明天中午前重盘", NOON), ("明天中午之前交", NOON), ("明天午饭前", NOON),
                ("明天下午重报", DAY_END), ("明天傍晚前", DAY_END), ("明天下班前交", DAY_END), ("明天收工前交", DAY_END), ("明晚给我", NIGHT), ("明天晚上交", NIGHT), ("周二中午前", NOON), ("29号上午交", NOON),
                ("12月29号早上", EARLY), ("1天后上午", NOON), ("明天的上午", NOON), ("明天 中午前", NOON), ("明天午后交", DAY_END), ("明天天黑前交", DAY_END)):
            with self.subTest(words):
                self.assertEqual(self.clock(words), expected)

    def test_before_a_part_is_where_it_begins(self):
        """“下午前”是下午开始之前，不是下午结束。填得比他说的晚，是错的那一头。"""
        for words, expected in (("明天下午前交", NOON), ("明天下午之前交", NOON), ("明天晚上前交", DAY_END), ("明天晚上之前交", DAY_END), ("明晚前给我", DAY_END), ("明天上午前交", EARLY), ("明天早上之前", EARLY)):
            with self.subTest(words):
                self.assertEqual(self.clock(words), expected)
        for words in ("明天中午之后交", "明天下午以后交", "明天中午过后给我"):
            self.assertIsNone(self.said(words), words)

    def test_the_part_he_hands_it_in(self):
        """一天里说了几段的，看哪一段挨着“交、报、做完”。"""
        for words, expected in (
                ("明天上午去把 B 区的六角螺丝盘点一遍，下午盘完报数", DAY_END), ("明天上午去盘，下午交", DAY_END), ("明天早上那批货，下班前盘完交", DAY_END), ("明天下午开始盘，晚上交", NIGHT), ("明天上午或者下午交都行", DAY_END),
                ("明天上午交，下午我不在", NOON), ("明天早上给我，晚上我要用", EARLY), ("明天早上去盘，明天下班前交", DAY_END), ("明天上午把圆管盘一下，报个数给我，下午我不在", NOON),
                ("明天中午前把 B 区盘点一遍，盘完报数", NOON), ("明天下班前盘完，晚上我来看", DAY_END), ("明天上午把圆管盘一下，中午我要去开会", NOON), ("明天盘 B 区，中午前报数", NOON),
                ("明天上午十点开完会，下午三点前交", time(15)), ("明天下午五点下班前交", time(17)), ("明早盘点，中午吃饭的时候给我", NOON), ("明天下午前后交", DAY_END)):
            with self.subTest(words):
                self.assertEqual(self.clock(words), expected)
        self.assertEqual([self.said(words).words for words in ("明早盘点，中午给我", "明早交", "明晚前交", "明天 下午 前交")], ["明天中午", "明早", "明晚前", "明天下午前"])
        for words in ("明天上午或者下午都行", "明天上午交一半，下午交完", "明天上午盘，下午盘"):
            self.assertIn("几点", self.asked(words), words)

    def test_only_the_words_about_that_day(self):
        """“今天下午开会，后天上午弄完”：后天配上午。"""
        both = "今天下午开会，后天上午弄完"
        self.assertEqual(self.clock(both, day=date(2026, 12, 30)), NOON)
        self.assertEqual(self.clock(both, day=MONDAY), DAY_END)
        for words in ("明天交，中午我不在", "上午我说过了，明天交", "明天要早点弄", "明天把早上那批盘完"):
            self.assertIsNone(self.said(words), words)

    def test_a_clock_he_said_wins(self):
        for words, expected in (("明天下午四点前交", time(16)), ("明早八点半给我", time(8, 30)), ("明晚八点", time(20)), ("明天夜里十一点", time(23)), ("明天一早八点", time(8)), ("明天下午3点半", time(15, 30))):
            with self.subTest(words):
                self.assertEqual((self.clock(words), self.said(words).words), (expected, ""))  # 照他说的，不用再说明按什么填
        self.assertIn("上午还是下午", self.asked("明天四点前交"))

    def test_parts_that_are_not_in_the_table(self):
        for words in ("明天上班前交", "明天一上班就要", "明天凌晨前", "明天半夜前弄完", "明天天亮前交", "明天早饭前给我"):
            self.assertIn("几点", self.asked(words), words)

    def test_the_latest_question_counts(self):
        self.assertEqual(self.clock("明天上午弄完", "改成明天下班前"), DAY_END)
        self.assertEqual(self.clock("明天上午弄完", "派给吴示例"), NOON)

    def test_days(self):
        for words, day in (("今早", 28), ("今晚", 28), ("明早", 29), ("明晚", 29)):
            self.assertEqual(said_dates([words], MONDAY), {date(2026, 12, day)})

    def test_saying_later_is_judged_as_before(self):
        """认得“明早”是哪天，不等于“明早再停”就是现在要办。"""
        for words in ("90001 明早再停", "90001 明早再说", "90001 明晚再停", "90001 明晚再说", "90001 今晚再说", "我打算今晚停90001", "90001 今早停过了", "90001 今早说要停"):
            with self.subTest(words):
                self.assertFalse(passes(INTENTS["暂停"], words))
        self.assertTrue(passes(INTENTS["派工作"], "安排吴示例明早把圆管点一遍"))
        for form in ("90001 {}再停", "90001 {}再说", "等{}再停90001", "我打算{}停90001", "90001 {}说要停", "{}再停90001"):  # 和“明天”判得一样；“今晚再停”也是以后
            for word, like in (("明早", "明天"), ("明晚", "明天"), ("今晚", "明天")):
                with self.subTest(form.format(word)):
                    self.assertEqual(passes(INTENTS["暂停"], form.format(word)), passes(INTENTS["暂停"], form.format(like)))


class DeadlineTests(WorkCase):
    def due(self, result):
        return self.rows(result)["截止时间"][1][11:]

    def test_the_program_fills_the_clock(self):
        for words, expected in (("安排吴示例后天上午把 B 区的六角螺丝盘点一遍，盘完报数", "12:00"), ("安排吴示例后天中午前把 B 区的六角螺丝盘点一遍，盘完报数", "12:00"),
                                ("安排吴示例后天把 B 区的六角螺丝盘点一遍，盘完报数", "18:00")):
            for given in ({}, {"due_time": "12:00"}, {"due_time": "10:00"}):
                with self.subTest(f"{words} {given}"):
                    result = self.assign(words, **given)
                    if expected == "18:00" and given:
                        self.assertIn("没说几点", result["error"])  # 没说哪一段的，照旧不收模型填的
                    else:
                        self.assertEqual(self.due(result), expected)

    def test_tomorrow_morning(self):
        result = self.assign("安排吴示例明早把 B 区的六角螺丝盘点一遍，盘完报数", due_date=self.day(1))
        self.assertEqual(self.rows(result)["截止时间"][1], self.day(1) + " 10:00")
        self.assertIn("“明早”", result["data"]["due_note"])
        self.assertIn("10:00", result["data"]["due_note"])
        self.assertNotIn("due_note", self.assign("安排吴示例后天把 B 区的六角螺丝盘点一遍，盘完报数")["data"])

    def test_moving_and_sending_back(self):
        self.assertEqual(self.due(self.change("UPDATE", "沙发布", "王示例买沙发布的活往前提到明早，车间等着做", due_date=self.day(1), words="车间等着做")), "10:00")
        self.assertEqual(self.due(self.change("RETURN", "盘点 A 区", "吴示例盘的A区圆管没分规格，打回去，明天中午前分开重盘", words="没分规格，明天中午前分开重盘", due_date=self.day(1), due_time="12:00")), "12:00")

    def test_asking_instead_of_guessing(self):
        """他说了四点，模型没填：不出 18:00 的卡，问上午还是下午。填了 16:00 的照旧认。"""
        words = "安排吴示例后天四点前把 B 区的六角螺丝盘点一遍，盘完报数"
        self.assertIn("上午还是下午", self.assign(words)["error"])
        self.assertIn("上午还是下午", self.assign(words, due_time="18:00")["error"])
        self.assertEqual(self.due(self.assign(words, due_time="16:00")), "16:00")
        early = "安排吴示例后天上班前把 B 区的六角螺丝盘点一遍，盘完报数"
        self.assertIn("“后天上班前”", self.assign(early)["error"])
        self.assertEqual(self.due(self.assign((early, "八点"), due_time="08:00", shown="要安排吴示例去盘点的话，还缺几点，请告诉我。")), "08:00")  # 问了以后他说了
        self.assertEqual(self.due(self.assign("安排吴示例后天上午去把 B 区的六角螺丝盘点一遍，下午盘完报数")), "18:00")
        self.assertNotIn("due_note", self.assign("安排吴示例后天下午四点前把 B 区的六角螺丝盘点一遍，盘完报数")["data"])

    def test_already_over(self):
        """下午三点说“今天中午前”：不出卡，说已经过了。"""
        three = timezone.localtime().replace(hour=15, minute=0, second=0, microsecond=0)
        with patch("apps.assistant.work_tools.timezone.localtime", return_value=three):
            self.assertIn("12:00 已经过了", self.assign("安排吴示例今天中午前把 B 区的六角螺丝盘点一遍，盘完报数", due_date=self.day(0))["error"])

    def test_one_place_to_change(self):
        with patch.object(day_parts, "PARTS", tuple((words, time(9) if last == EARLY else last, first) for words, last, first in day_parts.PARTS)):
            self.assertEqual(self.due(self.assign("安排吴示例明早把 B 区的六角螺丝盘点一遍，盘完报数", due_date=self.day(1))), "09:00")

    def test_what_the_model_is_told(self):
        for name in ("assign_work", "change_work"):
            self.assertIn("明早", TOOLS[name].parameters["properties"]["due_time"]["description"])

    def test_the_half_with_only_a_time_is_still_the_same_order(self):
        self.assertEqual([_left(words) for words in ("明早先停", "今晚先停一停", "今早就停")], ["", "", ""])
